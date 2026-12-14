"""Replay aligned historical measurements to an MQTT broker."""

import argparse
import json
import time

import paho.mqtt.client as mqtt

from data_check import SENSORS, load_sensor


TOPIC = "iot/environment/readings"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--limit", type=int, default=5, help="Number of records to publish; 0 means all")
    parser.add_argument("--interval", type=float, default=0.2, help="Seconds between messages")
    args = parser.parse_args()
    if args.limit < 0 or args.interval < 0:
        parser.error("--limit and --interval must be nonnegative")

    data = {name: load_sensor(name)[0] for name in SENSORS}
    timestamps = sorted(set.intersection(*(set(readings) for readings in data.values())))
    if args.limit:
        timestamps = timestamps[:args.limit]

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    try:
        client.connect(args.host, args.port, keepalive=60)
        client.loop_start()
        for timestamp in timestamps:
            payload = {"timestamp": timestamp, **{name: data[name][timestamp] for name in SENSORS}}
            message = json.dumps(payload, ensure_ascii=False)
            info = client.publish(TOPIC, message, qos=1)
            info.wait_for_publish(timeout=10)
            if not info.is_published():
                raise TimeoutError(f"Message not acknowledged: {timestamp}")
            print(f"Published {TOPIC}: {message}", flush=True)
            time.sleep(args.interval)
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
