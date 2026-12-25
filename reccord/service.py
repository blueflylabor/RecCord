"""Coordinate local reads, serial imports and automatic backups."""
import json
import threading
import time

from . import archive, packages
from .archive import Problem, connect, record
from .discord import sync_guild


def friendly(exc):
    if isinstance(exc, Problem):
        return str(exc)
    if isinstance(exc, OSError):
        return "文件读写失败，请检查路径、权限与磁盘空间。"
    return f"操作未完成（{type(exc).__name__}），请检查文件格式和资料库。"


class Service:
    def __init__(self, root, bot=None):
        self.path = archive.initialize(root)
        self.bot = bot
        self.lock = threading.RLock()
        self.pending = threading.Event()
        self.activity = ""
        self.seen = {}
        self.next_sync = 0
        if bot:
            with connect(self.path) as db:
                archive.bind_account(db, bot.owner)

    def upload(self, file):
        with self.lock:
            self.activity = "正在导入数据包"
            try:
                with connect(self.path) as db:
                    result = packages.load(db, file)
                if result is None:
                    return "已导入过这个数据包，未重复写入。"
                self.backup_if_changed()
                return f"导入完成，新增 {result[0]} 条，更新 {result[1]} 条"
            except Exception as exc:
                self.failure("导入数据包", exc)
                raise
            finally:
                self.activity = ""

    def failure(self, action, exc):
        with connect(self.path) as db:
            record(db, action, friendly(exc), False)

    def backup(self, manual):
        with self.lock:
            with connect(self.path) as db:
                version = db.execute("SELECT value FROM settings WHERE key='dirty'").fetchone()
            location = archive.snapshot(self.path, manual)
            with connect(self.path) as db:
                if version:
                    db.execute("DELETE FROM settings WHERE key='dirty' AND value=?", (version[0],))
                record(db, "手动备份" if manual else "自动备份", location.name)
            return location

    def backup_if_changed(self):
        with self.lock:
            with connect(self.path) as db:
                dirty = db.execute("SELECT 1 FROM settings WHERE key='dirty'").fetchone()
            if dirty:
                try:
                    self.backup(False)
                except Exception as exc:
                    self.failure("自动备份", exc)
                    raise Problem("消息已保存，但备份未完成。请检查磁盘空间，将自动重试。") from None

    def star(self, mid, enabled):
        with self.lock, connect(self.path) as db:
            cur = db.execute("UPDATE messages SET starred=? WHERE id=?", (int(bool(enabled)), archive.snowflake(mid)))
            if not cur.rowcount:
                raise Problem("找不到消息。")

    def status(self):
        with connect(self.path) as db:
            events = [dict(r) for r in db.execute("SELECT * FROM events ORDER BY rowid DESC LIMIT 10")]
            version = db.execute("SELECT ifnull(max(rowid),0) FROM events").fetchone()[0]
            revision = db.execute("SELECT value FROM settings WHERE key='revision'").fetchone()
        return dict(events=events, version=version, revision=revision[0] if revision else "0",
                    root=str(self.path.parent),
                    bot=len(self.bot.guilds) if self.bot else 0, activity=self.activity)

    def scan(self):
        for file in sorted((self.path.parent / "inbox").iterdir()):
            if file.suffix.lower() != ".zip" or file.is_symlink() or not file.is_file():
                continue
            stat = file.stat()
            key = (stat.st_size, stat.st_mtime_ns)
            if self.seen.get(file) == key or time.time() - stat.st_mtime < 3:
                continue
            self.seen[file] = key
            try:
                stream = file.open("rb")
            except OSError as exc:
                self.failure("读取数据包", exc)
                continue
            with stream:
                try:
                    self.upload(stream)
                except Exception:
                    # upload already recorded the failure. Retry changed files on next scan.
                    continue

    def cycle(self, force=False):
        if force:
            self.seen.clear()
        self.scan()
        if self.bot and (force or time.monotonic() >= self.next_sync):
            partial = False
            for gid in self.bot.guilds:
                self.activity = "正在同步 Discord"
                try:
                    a, u, complete = sync_guild(self.path, self.bot, gid)
                    partial |= not complete
                    label = "同步完成" if complete else "历史回填中"
                    with connect(self.path) as db:
                        record(db, f"{label} · {gid}", f"新增 {a} 条，更新 {u} 条")
                except Exception as exc:
                    self.failure(f"同步失败 · {gid}", exc)
                finally:
                    self.activity = ""
            self.next_sync = time.monotonic() + (10 if partial else 300)
        self.backup_if_changed()

    def run(self):
        while True:
            forced = self.pending.is_set()
            self.pending.clear()
            try:
                self.cycle(forced)
            except Exception as exc:
                self.failure("后台任务", exc)
            self.pending.wait(10)


def export_lines(db, query, fmt):
    """Stream without loading the complete archive into RAM."""
    if fmt == "json":
        yield "[\n"
    else:
        yield "# RecCord\n\n"
    for i, row in enumerate(archive.search(db, query, export=True)):
        if fmt == "json":
            yield (",\n" if i else "") + json.dumps(row, ensure_ascii=False)
        else:
            title = " / ".join(filter(None, (row["guild"], row["name"] or row["channel"])))
            stamp = row["sent"][:19].replace("T", " ")
            yield f"## {stamp} UTC · {title}\n\n"
            # Indent untrusted content as text, including HTML and image references.
            yield "".join("    " + line + "\n" for line in row["body"].split("\n")) + "\n"
            for url in row["files"]:
                yield f"    {url}\n"
            if row["url"]:
                yield f"\n[回到 Discord]({row['url']})\n"
            yield "\n"
    if fmt == "json":
        yield "\n]\n"
