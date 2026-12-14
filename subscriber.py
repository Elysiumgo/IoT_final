"""Receive measurements from MQTT and save them to SQLite."""

import argparse
import json
import sqlite3
from pathlib import Path

import paho.mqtt.client as mqtt

from publisher import TOPIC


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--count", type=int, default=0, help="Stop after this many messages; 0 means keep listening")
    parser.add_argument("--db", type=Path, default=Path(__file__).parent / "measurements.db")
    args = parser.parse_args()
    if args.count < 0:
        parser.error("--count must be nonnegative")

    connection = sqlite3.connect(args.db)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS readings ("
        "timestamp TEXT PRIMARY KEY, temperature REAL NOT NULL, "
        "humidity REAL NOT NULL, pressure REAL NOT NULL)"
    )
    received = 0
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"Connection failed: {reason_code}", flush=True)
            client.disconnect()
            return
        client.subscribe(TOPIC, qos=1)
        print(f"Subscribed to {TOPIC}", flush=True)

    def on_message(client, userdata, message):
        nonlocal received
        try:
            record = json.loads(message.payload)
            values = (
                record["timestamp"],
                float(record["temperature"]),
                float(record["humidity"]),
                float(record["pressure"]),
            )
        except (ValueError, KeyError, TypeError) as error:
            print(f"Invalid message: {error}", flush=True)
            return
        with connection:
            connection.execute("INSERT OR REPLACE INTO readings VALUES (?, ?, ?, ?)", values)
        received += 1
        print(f"Received {received}: {record}", flush=True)
        if args.count and received >= args.count:
            client.disconnect()

    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(args.host, args.port, keepalive=60)
        client.loop_forever()
    finally:
        connection.close()


if __name__ == "__main__":
    main()
