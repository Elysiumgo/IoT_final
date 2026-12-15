"""Replay aligned historical measurements to an MQTT broker."""

import argparse
import json
import math
import sys
import time
from threading import Event

import paho.mqtt.client as mqtt

from data_check import SENSORS, load_sensor


TOPIC = "iot/environment/readings"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--limit", type=int, default=5, help="Number of records to publish; 0 means all")
    parser.add_argument("--interval", type=float, default=0.2, help="Seconds between messages")
    parser.add_argument("--timeout", type=float, default=10, help="Connection/acknowledgement timeout in seconds")
    parser.add_argument("--progress-every", type=int, default=100, help="Report every N acknowledged messages")
    parser.add_argument("--verbose", action="store_true", help="Also print every published payload")
    args = parser.parse_args()
    if args.limit < 0 or not math.isfinite(args.interval) or args.interval < 0:
        parser.error("--limit and --interval must be finite and nonnegative")
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.progress_every <= 0:
        parser.error("--timeout and --progress-every must be finite and positive")
    if not args.host.strip() or not 1 <= args.port <= 65535:
        parser.error("--host must be nonempty and --port must be between 1 and 65535")

    acknowledged = 0
    total = 0
    started = time.monotonic()
    connected = Event()
    connection_error = None
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect_timeout = args.timeout

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal connection_error
        connection_error = str(reason_code) if reason_code.is_failure else None
        connected.set()

    def on_disconnect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"Connection lost: {reason_code}. Pending messages may be retried.", flush=True)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    try:
        data = {name: load_sensor(name)[0] for name in SENSORS}
        timestamps = sorted(set.intersection(*(set(readings) for readings in data.values())))
        if args.limit:
            timestamps = timestamps[:args.limit]
        total = len(timestamps)
        if not total:
            raise ValueError("No complete three-sensor records to publish")
        print(f"Replay prepared: {total} records, {timestamps[0]} to {timestamps[-1]}", flush=True)
        print(f"Connecting to {args.host}:{args.port} ...", flush=True)
        client.connect(args.host, args.port, keepalive=60)
        client.loop_start()
        if not connected.wait(args.timeout):
            raise TimeoutError("Timed out waiting for Broker connection acknowledgement")
        if connection_error:
            raise ConnectionError(f"Broker rejected connection: {connection_error}")
        print(f"Connected. Publishing to {TOPIC} with QoS 1.", flush=True)
        for timestamp in timestamps:
            payload = {"timestamp": timestamp, **{name: data[name][timestamp] for name in SENSORS}}
            message = json.dumps(payload, ensure_ascii=False)
            info = client.publish(TOPIC, message, qos=1)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError(f"Publish failed at {timestamp}: {mqtt.error_string(info.rc)}")
            info.wait_for_publish(timeout=args.timeout)
            if not info.is_published():
                raise TimeoutError(f"Message not acknowledged: {timestamp}")
            acknowledged += 1
            if args.verbose:
                print(f"Published {TOPIC}: {message}", flush=True)
            if acknowledged == 1 or acknowledged % args.progress_every == 0 or acknowledged == total:
                elapsed = time.monotonic() - started
                print(
                    f"Publish progress: {acknowledged}/{total} ({acknowledged / total:.1%}) "
                    f"Broker acknowledged, elapsed={elapsed:.1f}s, last={timestamp}", flush=True,
                )
            if acknowledged < total:
                time.sleep(args.interval)
        print(
            f"Replay complete: Broker acknowledged {acknowledged}/{total}. "
            "Check subscriber storage progress to confirm database completion.", flush=True,
        )
    except KeyboardInterrupt:
        print(f"Replay interrupted: Broker acknowledged {acknowledged}/{total}.", flush=True)
        raise SystemExit(130)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Replay failed: {error}. Broker acknowledged {acknowledged}/{total}.", file=sys.stderr, flush=True)
        raise SystemExit(1)
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
