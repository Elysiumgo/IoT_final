"""Regression checks for readiness, committed progress and replay reliability."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import paho.mqtt.client as mqtt
import paho.mqtt.publish as mqtt_publish

from data_check import SENSORS, load_sensor
import publisher
import subscriber


ROOT = Path(__file__).resolve().parents[1]
# Launch the interpreter directly so Windows venv/console launchers cannot outlive Popen.
CHILD_PYTHON = getattr(sys, "_base_executable", sys.executable)
READING = {"timestamp": "2014-02-13T00:00:00", "temperature": 0, "humidity": 66, "pressure": 995}
SUCCESS = SimpleNamespace(is_failure=False, value=1)


class CallbackTests(unittest.TestCase):
    def test_record_validation_preserves_zero_and_rejects_bad_values(self):
        self.assertEqual(subscriber.parse_record(json.dumps(READING).encode()),
                         ("2014-02-13T00:00:00", 0.0, 66.0, 995.0))
        invalid = [b"\xff", b"[]", b"null", b"{}", b"broken"]
        invalid.extend(json.dumps({**READING, "temperature": value}).encode()
                       for value in (True, None, "", "NaN", float("inf")))
        invalid.extend(json.dumps({**READING, "timestamp": value}).encode()
                       for value in (None, "2014-02-30T00:00:00", "2014-2-13T00:00:00"))
        for payload in invalid:
            with self.subTest(payload=payload), self.assertRaises((ValueError, KeyError, TypeError)):
                subscriber.parse_record(payload)

    def test_ready_requires_successful_suback_and_commit_precedes_ack(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / "readings.db"
            output = StringIO()
            client = Mock()
            client.subscribe.return_value = (mqtt.MQTT_ERR_SUCCESS, 7)
            client.connect.side_effect = lambda *a, **k: client.on_connect(client, None, None, SUCCESS, None)

            def handshake(**kwargs):
                self.assertNotIn("READY:", output.getvalue())
                client.on_subscribe(client, None, 99, [SUCCESS], None)
                self.assertNotIn("READY:", output.getvalue())
                client.on_subscribe(client, None, 7, [SUCCESS], None)
                # A queued reading can be delivered in the same loop iteration as SUBACK.
                client.on_message(client, None, SimpleNamespace(payload=json.dumps(READING).encode(), mid=9, qos=1))
                return mqtt.MQTT_ERR_SUCCESS

            def acknowledge(mid, qos):
                with closing(sqlite3.connect(db)) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
                return mqtt.MQTT_ERR_SUCCESS

            client.loop.side_effect = handshake
            client.ack.side_effect = acknowledge
            with patch.object(subscriber.mqtt, "Client", return_value=client), \
                 patch.object(sys, "argv", ["subscriber.py", "--db", str(db), "--count", "1"]), \
                 redirect_stdout(output):
                subscriber.main()
            self.assertIn("READY:", output.getvalue())
            self.assertIn("Subscription complete: 1 messages committed", output.getvalue())
            client.loop_forever.assert_not_called()
            client.ack.assert_called_once_with(9, 1)

    def test_suback_rejection_and_timeout_never_report_ready(self):
        for reject in (True, False):
            with self.subTest(reject=reject), TemporaryDirectory() as directory:
                client = Mock()
                client.subscribe.return_value = (mqtt.MQTT_ERR_SUCCESS, 7)
                client.connect.side_effect = lambda *a, **k: client.on_connect(client, None, None, SUCCESS, None)

                def handshake(**kwargs):
                    if reject:
                        client.on_subscribe(client, None, 7, [SimpleNamespace(is_failure=True)], None)
                    time.sleep(0.01)
                    return mqtt.MQTT_ERR_SUCCESS

                client.loop.side_effect = handshake
                output = StringIO()
                with patch.object(subscriber.mqtt, "Client", return_value=client), \
                     patch.object(sys, "argv", ["subscriber.py", "--db", str(Path(directory) / "test.db"), "--timeout", "0.02"]), \
                     redirect_stdout(output), redirect_stderr(output), self.assertRaises(SystemExit) as result:
                    subscriber.main()
                self.assertEqual(result.exception.code, 1)
                self.assertNotIn("READY:", output.getvalue())
                self.assertNotIn("Subscription complete", output.getvalue())

    def test_missing_puback_does_not_count_as_progress(self):
        client = Mock()
        client.connect.side_effect = lambda *a, **k: client.on_connect(client, None, None, SUCCESS, None)
        info = Mock(rc=mqtt.MQTT_ERR_SUCCESS)
        info.is_published.return_value = False
        client.publish.return_value = info
        output = StringIO()
        with patch.object(publisher.mqtt, "Client", return_value=client), \
             patch.object(sys, "argv", ["publisher.py", "--limit", "1"]), \
             redirect_stdout(output), redirect_stderr(output), self.assertRaises(SystemExit) as result:
            publisher.main()
        self.assertEqual(result.exception.code, 1)
        self.assertIn("Broker acknowledged 0/1", output.getvalue())
        self.assertNotIn("Replay complete", output.getvalue())


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="iot-regression-")
        self.directory = Path(self.temp.name)
        self.processes = []
        self.logs = []
        self.db = self.directory / "readings.db"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        config = (ROOT / "broker.yaml").read_text("utf-8")
        self.config = self.directory / "broker.yaml"
        self.config.write_text(config.replace("127.0.0.1:1883", f"127.0.0.1:{self.port}"), encoding="utf-8")
        self.addCleanup(self.cleanup_processes)
        self.start_broker()

    def cleanup_processes(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
        for log in self.logs:
            log.close()
        self.temp.cleanup()

    def start(self, command):
        path = self.directory / f"process-{len(self.processes)}.log"
        log = path.open("w", encoding="utf-8")
        self.logs.append(log)
        process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1",
                                        "PYTHONPATH": os.pathsep.join(sys.path)})
        self.processes.append(process)
        return process, path

    def start_broker(self):
        entrypoint = (
            "from importlib.metadata import distribution; "
            "next(ep for ep in distribution('amqtt').entry_points if ep.name == 'amqtt').load()()"
        )
        self.broker, log = self.start([CHILD_PYTHON, "-c", entrypoint, "-c", str(self.config)])
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.assertIsNone(self.broker.poll(), log.read_text("utf-8"))
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.2):
                    return
            except OSError:
                time.sleep(0.05)
        self.fail("Broker startup timed out")

    def app(self, name, *args):
        return self.start([CHILD_PYTHON, "-B", str(ROOT / name), "--port", str(self.port), *map(str, args)])

    def wait_for(self, process, log, text, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            output = log.read_text("utf-8")
            if text in output:
                return output
            self.assertIsNone(process.poll(), output)
            time.sleep(0.05)
        self.fail(f"Timed out waiting for {text}: {log.read_text('utf-8')}")

    def finish(self, process, log, code=0):
        actual = process.wait(timeout=90)
        output = log.read_text("utf-8")
        self.assertEqual(actual, code, output)
        return output

    def replay(self, limit, count):
        sub, sub_log = self.app("subscriber.py", "--db", self.db, "--count", count)
        self.wait_for(sub, sub_log, "READY:")
        pub, pub_log = self.app("publisher.py", "--limit", limit, "--interval", 0)
        published = self.finish(pub, pub_log)
        stored = self.finish(sub, sub_log)
        self.assertIn(f"Broker acknowledged {count}/{count}", published)
        self.assertIn(f"Subscription complete: {count} messages committed", stored)
        return stored

    def test_full_replay_and_repeated_records(self):
        data = {name: load_sensor(name)[0] for name in SENSORS}
        expected = [(stamp, *(data[name][stamp] for name in SENSORS)) for stamp in
                    sorted(set.intersection(*(set(values) for values in data.values())))]
        self.replay(0, len(expected))
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute("SELECT * FROM readings ORDER BY timestamp").fetchall(), expected)
        output = self.replay(5, 5)
        self.assertIn(f"database rows={len(expected)}", output)
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute("SELECT * FROM readings ORDER BY timestamp").fetchall(), expected)

    def test_invalid_messages_are_skipped_and_zero_is_stored(self):
        sub, log = self.app("subscriber.py", "--db", self.db, "--count", 1)
        self.wait_for(sub, log, "READY:")
        payloads = [b"\xff", b"[]", json.dumps({**READING, "humidity": "NaN"}), json.dumps(READING)]
        mqtt_publish.multiple([{"topic": publisher.TOPIC, "payload": payload, "qos": 1} for payload in payloads],
                              hostname="127.0.0.1", port=self.port)
        output = self.finish(sub, log)
        self.assertIn("database rows=1, invalid=3", output)
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute("SELECT temperature FROM readings").fetchone()[0], 0)

    def test_database_failure_reports_zero_committed(self):
        with closing(sqlite3.connect(self.db)) as connection:
            connection.execute("CREATE TABLE readings (timestamp TEXT PRIMARY KEY, temperature REAL, humidity REAL, pressure REAL)")
            connection.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON readings BEGIN SELECT RAISE(ABORT, 'test write failure'); END")
        sub, log = self.app("subscriber.py", "--db", self.db, "--count", 1)
        self.wait_for(sub, log, "READY:")
        pub, pub_log = self.app("publisher.py", "--limit", 1)
        self.finish(pub, pub_log)
        output = self.finish(sub, log, code=1)
        self.assertIn("0 messages committed", output)
        self.assertNotIn("Subscription complete", output)
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 0)

    def test_subscriber_resubscribes_after_broker_restart(self):
        sub, log = self.app("subscriber.py", "--db", self.db, "--count", 1)
        self.wait_for(sub, log, "READY:")
        self.broker.terminate()
        self.broker.wait(timeout=10)
        self.wait_for(sub, log, "Connection lost:")
        self.start_broker()
        self.wait_for(sub, log, "Connected. Waiting", timeout=15)
        deadline = time.monotonic() + 15
        while log.read_text("utf-8").count("READY:") < 2:
            self.assertLess(time.monotonic(), deadline, log.read_text("utf-8"))
            time.sleep(0.05)
        pub, pub_log = self.app("publisher.py", "--limit", 1)
        self.finish(pub, pub_log)
        self.finish(sub, log)

    def test_unavailable_broker_and_invalid_options_fail_cleanly(self):
        self.broker.terminate()
        self.broker.wait(timeout=10)
        for name in ("publisher.py", "subscriber.py"):
            extra = ["--db", self.db] if name == "subscriber.py" else []
            process, log = self.app(name, *extra, "--timeout", 1)
            output = self.finish(process, log, code=1)
            self.assertNotIn("Traceback", output)
            self.assertNotIn("READY:", output)
            self.assertIn("failed:", output)
            process, log = self.app(name, *extra, "--timeout", "nan")
            self.finish(process, log, code=2)


if __name__ == "__main__":
    unittest.main()
