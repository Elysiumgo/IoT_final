"""Serve a local dashboard for the MQTT readings stored by subscriber.py."""

import argparse
import json
import math
import sqlite3
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).parent
SENSORS = ("temperature", "humidity", "pressure")
WINDOWS = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}


def correlation(rows: list[tuple], first: int, second: int) -> float | None:
    if len(rows) < 2:
        return None
    xs = [row[first] for row in rows]
    ys = [row[second] for row in rows]
    xmean = sum(xs) / len(xs)
    ymean = sum(ys) / len(ys)
    numerator = sum((x - xmean) * (y - ymean) for x, y in zip(xs, ys))
    xspread = sum((x - xmean) ** 2 for x in xs)
    yspread = sum((y - ymean) ** 2 for y in ys)
    if not xspread or not yspread:
        return None
    return numerator / math.sqrt(xspread * yspread)


def get_readings(db_path: Path, window: str) -> dict:
    if window not in (*WINDOWS, "all"):
        raise ValueError("range must be 24h, 7d, 30d, or all")
    empty = {"range": window, "total": 0, "shown": 0, "latest": None,
             "readings": [], "stats": None, "correlation": None}
    if not db_path.is_file():
        return empty
    with sqlite3.connect(db_path, timeout=5) as connection:
        try:
            latest = connection.execute(
                "SELECT timestamp, temperature, humidity, pressure "
                "FROM readings ORDER BY timestamp DESC LIMIT 1"
            ).fetchone()
            if latest is None:
                return empty
            cutoff = None
            if window != "all":
                cutoff = (datetime.fromisoformat(latest[0]) - WINDOWS[window]).isoformat(timespec="seconds")
            rows = connection.execute(
                "SELECT timestamp, temperature, humidity, pressure FROM readings "
                "WHERE (? IS NULL OR timestamp >= ?) ORDER BY timestamp", (cutoff, cutoff)
            ).fetchall()
        except sqlite3.OperationalError as error:
            if "no such table" in str(error):
                return empty
            raise

    stats = {}
    for index, name in enumerate(SENSORS, start=1):
        values = [row[index] for row in rows]
        stats[name] = {"min": min(values), "max": max(values),
                       "mean": sum(values) / len(values),
                       "change": values[-1] - values[0]}
    # Keep drawing responsive while computing statistics from every selected row.
    stride = max(1, math.ceil(len(rows) / 600))
    sampled = rows[::stride]
    if sampled[-1] != rows[-1]:
        sampled.append(rows[-1])
    return {"range": window, "total": len(rows), "shown": len(sampled),
            "latest": dict(zip(("timestamp", *SENSORS), latest)),
            "readings": [dict(zip(("timestamp", *SENSORS), row)) for row in sampled],
            "stats": stats, "correlation": correlation(rows, 1, 2)}


def make_handler(db_path: Path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/":
                body = (ROOT / "dashboard.html").read_bytes()
                content_type = "text/html; charset=utf-8"
                status = 200
            elif url.path == "/api/readings":
                try:
                    window = parse_qs(url.query).get("range", ["7d"])[0]
                    result = get_readings(db_path, window)
                    status = 200
                except ValueError as error:
                    result = {"error": str(error)}
                    status = 400
                except sqlite3.Error as error:
                    result = {"error": f"Database unavailable: {error}"}
                    status = 503
                body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
                content_type = "application/json; charset=utf-8"
            else:
                body = b"Not found"
                content_type = "text/plain; charset=utf-8"
                status = 404
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "measurements.db")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.db))
    print(f"Dashboard: http://127.0.0.1:{args.port}/", flush=True)
    print(f"Database: {args.db.resolve()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
