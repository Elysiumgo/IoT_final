"""验收四个独立角色，支持源码、仓库及课程提交包。"""
import argparse
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def layout(here):
    root = here.parent
    if not (root / "station.py").is_file():
        sources = list((root / "提交区").glob("*/源代码/station.py"))
        check(len(sources) == 1, "请保留完整仓库或单个提交项目")
        root = sources[0].parent
    if root.name == "源代码" and (root.parent / "Readme.txt").is_file():
        return root, root.parent / "可执行程序" / "ZhiHou"
    return root, root / "Windows-x64"


def copy_source(source, target):
    # 只复制运行与测试文件，避免复制仓库、已有成品和虚拟环境。
    target.mkdir()
    for path in [*source.glob("*.py"), source / "requirements.txt"]:
        shutil.copy2(path, target)
    for name in ("static", "templates", "Temperature_Pressure_Humidity_IoTData", "tests"):
        shutil.copytree(source / name, target / name, ignore=shutil.ignore_patterns("__pycache__"))


def verify(folder, work, source_mode=False):
    processes = []
    http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def launch(name, *args):
        location = work / name
        if source_mode:
            copy_source(folder, location)
            command = [sys.executable, "-B", "station.py"]
        else:
            shutil.copytree(folder, location, ignore=shutil.ignore_patterns("measurements.db*"))
            command = [location / "ZhiHou.exe"]
        processes.append(subprocess.Popen([*command, *args], cwd=location))

    def request(port, path, data=None):
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", body,
                                     {"Content-Type": "application/json", "X-Console": "1"})
        with http.open(req, timeout=8) as res:
            return json.load(res) if path.startswith("/api") else res.read()

    def wait(test):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            check(all(p.poll() is None for p in processes), "程序提前退出，请检查窗口报错")
            try:
                if test():
                    return
            except OSError:
                pass
            time.sleep(.2)
        raise TimeoutError("等待程序启动、订阅或入库超时")

    def ready():
        with socket.create_connection(("127.0.0.1", 1883), timeout=1):
            return True

    ports = (15050, 15051, 15052)
    for port in (1883, *ports):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    try:
        launch("代理", "broker")
        wait(ready)
        for port in ports:
            launch(str(port), "client", "--port", str(port), "--no-browser")
        wait(lambda: all(request(p, "/") for p in ports))
        check(request(15052, "/static/dist/echarts.min.js"), "缺少图表资源")
        params = dict(host="127.0.0.1", rate=20, limit=20)
        for port in ports[1:]:
            request(port, "/api/sub/start", params)
        wait(lambda: all(request(p, "/api/state")["sub"]["status"] == "已订阅" for p in ports[1:]))
        for count in (20, 40):
            request(15050, "/api/pub/start", params)
            wait(lambda: all(request(p, "/api/state")["sub"]["count"] == count for p in ports[1:]))
            wait(lambda: not request(15050, "/api/state")["pub"]["active"])
            pub = request(15050, "/api/state")["pub"]
            check(pub["count"] == 20 and pub["status"] == "发布完成", "发布确认异常")
            for port in ports[1:]:
                check(request(port, "/api/state")["sub"]["rejected"] == 0, "含无效消息")
                check(request(port, "/api/analysis?source=db")["count"] == 20, "入库或去重异常")
            print(f"两端各收到 {count} 条，独立数据库各 20 行")
        result = request(15052, "/api/analysis")
        check(result["count"] == 8203 and len(result["model"]["future"]) == 6, "分析结果异常")
        for port in ports[1:]:
            request(port, "/api/sub/stop", {})
        wait(lambda: all(not request(p, "/api/state")["sub"]["active"] for p in ports[1:]))
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="store_true", help="在当前 Python 环境中验收源码")
    args = parser.parse_args()
    source, dest = layout(HERE)
    with tempfile.TemporaryDirectory(prefix="zh-") as tmp:
        work = Path(tmp)
        if args.source:
            verify(source, work, source_mode=True)
            print("PASS - 源码四角色验收通过")
            return
        check(sysconfig.get_platform() == "win-amd64" and sys.version_info[:2] == (3, 12),
              "请使用 Windows x64 和 64 位 Python 3.12，或用 --source 验收源码")
        folder = dest
        if not dest.exists():
            src = work / "src"
            copy_source(source, src)
            python = work / "env" / "Scripts" / "python.exe"

            def run(*args):
                subprocess.run(args, cwd=src, check=True)

            run(sys.executable, "-m", "venv", work / "env")
            wheels = HERE / "wheels"
            options = ["--no-index", "--find-links", wheels] if wheels.is_dir() else []
            run(python, "-m", "pip", "install", *options,
                "-r", HERE / "requirements-win.txt", "-r", src / "requirements.txt")
            run(python, "-m", "pip", "check")
            run(python, "-m", "unittest", "discover", "-s", "tests")
            assets = ("static", "templates", "Temperature_Pressure_Humidity_IoTData")
            data = [arg for name in assets for arg in ("--add-data", f"{name};{name}")]
            run(python, "-m", "PyInstaller", "--onedir", "--name", "ZhiHou",
                "--distpath", work / "out", *data, "--hidden-import",
                "amqtt.plugins.authentication", "--copy-metadata", "amqtt", "station.py")
            folder = work / "out" / "ZhiHou"
        check((folder / "ZhiHou.exe").is_file() and (folder / "_internal").is_dir(), "请提供完整 ZhiHou 目录")
        verify(folder, work)
        if folder != dest:
            shutil.copytree(folder, dest)
        print("PASS - Windows 四角色验收通过", dest)


if __name__ == "__main__":
    main()
