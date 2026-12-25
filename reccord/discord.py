"""Opt-in Discord Bot API client. Only use official guild search for this author."""
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import archive
from .archive import Problem, snowflake


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Bot:
    def __init__(self, token, owner, guilds):
        self._token = token
        self.owner = snowflake(owner)
        self.guilds = list(dict.fromkeys(snowflake(g.strip()) for g in guilds))
        self.opener = build_opener(NoRedirect)
        self.ready_at = 0

    @classmethod
    def configured(cls):
        token = os.environ.get("RECCORD_BOT_TOKEN", "").strip()
        owner = os.environ.get("RECCORD_USER_ID", "").strip()
        guilds = os.environ.get("RECCORD_GUILD_IDS", "").strip()
        if not (token or owner or guilds):
            return None
        if not all((token, owner, guilds)) or any(ch.isspace() for ch in token):
            raise Problem("请检查 Bot 配置，需同时提供 Bot 密钥、个人 ID 和服务器 ID。")
        return cls(token, owner, guilds.split(","))

    def get(self, route, **params):
        url = "https://discord.com/api/v10" + route
        if params:
            url += "?" + urlencode(params)
        req = Request(url, headers={"Authorization": "Bot " + self._token,
                                    "User-Agent": "DiscordBot (https://localhost, 0.1.0)"})
        for attempt in range(4):
            wait = self.ready_at - time.monotonic()
            if wait > 20:
                raise Problem("Discord 要求延迟请求，将在下一轮重试。")
            if wait > 0:
                time.sleep(wait)
            try:
                with self.opener.open(req, timeout=20) as res:
                    body = json.load(res)
                    if res.headers.get("X-RateLimit-Remaining") == "0":
                        self.ready_at = time.monotonic() + float(res.headers.get("X-RateLimit-Reset-After", 1))
                    if res.status == 202:
                        self.ready_at = max(self.ready_at, time.monotonic() + max(1, float(body.get("retry_after", 1))))
                        continue
                    return body
            except HTTPError as exc:
                with exc:
                    if exc.code == 429:
                        delay = exc.headers.get("Retry-After")
                        if not delay:
                            delay = json.load(exc).get("retry_after", 5)
                        self.ready_at = time.monotonic() + max(1, float(delay))
                        continue
                    if exc.code in (401, 403, 404):
                        raise Problem(f"Discord 返回 {exc.code}，请检查 Bot 密钥、服务器 ID、消息权限和 Message Content Intent。")
                    if exc.code < 500:
                        raise Problem(f"Discord 请求失败（{exc.code}）。")
            except (URLError, TimeoutError, OSError):
                pass
            self.ready_at = time.monotonic() + 2 ** attempt
        raise Problem("Discord 暂时不可用或仍在建立索引，已保留同步进度。")


def sync_guild(path, bot, gid, page_limit=20):
    """Page backwards. Publish the newest ID only after exhausting the older pages."""
    with archive.connect(path) as db:
        archive.bind_account(db, bot.owner)
        cursor = db.execute("SELECT newest,before_id,pending FROM cursors WHERE guild=?", (gid,)).fetchone()
        known = {row[0] for row in db.execute("SELECT id FROM channels WHERE guild_id=?", (gid,))}
    newest, before, pending = cursor or ("0", None, None)
    # Revisit the last 24h of snowflakes for delayed indexing and recent edits.
    minimum = max(0, int(newest) - (86400000 << 22))
    route = "/guilds/" + snowflake(gid)
    names = None
    guild_name = ""
    added = updated = 0
    for _ in range(page_limit):
        params = dict(author_id=bot.owner, sort_by="timestamp", sort_order="desc", limit=25)
        if minimum:
            params["min_id"] = minimum
        if before:
            params["max_id"] = before
        payload = bot.get(route + "/messages/search", **params)
        rows = [r for group in payload["messages"] for r in group
                if r.get("author", {}).get("id") == bot.owner
                and r.get("guild_id", gid) == gid]
        if not rows:
            if payload["messages"] or payload.get("doing_deep_historical_index"):
                raise Problem("搜索结果未就绪或作者不匹配，已保留同步进度。")
            with archive.connect(path) as db:
                db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?,NULL,NULL)", (gid, pending or newest))
            return added, updated, True

        ids = [int(snowflake(r["id"])) for r in rows]
        if (before and max(ids) >= int(before)) or min(ids) <= minimum:
            raise Problem("Discord 分页结果异常，已暂停该服务器的同步。")
        if any(not r.get("content") and not r.get("attachments") and
               not r.get("sticker_items") and not r.get("embeds") and
               r.get("type", 0) in (0, 19) and not r.get("poll") and
               not r.get("message_snapshots") for r in rows):
            raise Problem("收到空白消息，已暂停以防漏存。请检查 Message Content Intent。")
        missing = {snowflake(r["channel_id"]) for r in rows} - known
        if missing and names is None:
            guild_name = bot.get(route).get("name", "")
            names = {c["id"]: c.get("name", "") for c in bot.get(route + "/channels")}
        if names is not None:
            names.update({c["id"]: c.get("name", "") for c in payload.get("threads", [])})
        before = str(min(ids))
        pending = str(max(int(pending or newest), max(ids)))
        with archive.connect(path) as db:
            for cid in missing:
                archive.channel(db, cid, names.get(cid, ""), "guild", gid, guild_name)
            known.update(missing)
            for row in rows:
                a, u = archive.save(db, row["channel_id"], row, "bot")
                added += a
                updated += u
            db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?,?,?)", (gid, newest, before, pending))
    return added, updated, False
