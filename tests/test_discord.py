import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from reccord.archive import Problem, connect, initialize, search
from reccord.discord import Bot, sync_guild

NEWEST = 1500000000000000000


def message(mid, owner="91", text="我的消息"):
    return {"id":str(mid), "author":{"id":owner}, "channel_id":"12", "guild_id":"101",
            "content":text, "attachments":[], "timestamp":"2026-04-04T10:00:00Z"}


class FakeBot:
    owner = "91"

    def __init__(self, *pages):
        self.pages = list(pages)
        self.queries = []

    def get(self, route, **params):
        if route == "/guilds/101":
            return {"name":"灵感"}
        if route == "/guilds/101/channels":
            return [{"id":"12","name":"日志"}]
        if route != "/guilds/101/messages/search":
            raise AssertionError(route)
        self.queries.append(params)
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return {"messages":[[r] for r in page]}


class DiscordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = initialize(Path(tmp.name))

    def test_paginated_author_filter_and_overlap(self):
        bot = FakeBot([message(NEWEST), message(NEWEST-1,"98","其他人的发言")],
                      [message(NEWEST-2)], [], [message(NEWEST+1), message(NEWEST)], [])
        self.assertEqual(sync_guild(self.path, bot, "101"), (2,0,True))
        self.assertEqual(bot.queries[0]["author_id"],"91")
        self.assertEqual(bot.queries[1]["max_id"], str(NEWEST))
        self.assertEqual(sync_guild(self.path, bot, "101"), (1,0,True))
        self.assertEqual(bot.queries[3]["min_id"], NEWEST - (86400000 << 22))
        with connect(self.path) as db:
            self.assertEqual(search(db, {})["total"], 3)
            self.assertNotIn("其他人的发言","\n".join(db.iterdump()))

    def test_interruption_resumes_page_without_skipping(self):
        bot = FakeBot([message(NEWEST)], Problem("offline"), [message(NEWEST-1)], [])
        with self.assertRaises(Problem):
            sync_guild(self.path, bot, "101")
        with connect(self.path) as db:
            saved = db.execute("SELECT * FROM cursors").fetchone()
            self.assertEqual(saved["newest"],"0")
            self.assertEqual(saved["before_id"],str(NEWEST))
        self.assertEqual(sync_guild(self.path, bot, "101", page_limit=1), (1,0,False))
        self.assertEqual(sync_guild(self.path, bot, "101"), (0,0,True))
        with connect(self.path) as db:
            self.assertEqual(search(db, {})["total"],2)
            self.assertEqual(db.execute("SELECT newest FROM cursors").fetchone()[0],str(NEWEST))

    def test_empty_content_does_not_move_cursor(self):
        with self.assertRaisesRegex(Problem, "Message Content"):
            sync_guild(self.path, FakeBot([message(NEWEST,text="")]), "101")
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cursors").fetchone()[0],0)

    def test_api_retry_and_bot_auth(self):
        bot = Bot("synthetic-value", "91", ["101"])

        def response(status, data):
            body = io.BytesIO(json.dumps(data).encode())
            body.status = status
            body.headers = {}
            return body

        limits = HTTPError("https://discord.com/",429,"limited",{"Retry-After":"1"},io.BytesIO(b""))
        results = [limits,response(202,{"retry_after":2}),response(200,{"messages":[]})]
        with patch.object(bot.opener,"open",side_effect=results) as request, patch("time.sleep") as wait:
            self.assertEqual(bot.get("/guilds/101/messages/search"),{"messages":[]})
            self.assertEqual(wait.call_count,2)
            self.assertEqual(request.call_args[0][0].get_header("Authorization"),"Bot synthetic-value")

    def test_non_numeric_guild_rejected(self):
        with self.assertRaises(Problem):
            Bot("demo", "91", ["101/other"])
