import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from reccord import archive
from reccord.archive import Problem, connect, overview, search
from reccord.service import Service, export_lines


MID = 1234567890123456789
CONTENT = "写下 100% 的灵感_ + SQLite\n<script>危险</script>"


def package(rows=None, owner="91", extra=None):
    if rows is None:
        rows = [dict(ID=MID, Timestamp="2026-04-04 10:11:23.1", Contents=CONTENT,
                     Attachments="https://cdn.example/1.png https://cdn.example/2.md")]
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as z:
        def add(name, data):
            z.writestr("Data/" + name, json.dumps(data, ensure_ascii=False))
        if owner:
            add("Account/user.json", {"id":owner, "email":"do-not-save@example.invalid"})
        add("Messages/index.json", {"11":"Direct Message with Alex"})
        add("Messages/c12/channel.json", {"type":"GUILD_TEXT", "name":"读书", "guild":{"name":"写作组", "id":"101"}})
        add("Messages/c12/messages.json", rows)
        add("Messages/11/channel.json", {"type":1})
        z.writestr("Data/messages/11/messages.csv",
                   '\ufeffID,Timestamp,Contents,Attachments\r\n2,2026-04-05T05:30:00+08:00,"多行,\n你好",\r\n')
        add("Messages/c13/channel.json", {"type":"GROUP_DM", "name":"聚会"})
        add("Messages/c13/messages.json", [{"id":"3","timestamp":"2026-04-01 11:10:00","contents":"",
                                           "attachments":[{"url":"https://cdn.example/file.pdf"}]}])
        z.writestr("../Messages/c99/messages.json", "[{}]")
        if extra:
            for path, data in extra.items():
                z.writestr(path, data)
    file.seek(0)
    return file


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Service(self.root)
        self.path = self.app.path

    def test_package_types_and_precision(self):
        self.app.upload(package())
        with connect(self.path) as db:
            stats = overview(db)["counts"]
            self.assertEqual(stats, dict(total=3, files=2, stars=0, dm=1, groups=1, guilds=1))
            rows = search(db, {})["items"]
            self.assertEqual(rows[1]["id"], str(MID))
            self.assertEqual(rows[1]["sent"], "2026-04-04T10:11:23.100+00:00")
            self.assertEqual(rows[1]["url"], f"https://discord.com/channels/101/12/{MID}")
            self.assertEqual(len(rows[1]["files"]), 2)
            self.assertEqual(rows[0]["body"], "多行,\n你好")
            self.assertEqual(rows[0]["url"], "https://discord.com/channels/@me/11/2")
            self.assertEqual(rows[0]["name"], "Alex")
            self.assertNotIn("do-not-save", "\n".join(db.iterdump()))
            self.assertEqual(rows[2]["files"], ["https://cdn.example/file.pdf"])

    def test_filters_and_dates(self):
        self.app.upload(package())
        with connect(self.path) as db:
            for q in ["写作组", "读书", "灵感_", "SQLite", "SQLITE", "100%", "file.pdf", str(MID)]:
                self.assertEqual(search(db, {"q":q})["total"], 1, q)
            self.assertEqual(search(db, {"q":"%_' OR 1=1"})["total"], 0)
            self.assertEqual(search(db, {"channel":"11","view":"dm"})["total"], 1)
            self.assertEqual(search(db, {"from":"2026-04-04T00:00:00Z",
                                         "until":"2026-04-04T21:30:00Z"})["total"], 1)
            self.assertEqual(search(db, {"asc":True})["items"][0]["id"], "3")

    def test_dedup_updates_preserve_stars_and_old_text(self):
        file = package()
        self.app.upload(file)
        self.app.star(str(MID), True)
        file.seek(0)
        self.assertIn("已导入过", self.app.upload(file))
        self.app.upload(package([dict(ID=MID, Timestamp="2026-04-04 10:11:23", Contents="新正文")]))
        with connect(self.path) as db:
            self.assertEqual(search(db, {"view":"stars"})["items"][0]["body"], "新正文")
            self.assertEqual(db.execute("SELECT body FROM versions").fetchone()[0], CONTENT)
            self.assertEqual(overview(db)["counts"]["total"], 3)

    def test_invalid_archive_rolls_back_whole_batch(self):
        self.app.upload(package())
        with self.assertRaises(Problem):
            self.app.upload(package([dict(ID=MID, Timestamp="2026-04-04 10:11:23", Contents="错"), {}]))
        with self.assertRaises(Problem):
            self.app.upload(io.BytesIO(b"corrupt"))
        with self.assertRaises(Problem):
            self.app.upload(package(extra={"Data/Messages/c40/messages.json":"bad"}))
        with connect(self.path) as db:
            self.assertEqual(search(db, {"q":"灵感"})["total"], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM packages").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM versions").fetchone()[0], 0)
        self.assertFalse(self.app.status()["events"][0]["ok"])

    def test_bound_owner_rejects_another_account(self):
        self.app.upload(package(owner="123"))
        with self.assertRaisesRegex(Problem, "账号"):
            self.app.upload(package(owner="456"))
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='owner'").fetchone()[0],"123")

    def test_inbox_restart_and_repair(self):
        file = self.root / "inbox" / "data.ZIP"
        file.write_bytes(b"unfinished")
        os.utime(file,(0,0))
        self.app.cycle()
        self.assertFalse(self.app.status()["events"][0]["ok"])
        file.write_bytes(package(owner=None).getvalue())
        os.utime(file,(0,0))
        self.app.cycle()
        self.app.cycle()
        Service(self.root).cycle()
        with connect(self.path) as db:
            self.assertEqual(overview(db)["counts"]["total"], 3)
        self.assertTrue(file.is_file())
        self.assertEqual(len(list((self.root / "backups").glob("auto-*"))), 1)

    def test_export_is_complete_and_filtered(self):
        rows = [dict(ID=i+100,Timestamp="2026-04-03T11:00:00Z",Contents=CONTENT) for i in range(110)]
        self.app.upload(package(rows))
        with connect(self.path) as db:
            self.assertEqual(len(search(db, {})["items"]), 50)
            self.assertEqual(len(search(db, {"offset":100})["items"]), 12)
            data = json.loads("".join(export_lines(db, {"view":"guilds"}, "json")))
            self.assertEqual(len(data),110)
            md = "".join(export_lines(db, {"q":"灵感"}, "md"))
            self.assertIn("    <script>",md)
            self.assertNotIn("多行",md)
            self.assertEqual(md.count("回到 Discord"),110)

    def test_backups_are_independent_and_rotated(self):
        self.app.upload(package())
        manual = self.app.backup(True)
        for i in range(9):
            self.app.star("3", i % 2 == 0)
            self.app.cycle()
        self.assertEqual(len(list(manual.parent.glob("auto-*.sqlite3"))),7)
        other = self.root / "restored"
        other.mkdir()
        shutil.copyfile(manual, other / "archive.sqlite3")
        with connect(Service(other).path) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(overview(db)["counts"]["total"],3)
            self.assertEqual(overview(db)["counts"]["stars"],0)

    def test_backup_failure_can_retry(self):
        with patch.object(archive, "snapshot", side_effect=OSError):
            with self.assertRaisesRegex(Problem, "已保存"):
                self.app.upload(package())
        self.app.cycle()
        self.assertEqual(len(list((self.root / "backups").glob("auto-*"))),1)

    def test_restore_with_integrity_check_and_overwrite_guard(self):
        self.app.upload(package())
        self.app.star("2", True)
        snapshot = self.app.backup(True)
        dest = self.root / "new"
        dest.mkdir()
        target = archive.restore(snapshot, dest)
        self.assertEqual(target, dest / "archive.sqlite3")
        with connect(target) as db:
            self.assertEqual(overview(db)["counts"]["stars"], 1)
        with self.assertRaisesRegex(Problem, "空目录"):
            archive.restore(snapshot, dest)

    def test_restore_rejects_bad_snapshot(self):
        file = self.root / "broken.sqlite3"
        file.write_bytes(b"not a database")
        dest = self.root / "fresh"
        dest.mkdir()
        with self.assertRaises(Problem):
            archive.restore(file, dest)
        self.assertFalse((dest / "archive.sqlite3").exists())

    def test_history_and_revision(self):
        self.app.upload(package())
        rev = self.app.status()["revision"]
        self.app.star("2", True)
        self.assertEqual(self.app.status()["revision"], rev)
        self.app.upload(package([dict(ID=MID, Timestamp="2026-04-04 10:11:23", Contents="新版")]))
        self.assertNotEqual(self.app.status()["revision"], rev)
        with connect(self.path) as db:
            self.assertEqual(search(db, {"q":"新版"})["items"][0]["has_history"], 1)
            self.assertEqual(archive.history(db, MID)[0]["body"], CONTENT)
