"""Receive measurements from MQTT and save them to SQLite."""

import argparse
import json
import math
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

import paho.mqtt.client as mqtt

from publisher import TOPIC


def parse_record(payload: bytes) -> tuple[str, float, float, float]:
    """Validate a reading before starting a database transaction."""
    record = json.loads(payload)
    if not isinstance(record, dict):
        raise ValueError("Payload must be a JSON object")
    timestamp = record["timestamp"]
    if not isinstance(timestamp, str):
        raise ValueError("timestamp must be a string")
    parsed = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S")
    if parsed.strftime("%Y-%m-%dT%H:%M:%S") != timestamp:
        raise ValueError("timestamp must use YYYY-MM-DDTHH:MM:SS")
    values = []
    for name in ("temperature", "humidity", "pressure"):
        raw = record[name]
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise ValueError(f"{name} must be numeric")
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError(f"{name} must be finite")
        values.append(value)
    return timestamp, *values


def store_reading(connection, values):
    with connection:
        connection.execute(
            "INSERT INTO readings (timestamp, temperature, humidity, pressure) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(timestamp) DO UPDATE SET temperature=excluded.temperature, "
            "humidity=excluded.humidity, pressure=excluded.pressure", values,
        )


def create_table(connection):
    connection.execute(
        "CREATE TABLE IF NOT EXISTS readings ("
        "timestamp TEXT PRIMARY KEY, temperature REAL NOT NULL, "
        "humidity REAL NOT NULL, pressure REAL NOT NULL)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--count", type=int, default=0, help="Stop after this many messages; 0 means keep listening")
    parser.add_argument("--db", type=Path, default=Path(__file__).parent / "measurements.db")
    parser.add_argument("--timeout", type=float, default=10, help="Initial connection/subscription timeout in seconds")
    parser.add_argument("--progress-every", type=int, default=100, help="Report every N committed messages")
    parser.add_argument("--verbose", action="store_true", help="Also print every stored reading")
    args = parser.parse_args()
    if args.count < 0:
        parser.error("--count must be nonnegative")
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.progress_every <= 0:
        parser.error("--timeout and --progress-every must be finite and positive")
    if not args.host.strip() or not 1 <= args.port <= 65535:
        parser.error("--host must be nonempty and --port must be between 1 and 65535")

    connection = None
    received = 0
    rejected = 0
    ready = False
    completed = False
    subscription_mid = None
    started = time.monotonic()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, manual_ack=True)
    client.connect_timeout = args.timeout
    client.reconnect_delay_set(min_delay=1, max_delay=10)

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal ready, subscription_mid
        ready = False
        if reason_code.is_failure:
            raise ConnectionError(f"Broker rejected connection: {reason_code}")
        result, subscription_mid = client.subscribe(TOPIC, qos=1)
        if result != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"Subscription request failed: {mqtt.error_string(result)}")
        print(f"Connected. Waiting for subscription acknowledgement: {TOPIC}", flush=True)

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        nonlocal ready
        if mid != subscription_mid:
            return
        if len(reason_codes) != 1 or reason_codes[0].is_failure:
            raise ConnectionError(f"Broker rejected subscription: {reason_codes}")
        ready = True
        print(f"READY: subscribed to {TOPIC}, granted QoS {reason_codes[0].value}. Start publisher now.", flush=True)

    def on_disconnect(client, userdata, flags, reason_code, properties):
        nonlocal ready, subscription_mid
        ready = False
        subscription_mid = None
        if reason_code.is_failure:
            print(
                f"Connection lost: {reason_code}. Reconnecting. "
                "Wait for READY, then replay to recover any missed records.", flush=True,
            )

    def on_connect_fail(client, userdata):
        print("Broker unavailable. Retrying connection. Press Ctrl+C to stop.", flush=True)

    def on_message(client, userdata, message):
        nonlocal received, rejected, completed
        try:
            values = parse_record(message.payload)
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            rejected += 1
            print(f"Invalid message skipped ({rejected}): {error}", flush=True)
            acknowledge(message)
            return
        store_reading(connection, values)
        received += 1
        acknowledge(message)
        if args.verbose:
            print(f"Received {received}: {values}", flush=True)
        if received == 1 or received % args.progress_every == 0 or received == args.count:
            report_progress(values[0])
        if args.count and received >= args.count:
            completed = True
            client.disconnect()

    def acknowledge(message):
        # Acknowledge valid messages only after their transaction has committed.
        result = client.ack(message.mid, message.qos)
        if result != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"Message acknowledgement failed: {mqtt.error_string(result)}")

    def report_progress(last_timestamp):
        rows = connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        progress = str(received)
        if args.count:
            progress = f"{received}/{args.count} ({received / args.count:.1%})"
        print(
            f"Storage progress: {progress} messages committed, database rows={rows}, "
            f"invalid={rejected}, elapsed={time.monotonic() - started:.1f}s, last={last_timestamp}",
            flush=True,
        )

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_disconnect = on_disconnect
    client.on_connect_fail = on_connect_fail
    client.on_message = on_message
    try:
        connection = sqlite3.connect(args.db)
        create_table(connection)
        rows = connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        print(f"Database: {args.db.resolve()}, existing rows={rows}", flush=True)
        print(f"Connecting to {args.host}:{args.port} ...", flush=True)
        deadline = time.monotonic() + args.timeout
        client.connect(args.host, args.port, keepalive=60)
        # Pump the initial handshake on this thread so all SQLite access stays on one thread.
        while not ready and not completed:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for subscription acknowledgement")
            result = client.loop(timeout=min(1.0, remaining))
            if result != mqtt.MQTT_ERR_SUCCESS and not completed:
                raise ConnectionError(f"Connection failed: {mqtt.error_string(result)}")
        # Preserve Paho's automatic reconnect and resubscribe behaviour after startup.
        if not completed:
            client.loop_forever()
        if args.count and not completed:
            raise ConnectionError("Subscription stopped before reaching the requested count")
        rows = connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        print(
            f"Subscription complete: {received} messages committed, database rows={rows}, invalid={rejected}.",
            flush=True,
        )
    except KeyboardInterrupt:
        print(f"Subscription interrupted: {received} messages committed, {rejected} invalid.", flush=True)
        raise SystemExit(130)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(f"Subscription failed: {error}. {received} messages committed.", file=sys.stderr, flush=True)
        raise SystemExit(1)
    finally:
        client.disconnect()
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    main()
