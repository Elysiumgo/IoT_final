"""Inspect and align the supplied temperature, humidity, and pressure data."""

import json
from pathlib import Path


DATA_DIR = Path(__file__).parent / "Temperature_Pressure_Humidity_IoTData"
SENSORS = ("temperature", "humidity", "pressure")


def load_sensor(name: str) -> tuple[dict[str, float], int, set[str]]:
    readings: dict[str, float] = {}
    empty_count = 0
    all_timestamps: set[str] = set()
    with (DATA_DIR / f"{name}.txt").open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            daily_readings = json.loads(line)
            for timestamp, value in daily_readings.items():
                if timestamp in all_timestamps:
                    raise ValueError(f"{name}:{line_number} has duplicate timestamp {timestamp}")
                all_timestamps.add(timestamp)
                if value is None or value == "":
                    empty_count += 1
                    continue
                readings[timestamp] = float(value)
    return readings, empty_count, all_timestamps


def main() -> None:
    loaded = {name: load_sensor(name) for name in SENSORS}
    data = {name: loaded[name][0] for name in SENSORS}
    timestamps = sorted(set().union(*(loaded[name][2] for name in SENSORS)))
    complete = [timestamp for timestamp in timestamps if all(timestamp in data[name] for name in SENSORS)]

    print(f"Total timestamps: {len(timestamps)}")
    print(f"Complete three-sensor records: {len(complete)}")
    for name in SENSORS:
        values = list(data[name].values())
        print(f"{name}: {len(values)} numeric readings, {loaded[name][1]} empty values, {values.count(0.0)} zeros, range {min(values):g} to {max(values):g}")

    print("First three aligned records:")
    for timestamp in complete[:3]:
        print(json.dumps({"timestamp": timestamp, **{name: data[name][timestamp] for name in SENSORS}}))


if __name__ == "__main__":
    main()
