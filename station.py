"""Run a local demonstration, a LAN broker, or a web client."""
import argparse
import asyncio
import ipaddress
from pathlib import Path
import sys
import webbrowser
from threading import Thread

from amqtt.broker import Broker
from werkzeug.serving import make_server
from dashboard import app


def console(port, browser):
    if getattr(sys, "frozen", False):
        app.config["DATABASE"] = Path(sys.executable).with_name("measurements.db")
    server = make_server("127.0.0.1", port, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"知候气象站  {url}   按 Ctrl+C 结束", flush=True)
    if browser:
        webbrowser.open(url)
    server.serve_forever()


async def serve(args):
    broker = Broker({
        "listeners": {"default": {"type": "tcp", "bind": f"{args.bind}:1883"}},
        "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}},
    })
    await broker.start()
    try:
        print(f"MQTT Broker  {args.bind}:1883  仅用于可信演示网络", flush=True)
        if args.mode == "demo":
            Thread(target=console, args=(args.port, not args.no_browser), daemon=True).start()
        await asyncio.Event().wait()
    finally:
        await broker.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="demo", choices=["demo", "broker", "client"])
    parser.add_argument("--bind", default="127.0.0.1", type=ipaddress.IPv4Address)
    parser.add_argument("--port", default=5050, type=int, help="Local web port")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.bind.is_unspecified or args.bind.is_multicast:
        parser.error("请输入具体的本机 IPv4 地址")
    if args.mode == "client":
        console(args.port, not args.no_browser)
    else:
        try:
            asyncio.run(serve(args))
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
