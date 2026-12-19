"""Local web console for the environment MQTT project."""
import json
import sqlite3
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta, date
from pathlib import Path
from threading import Event, RLock, Thread
from time import monotonic

import paho.mqtt.client as mqtt
from flask import Flask, request, render_template, abort

from data_check import load_sensor, SENSORS
from forecast import associations, forecast
from publisher import TOPIC
from subscriber import parse_record, create_table, store_reading

app = Flask(__name__)
app.config.update(DATABASE=Path(__file__).with_name("measurements.db"),
                  TRUSTED_HOSTS=["localhost", "127.0.0.1"], MAX_CONTENT_LENGTH=8192)


def aligned():
    series = [load_sensor(name)[0] for name in SENSORS]
    return [(t, *(s[t] for s in series)) for t in sorted(set.intersection(*map(set, series)))]


DATA = aligned()


def select(rows, params):
    start = date.fromisoformat(params.get("start") or "0001-01-01")
    end = date.fromisoformat(params.get("end") or "9999-12-31")
    if start > end:
        raise ValueError("结束日期不能早于开始日期")
    lo, hi = start.isoformat(), end.isoformat()
    return [row for row in rows if lo <= row[0][:10] <= hi]


class Job:
    def __init__(self, kind):
        self.kind = kind
        self.lock = RLock()
        self.stop = Event()
        self.gate = Event()
        self.logs = deque(maxlen=60)
        self.state = dict(status="未启动", active=False, count=0, total=0, rejected=0)

    def update(self, **changes):
        with self.lock:
            self.state.update(changes)

    def snapshot(self):
        with self.lock:
            return dict(self.state, logs=list(self.logs))

    def control(self, action, params):
        with self.lock:
            status = self.state["status"]
            if action == "start" and not self.state["active"]:
                host = params.get("host", "").strip()
                port = int(params.get("port", 1883))
                topic = params.get("topic", TOPIC).strip()
                if not host or not 1 <= port <= 65535 or not topic or any(c in topic for c in "+#\0"):
                    raise ValueError("请检查主机、端口和主题，主题不支持通配符")
                if self.kind == "pub":
                    limit = int(params.get("limit", 0))
                    self.rate = float(params.get("rate", 5))
                    if limit < 0 or not 0.1 <= self.rate <= 1000:
                        raise ValueError("条数至少为 0，速率范围为 0.1 到 1000")
                    self.rows = select(DATA, params)[:limit or None]
                    if not self.rows:
                        raise ValueError("所选日期内没有完整记录")
                self.stop.clear()
                self.gate.set()
                self.logs.clear()
                self.state = dict(active=True, status="连接中", count=0, rejected=0,
                                  total=len(self.rows) if self.kind == "pub" else 0,
                                  host=host, port=port, topic=topic, settings=params)
                Thread(target=self.run, args=(host, port, topic), daemon=True).start()
            elif action == "stop" and self.state["active"]:
                self.stop.set()
                self.gate.set()
                self.update(status="停止中")
            elif self.kind == "pub" and action == "pause" and status == "发布中":
                self.gate.clear()
                self.update(status="已暂停")
            elif self.kind == "pub" and action == "resume" and status == "已暂停":
                self.gate.set()
                self.update(status="发布中")
            else:
                raise ValueError("当前任务状态已改变，请刷新后重试")
            return self.snapshot()

    def record(self, row):
        with self.lock:
            self.state["count"] += 1
            self.logs.appendleft(row)

    def run(self, host, port, topic):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, manual_ack=True)
        client.connect_timeout = 6
        result = "已停止"
        try:
            client.connect(host, port)
            if self.kind == "pub":
                self.publish(client, topic)
                result = "发布完成"
            else:
                self.receive(client, topic)
        except Exception as exc:
            result = f"失败 · {exc}"
        finally:
            client.disconnect()
            self.update(active=False, status="已停止" if self.stop.is_set() else result)

    def publish(self, client, topic):
        connected = Event()
        errors = []

        def on_connect(client, userdata, flags, code, props):
            if code.is_failure:
                errors.append(str(code))
            connected.set()

        client.on_connect = on_connect
        client.loop_start()
        try:
            if not connected.wait(8) or errors:
                raise ConnectionError(errors[0] if errors else "连接超时")
            self.update(status="发布中")
            for i, row in enumerate(self.rows):
                self.gate.wait()
                if self.stop.is_set():
                    break
                payload = dict(zip(("timestamp", *SENSORS), row))
                info = client.publish(topic, json.dumps(payload), qos=1)
                info.wait_for_publish(timeout=10)
                if not info.is_published():
                    raise TimeoutError("未收到 Broker 确认")
                self.record(row)
                if i + 1 < len(self.rows):
                    self.stop.wait(1 / self.rate)
        finally:
            client.disconnect()
            client.loop_stop()

    def receive(self, client, topic):
        def on_connect(client, userdata, flags, code, props):
            if code.is_failure or client.subscribe(topic, qos=1)[0] != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError("连接或订阅请求失败")
            self.update(status="等待订阅确认")

        def on_subscribe(client, userdata, mid, codes, props):
            if not codes or codes[0].is_failure:
                raise ConnectionError("订阅被拒绝")
            self.update(status="已订阅")

        def on_message(client, userdata, message):
            try:
                row = parse_record(message.payload)
            except (ValueError, KeyError, TypeError, OverflowError):
                with self.lock:
                    self.state["rejected"] += 1
            else:
                store_reading(db, row)
                self.record(row)
            if client.ack(message.mid, message.qos) != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError("消息确认失败")

        client.on_connect = on_connect
        client.on_subscribe = on_subscribe
        client.on_message = on_message
        with closing(sqlite3.connect(app.config["DATABASE"])) as db:
            create_table(db)
            deadline = monotonic() + 10
            while not self.stop.is_set():
                if client.loop(timeout=0.25) != mqtt.MQTT_ERR_SUCCESS:
                    self.update(status="重连中")
                    while not self.stop.wait(2):
                        try:
                            client.reconnect()
                            deadline = monotonic() + 10
                            break
                        except OSError:
                            continue
                if not self.stop.is_set() and self.state["status"] != "已订阅" and monotonic() > deadline:
                    raise TimeoutError("订阅确认超时")


