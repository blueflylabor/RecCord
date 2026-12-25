"""Single-user archive. IDs stay decimal strings across Python, SQLite and JS."""
import json
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class Problem(Exception):
    """A message safe to display without echoing private input."""


def snowflake(value):
    value = str(value)
    if not re.fullmatch(r"[1-9][0-9]{0,19}", value):
        raise Problem("消息、用户或频道 ID 格式不正确。")
    return value


def utc(value):
    # Older packages omit the timezone. Store a sortable UTC instant.
    try:
        s = value.strip().replace("Z", "+00:00").replace(" UTC", "+00:00")
        s = re.sub(r"\.(\d{1,6})(?=[+-]|$)", lambda m: "." + m[1].ljust(6, "0"), s)
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    except (ValueError, AttributeError, OverflowError):
        raise Problem("无法读取消息时间。请检查数据包格式。") from None


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
    guild_id TEXT NOT NULL, guild TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, channel TEXT NOT NULL REFERENCES channels(id),
    sent TEXT NOT NULL, body TEXT NOT NULL, files TEXT NOT NULL, source TEXT NOT NULL,
    starred INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS by_time ON messages(sent, id);
CREATE INDEX IF NOT EXISTS by_channel ON messages(channel, sent);
CREATE TABLE IF NOT EXISTS versions (
    id TEXT, body TEXT, files TEXT, source TEXT, archived TEXT
);
CREATE INDEX IF NOT EXISTS history_by_id ON versions(id);
CREATE TABLE IF NOT EXISTS packages (
    digest TEXT PRIMARY KEY, imported TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cursors (
    guild TEXT PRIMARY KEY, newest TEXT NOT NULL, before_id TEXT, pending TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    time TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, ok INTEGER
);
CREATE TRIGGER IF NOT EXISTS after_insert AFTER INSERT ON messages BEGIN
    INSERT INTO settings VALUES ('dirty',1) ON CONFLICT(key) DO UPDATE SET value=value+1;
END;
CREATE TRIGGER IF NOT EXISTS note_import AFTER INSERT ON messages BEGIN
    INSERT INTO settings VALUES ('revision',1) ON CONFLICT(key) DO UPDATE SET value=value+1;
END;
CREATE TRIGGER IF NOT EXISTS note_edit AFTER UPDATE OF body,files ON messages BEGIN
    INSERT INTO settings VALUES ('revision',1) ON CONFLICT(key) DO UPDATE SET value=value+1;
END;
CREATE TRIGGER IF NOT EXISTS after_update AFTER UPDATE ON messages BEGIN
    INSERT INTO settings VALUES ('dirty',1) ON CONFLICT(key) DO UPDATE SET value=value+1;
END;
PRAGMA user_version=1;
"""


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    (root / "inbox").mkdir(mode=0o700, exist_ok=True)
    (root / "backups").mkdir(mode=0o700, exist_ok=True)
    path = root / "archive.sqlite3"
    with connect(path) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] > 1:
            raise Problem("资料库来自更新的版本，请升级 RecCord。")
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    return path


def bind_account(db, owner):
    if not owner:
        return
    owner = snowflake(owner)
    db.execute("INSERT OR IGNORE INTO settings VALUES ('owner',?)", (owner,))
    if db.execute("SELECT value FROM settings WHERE key='owner'").fetchone()[0] != owner:
        raise Problem("账号与当前资料库不匹配。请用 --home 为另一个账号指定独立目录。")


def channel(db, cid, name, kind, gid="", guild=""):
    db.execute("""
        INSERT INTO channels VALUES (?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
          name=coalesce(nullif(excluded.name,''),channels.name),
          kind=CASE WHEN excluded.kind='unknown' THEN channels.kind ELSE excluded.kind END,
          guild_id=coalesce(nullif(excluded.guild_id,''),channels.guild_id),
          guild=coalesce(nullif(excluded.guild,''),channels.guild)
    """, (snowflake(cid), name or "", kind, snowflake(gid) if gid else "", guild or ""))


def save(db, cid, row, source):
    if not isinstance(row, dict):
        raise Problem("消息条目格式不正确。")
    fields = {k.lower(): v for k, v in row.items() if isinstance(k, str)}
    mid = snowflake(fields.get("id"))
    timestamp = utc(fields.get("timestamp"))
    body = fields.get("contents", fields.get("content"))
    if body is None and ("contents" in fields or "content" in fields):
        body = ""
    files = fields.get("attachments") or []
    if isinstance(files, str):
        files = files.split()
    if not isinstance(files, list) or not isinstance(body, str):
        raise Problem("消息缺少正文或附件格式不正确。")
    urls = [f.get("url") if isinstance(f, dict) else f for f in files]
    if not all(isinstance(url, str) for url in urls):
        raise Problem("附件地址格式不正确。")
    files = json.dumps(urls, ensure_ascii=False)
    old = db.execute("SELECT channel,body,files,source FROM messages WHERE id=?", (mid,)).fetchone()
    if not old:
        db.execute("INSERT INTO messages(id,channel,sent,body,files,source) VALUES(?,?,?,?,?,?)",
                   (mid, cid, timestamp, body, files, source))
        return 1, 0
    if old["channel"] != cid:
        raise Problem("同一个消息 ID 对应了不同的频道。")
    if (old["body"], old["files"]) == (body, files):
        return 0, 0
    # Preserve the previous text even if an older package is imported last.
    db.execute("INSERT INTO versions VALUES(?,?,?,?,?)",
               (mid, old["body"], old["files"], old["source"], now()))
    db.execute("UPDATE messages SET body=?,files=?,source=? WHERE id=?", (body, files, source, mid))
    return 0, 1


def overview(db):
    counts = dict(db.execute("""
        SELECT count(*) AS total, count(*) FILTER(WHERE starred) AS stars,
               count(*) FILTER(WHERE files!='[]') AS files,
               count(*) FILTER(WHERE kind='dm') AS dm,
               count(*) FILTER(WHERE kind='group') AS groups,
               count(*) FILTER(WHERE kind='guild') AS guilds
        FROM messages m JOIN channels c ON m.channel=c.id
    """).fetchone())
    channels = [dict(row) for row in db.execute("""
        SELECT c.*, count(*) AS count FROM channels c JOIN messages m ON m.channel=c.id
        GROUP BY c.id ORDER BY max(m.sent) DESC
    """)]
    return {"counts": counts, "channels": channels}


def search(db, query, export=False):
    terms, args = [], []
    filters = {"stars": "starred=1", "files": "files!='[]'", "dm": "kind='dm'",
               "groups": "kind='group'", "guilds": "kind='guild'", "total": "1"}
    terms.append(filters.get(query.get("view"), "1"))
    if query.get("channel"):
        terms.append("channel=?")
        args.append(snowflake(query["channel"]))
    for label, op in (("from", ">="), ("until", "<")):
        if query.get(label):
            terms.append("sent" + op + "?")
            args.append(utc(query[label]))
    text = query.get("q", "").strip()
    if text:
        terms.append("""(instr(lower(body),lower(?)) OR instr(lower(c.name),lower(?))
                        OR instr(lower(c.guild),lower(?)) OR instr(lower(files),lower(?))
                        OR m.id=?)""")
        args.extend([text] * 5)
    clause = " FROM messages m JOIN channels c ON c.id=m.channel WHERE " + " AND ".join(terms)
    order = "ASC" if query.get("asc") else "DESC"
    sql = """SELECT m.*, c.kind, c.name, c.guild, c.guild_id,
             EXISTS(SELECT 1 FROM versions v WHERE v.id=m.id) AS has_history"""
    sql += clause + f" ORDER BY sent {order}, m.id {order}"
    if not export:
        total = db.execute("SELECT count(*)" + clause, args).fetchone()[0]
        sql += " LIMIT 50 OFFSET ?"
        args.append(max(0, int(query.get("offset", 0))))
    rows = db.execute(sql, args)

    def results():
        for row in rows:
            item = dict(row)
            item["files"] = json.loads(item["files"])
            gid = item["guild_id"] or ("@me" if item["kind"] in ("dm", "group") else "")
            item["url"] = f"https://discord.com/channels/{gid}/{item['channel']}/{item['id']}" if gid and item["source"] != "demo" else ""
            yield item

    if export:
        return results()
    return {"total": total, "items": list(results())}


def history(db, mid):
    rows = db.execute("SELECT * FROM versions WHERE id=? ORDER BY rowid DESC", (snowflake(mid),))
    return [dict(row, files=json.loads(row["files"])) for row in rows]


def record(db, action, detail, ok=True):
    db.execute("INSERT INTO events VALUES(?,?,?,?)", (now(), action, detail, ok))
    db.execute("DELETE FROM events WHERE rowid <= (SELECT max(rowid)-100 FROM events)")


def snapshot(path, manual=False):
    folder = path.parent / "backups"
    prefix = "manual" if manual else "auto"
    dest = folder / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        with connect(path) as src, connect(pending) as out:
            src.backup(out, pages=512)
            out.execute("PRAGMA journal_mode=DELETE")
            if out.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise Problem("备份校验失败。")
        pending.replace(dest)
        if not manual:
            for older in sorted(folder.glob("auto-????????-??????-??????.sqlite3"))[:-7]:
                older.unlink()
        return dest
    finally:
        pending.unlink(missing_ok=True)


def restore(source, root):
    """Validate a trusted RecCord snapshot and publish only to a new database."""
    target = root / "archive.sqlite3"
    if any(p.name != "instance.lock" for p in root.iterdir()):
        raise Problem("恢复需要空目录。请使用 --home 指定新目录，原资料库不会被覆盖。")
    if not source.is_file():
        raise Problem("找不到备份文件。")
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        # The source snapshot must not be changed, even on a failed restore.
        src = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            src.execute("PRAGMA trusted_schema=OFF")
            tables = set(row[0] for row in src.execute("SELECT name FROM sqlite_master WHERE type='table'"))
            expected = {"channels","messages","versions","packages","cursors","settings","events"}
            if not expected <= tables or src.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise Problem("文件不是此版本支持的 RecCord 备份。")
            with connect(pending) as out:
                src.backup(out)
                out.execute("PRAGMA trusted_schema=OFF")
                if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or out.execute("PRAGMA foreign_key_check").fetchone():
                    raise Problem("备份完整性检查失败。")
                overview(out)
        finally:
            src.close()
        os.link(pending, target)  # Atomic, fails if another writer already published.
        return target
    except sqlite3.Error:
        raise Problem("无法读取 SQLite 备份。请检查文件是否完整。") from None
    finally:
        pending.unlink(missing_ok=True)
