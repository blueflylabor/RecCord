import argparse
import fcntl
import getpass
import os
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__
from .archive import Problem, restore
from .discord import Bot
from .server import LocalServer
from .service import Service, friendly


def default_home():
    base = "Library/Application Support/RecCord" if sys.platform == "darwin" else ".local/share/reccord"
    return Path.home() / base


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="reccord", description="RecCord · Discord 个人消息备份")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--home", type=Path, default=default_home(), help="独立资料库目录")
    parser.add_argument("--port", type=int, default=0, help="指定本地端口，默认自动分配")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--bot", action="store_true", help="交互式输入服务器、个人 ID 与 Bot 密钥")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("restore", help="将备份恢复到全新资料库").add_argument("snapshot", type=Path)
    sub.add_parser("backup", help="创建可独立恢复的 SQLite 快照")
    sub.add_parser("sync", help="扫描导入目录并执行一轮 Bot 同步")
    sub.add_parser("import", help="导入官方数据包").add_argument("zip", type=Path)
    args = parser.parse_args()
    root = args.home.expanduser().resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / "instance.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            url = lock.read().strip()
            if not args.action and not args.bot and url.startswith("http://127.0.0.1:"):
                print("RecCord 已在运行", url)
                if not args.no_browser:
                    webbrowser.open(url)
                return
            raise Problem("此资料库正在使用，请先退出另一个 RecCord 进程。")
        lock.truncate(0)
        if args.action == "restore":
            print(restore(args.snapshot.expanduser(), root))
            return
        bot = None
        if args.action in (None, "sync"):
            if args.bot:
                print("仅使用 Discord Developer Portal 签发的 Bot 密钥，本次输入不会写入配置文件。")
                owner = input("你的 Discord 用户 ID > ").strip()
                guilds = input("已授权的服务器 ID，多个用英文逗号分隔 > ").strip()
                token = getpass.getpass("Bot 密钥（输入时不显示）> ").strip()
                if not token or any(ch.isspace() for ch in token):
                    raise Problem("缺少 Bot 密钥或格式有误。")
                bot = Bot(token, owner, guilds.split(","))
            else:
                bot = Bot.configured()
        service = Service(root, bot)
        if args.action == "backup":
            print(service.backup(True))
        elif args.action == "import":
            with args.zip.open("rb") as file:
                print(service.upload(file))
        elif args.action == "sync":
            version = service.status()["version"]
            service.cycle(True)
            status = service.status()
            events = status["events"][:status["version"] - version]
            for event in reversed(events):
                print(event["action"], event["detail"])
            if any(not event["ok"] for event in events):
                raise SystemExit(1)
            if not events:
                print("没有新的数据包。")
        else:
            with LocalServer(service, args.port) as http:
                lock.write(http.origin)
                lock.flush()
                print(f"RecCord {__version__}   {http.origin}\n资料库 {root}\n关闭终端或按 Ctrl+C 停止同步。", flush=True)
                threading.Thread(target=service.run, daemon=True).start()
                if not args.no_browser:
                    webbrowser.open(http.origin)
                http.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已退出 RecCord。")
    except EOFError:
        sys.exit("未完成输入，已退出。")
    except (OSError, Problem) as error:
        sys.exit(friendly(error))
