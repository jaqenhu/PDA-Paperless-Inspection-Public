"""Windows double-click controls. Only the managed process observes its stop file."""
# The stop command signals the managed process through a file.

import json
import msvcrt
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psycopg

import local

URL = "http://127.0.0.1:8126"
RUN = local.LOCAL / "windows-service.pid"
LOG = local.LOCAL / "windows-service.log"


def listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def ready():
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with client.open(URL + "/healthz", timeout=2) as response:
            if json.load(response).get("status") != "ok":
                return False
        with client.open(URL + "/", timeout=2) as response:
            return "设备巡检" in response.read().decode()
    except (OSError, ValueError, AttributeError):
        return False


def stop_file(pid):
    return local.LOCAL / f"windows-stop-{pid}"


def serve():
    import uvicorn

    os.environ["INSPECTION_ENV"] = "development"
    os.environ.pop("INSPECTION_URL", None)
    local.start()
    from backend.bootstrap import initialize

    initialize()
    pid = os.getpid()
    signal = stop_file(pid)
    signal.unlink(missing_ok=True)

    async def check_stop():
        if signal.exists():
            server.should_exit = True

    server = uvicorn.Server(
        uvicorn.Config(
            "backend.api:app",
            host="127.0.0.1",
            port=8126,
            access_log=False,
            callback_notify=check_stop,
            timeout_notify=1,
            timeout_graceful_shutdown=8,
        )
    )
    RUN.write_text(str(pid))
    try:
        server.run()
    finally:
        signal.unlink(missing_ok=True)
        RUN.unlink(missing_ok=True)


def start():
    if not Path("dist/index.html").is_file():
        raise RuntimeError("缺少前端文件，请先执行 npm.cmd run build")
    if listening(8126):
        if not ready():
            raise RuntimeError("8126 已占用或服务尚未就绪，请检查后重试。")
        print("巡检系统已在运行。")
    else:
        with LOG.open("ab") as log:
            proc = subprocess.Popen(
                [sys.executable, "-X", "utf8", "-u", __file__, "serve"],
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError(f"启动失败，请查看 {LOG}")
            if ready():
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(f"启动等待超时，请查看 {LOG}")
    print("巡检系统已就绪", URL)
    if not os.getenv("INSPECTION_NO_BROWSER"):
        os.startfile(URL)


def stop():
    if listening(8126):
        if not RUN.exists():
            raise RuntimeError(
                "8126 未由本脚本启动，未停止任何服务。请先在原终端按 Ctrl+C。"
            )
        signal = stop_file(int(RUN.read_text()))
        signal.touch()
        for _ in range(80):
            if not RUN.exists() and not listening(8126):
                break
            time.sleep(0.25)
        else:
            signal.unlink(missing_ok=True)
            raise RuntimeError("Web 服务尚未退出，保留数据库运行。")
    if not listening(local.PORT):
        print("巡检系统已关闭。")
        return
    with psycopg.connect(
        host="127.0.0.1",
        port=local.PORT,
        user="inspection",
        dbname="postgres",
        password=local.KEY.read_text().strip(),
        connect_timeout=3,
    ) as db:
        if not Path(db.execute("SHOW data_directory").fetchone()[0]).samefile(
            local.DATA
        ):
            raise RuntimeError("数据库目录不匹配，未执行停止操作。")
        if db.execute("""SELECT 1 FROM pg_stat_activity
            WHERE backend_type='client backend' AND pid<>pg_backend_pid() LIMIT 1""").fetchone():
            print("Web 服务已关闭，另有连接使用数据库，已保留数据库运行。")
            return
    local.pg("pg_ctl", "-D", local.DATA, "-m", "smart", "-w", "stop")
    print("巡检系统与本地数据库已关闭。")


if __name__ == "__main__":
    os.chdir(local.ROOT)
    local.LOCAL.mkdir(exist_ok=True)
    if sys.argv[1:] == ["serve"]:
        serve()
    else:
        try:
            with (local.LOCAL / "windows-control.lock").open("a+b") as lock:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                {"start": start, "stop": stop}[sys.argv[1]]()
        except (
            OSError,
            ValueError,
            RuntimeError,
            subprocess.CalledProcessError,
            psycopg.Error,
        ) as exc:
            print("操作未完成", exc, file=sys.stderr)
            sys.exit(1)
