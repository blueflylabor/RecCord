"""Discord Data Package reader. Never extract paths from a ZIP."""
import csv
import hashlib
import io
import json
import re
import zipfile

from . import archive
from .archive import Problem

MAX_UPLOAD = 2 * 1024**3
MAX_MEMBER = 128 * 1024**2
TRANSCRIPT = re.compile(r"((?:[^/]+/)*messages/)(c?([0-9]+)/)messages\.(json|csv)$")


def digest(file):
    sha = hashlib.sha256()
    for block in iter(lambda: file.read(1024 * 1024), b""):
        sha.update(block)
    file.seek(0)
    return sha.hexdigest()


def read_rows(z, item):
    with z.open(item) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
        if item.filename.lower().endswith(".csv"):
            reader = csv.DictReader(stream, strict=True)
            keys = {k.lower() for k in reader.fieldnames or []}
            if not {"id", "timestamp"} <= keys or not keys.intersection({"content", "contents"}):
                raise Problem("CSV 缺少消息列。")
            yield from reader
        else:
            data = json.load(stream)
            if isinstance(data, dict):
                data = data.get("messages")
            if not isinstance(data, list):
                raise Problem("无法识别消息列表。")
            yield from data


def load(db, file):
    checksum = digest(file)
    if db.execute("SELECT 1 FROM packages WHERE digest=?", (checksum,)).fetchone():
        return None
    try:
        with zipfile.ZipFile(file) as z:
            return ingest(db, z, checksum)
    except (zipfile.BadZipFile, RuntimeError, EOFError, ValueError, csv.Error, UnicodeError):
        raise Problem("无法读取 ZIP 或消息文件。请检查文件是否完整、未加密且格式正确。") from None


def ingest(db, z, checksum):
    entries = {}
    transcripts = []
    roots = set()
    for item in z.infolist():
        path = item.filename.lower().replace("\\", "/")
        if path.startswith("/") or ".." in path.split("/") or "__macosx/" in path:
            continue
        if path in entries and not item.is_dir():
            raise Problem("数据包里有重复的文件路径。")
        entries[path] = item
        match = TRANSCRIPT.fullmatch(path)
        if match:
            roots.add(match[1])
            transcripts.append((match[1] + match[2], match[3], item))
    if len(roots) != 1:
        raise Problem("请提供包含一个 Messages 目录的 Discord 官方 ZIP 数据包。")
    root = roots.pop()
    if any(item.file_size > MAX_MEMBER for _, _, item in transcripts):
        raise Problem("单个会话超过 128 MiB，当前版本暂不支持。")
    if sum(item.file_size for _, _, item in transcripts) > 4 * 1024**3:
        raise Problem("消息文件解压后超过 4 GiB。")

    def metadata(name):
        item = entries.get(name)
        if item is None:
            return {}
        if item.file_size > 32 * 1024**2:
            raise Problem("数据包的索引或账号信息过大。")
        value = json.loads(z.read(item).decode("utf-8-sig"))
        if not isinstance(value, dict):
            raise Problem("无法识别数据包的索引或频道信息。")
        return value

    db.execute("BEGIN IMMEDIATE")
    owner = metadata(root[:-len("messages/")] + "account/user.json").get("id")
    archive.bind_account(db, owner)
    names = metadata(root + "index.json")
    added = updated = 0
    for folder, cid, item in transcripts:
        meta = metadata(folder + "channel.json")
        if str(meta.get("id", cid)) != cid:
            raise Problem("频道 ID 与文件夹名称不一致。")
        guild = meta.get("guild") or {}
        if not isinstance(guild, dict):
            guild = {"id": guild}
        gid = guild.get("id") or meta.get("guild_id")
        label = names.get(cid) or names.get("c" + cid) or ""
        if label == "None" or not isinstance(label, str):
            label = ""
        name = meta.get("name") or label
        kind = str(meta.get("type")).upper()
        if gid or kind.startswith("GUILD") or kind in ("0", "2", "5", "10", "11", "12", "15"):
            kind = "guild"
        elif kind in ("GROUP_DM", "3"):
            kind = "group"
        elif kind in ("DM", "1") or label.startswith("Direct Message with "):
            name = name.removeprefix("Direct Message with ")
            kind = "dm"
        else:
            kind = "unknown"
        archive.channel(db, cid, name, kind, gid, guild.get("name"))
        for row in read_rows(z, item):
            a, u = archive.save(db, cid, row, "package")
            added += a
            updated += u
    db.execute("INSERT INTO packages VALUES(?,?)", (checksum, archive.now()))
    archive.record(db, "导入数据包", f"新增 {added} 条，更新 {updated} 条")
    return added, updated
