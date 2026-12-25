"""Loopback-only UI. Private data is never included in URLs or access logs."""
import json
import secrets
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import archive, packages, demo
from .archive import Problem, connect
from .service import Service, export_lines, friendly

WEB = Path(__file__).parent / "web"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/styles.css": ("styles.css", "text/css"), "/mark.svg": ("mark.svg", "image/svg+xml")}


class LocalServer(ThreadingHTTPServer):
    def __init__(self, service, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.service = service
        self.demo_dir = tempfile.TemporaryDirectory()
        self.demo_lock = threading.Lock()
        self.demo = None
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.key = secrets.token_urlsafe(32)

    def server_close(self):
        super().server_close()
        if hasattr(self, "demo_dir"):
            self.demo_dir.cleanup()

    def preview(self):
        with self.demo_lock:
            if self.demo is None:
                self.demo = Service(Path(self.demo_dir.name))
                with connect(self.demo.path) as db:
                    demo.populate(db)
            return self.demo


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def common_headers(self, status, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                         "object-src 'none'; form-action 'none'")

    def send(self, data, status=200, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.common_headers(status, mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in ASSETS:
            return self.send({}, 404)
        name, mime = ASSETS[self.path]
        data = (WEB / name).read_bytes()
        if name == "index.html":
            data = data.replace(b"__SESSION__", self.server.key.encode())
        self.send(data, mime=mime)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != self.server.origin
                or self.headers.get("X-RecCord") != self.server.key):
            return self.send({"error": "本地会话已过期，请刷新页面。"}, 403)
        try:
            self.connection.settimeout(90)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= (packages.MAX_UPLOAD if self.path == "/api/import" else 65536):
                raise Problem("文件为空或过大。大于 2 GiB 的 ZIP 可通过自动导入目录读取。")
            self.library = self.server.service
            if self.headers.get("X-Library") == "demo":
                if self.path not in ("/api/search", "/api/overview", "/api/star", "/api/export", "/api/history"):
                    raise Problem("请先退出示例库。")
                self.library = self.server.preview()
            if self.path == "/api/import":
                with tempfile.TemporaryFile(dir=self.server.service.path.parent) as tmp:
                    while size:
                        block = self.rfile.read(min(1024 * 1024, size))
                        if not block:
                            raise Problem("文件未传输完整。")
                        tmp.write(block)
                        size -= len(block)
                    tmp.seek(0)
                    message = self.server.service.upload(tmp)
                return self.send({"message": message})
            args = json.loads(self.rfile.read(size))
            if self.path == "/api/export":
                return self.download(args)
            self.send(self.action(args))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            self.send({"error": friendly(exc)}, 400)

    def action(self, args):
        service = self.library
        if self.path == "/api/status":
            return service.status()
        if self.path == "/api/star":
            service.star(args["id"], args["value"])
            return {}
        if self.path == "/api/sync":
            service.pending.set()
            return {"message": "已安排扫描导入目录" + ("和同步 Discord" if service.bot else "")}
        if self.path == "/api/backup":
            path = service.backup(True)
            return {"message": "已创建并校验备份 " + path.name}
        with connect(service.path) as db:
            db.execute("BEGIN")
            if self.path == "/api/search":
                return archive.search(db, args)
            if self.path == "/api/history":
                return archive.history(db, args["id"])
            if self.path == "/api/overview":
                return archive.overview(db)
        raise Problem("不支持的操作。")

    def download(self, args):
        fmt = "json" if args.get("format") == "json" else "md"
        with connect(self.library.path) as db:
            with tempfile.TemporaryFile() as output:
                for part in export_lines(db, args, fmt):
                    output.write(part.encode())
                self.common_headers(200, "application/json" if fmt == "json" else "text/markdown")
                self.send_header("Content-Disposition", f'attachment; filename="RecCord.{fmt}"')
                self.send_header("Content-Length", str(output.tell()))
                self.end_headers()
                output.seek(0)
                for block in iter(lambda: output.read(65536), b""):
                    self.wfile.write(block)