jobs = {kind: Job(kind) for kind in ("pub", "sub")}


@app.get("/")
def home():
    return render_template("index.html", topic=TOPIC, first=DATA[0][0][:10], last=DATA[-1][0][:10])


@app.get("/api/state")
def state():
    return {key: job.snapshot() for key, job in jobs.items()}


@app.post("/api/<kind>/<action>")
def control(kind, action):
    if kind not in jobs or not request.is_json or request.headers.get("X-Console") != "1":
        abort(400)
    try:
        return jobs[kind].control(action, request.json)
    except (ValueError, TypeError, AttributeError) as error:
        return {"error": str(error)}, 400


def hourly(rows):
    groups = {}
    for stamp, *values in rows:
        groups.setdefault(stamp[:13], []).append(values)
    means = {datetime.fromisoformat(k): [sum(col) / len(col) for col in zip(*group)]
             for k, group in groups.items()}
    if not means:
        return []

    points = []
    # Keep gaps visible without expanding large empty time spans.
    previous = None
    for hour, values in means.items():
        if previous and hour - previous > timedelta(hours=1):
            points.append([(previous + timedelta(hours=1)).isoformat(), None, None])
        baseline = means.get(hour - timedelta(days=1)) if hour.date() > date.min else None
        points.append([hour.isoformat(), values, baseline])
        previous = hour
    return points


@app.get("/api/analysis")
def analysis():
    rows = DATA
    if request.args.get("source") == "db":
        with closing(sqlite3.connect(app.config["DATABASE"])) as db:
            create_table(db)
            rows = db.execute("SELECT timestamp,temperature,humidity,pressure FROM readings ORDER BY timestamp").fetchall()
    try:
        rows = select(rows, request.args)
    except ValueError as error:
        return {"error": str(error)}, 400
    stats = [[min(col), sum(col) / len(col), max(col)] for col in zip(*(r[1:] for r in rows))]
    points = hourly(rows)
    return dict(count=len(rows), last=rows[-1] if rows else None, stats=stats, points=points,
                model=forecast(points), correlations=associations(rows))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, threaded=True)
