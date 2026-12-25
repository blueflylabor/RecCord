"""A synthetic, temporary library used only on explicit preview requests."""
from datetime import datetime, timedelta, timezone

from . import archive

CHANNELS = [
    ("灵感收集", "guild", "独立创作社"),
    ("Mori", "dm", ""),
    ("周末散步小组", "group", ""),
    ("开发日志", "guild", "小工具工坊"),
    ("读书笔记", "guild", "独立创作社"),
]
MESSAGES = [
    (0, 0, "突然想到，写作时最难找回的，往往是几个月前在聊天框里随手记下的那两句话。", True),
    (1, 0, "周六去河边拍照吧，想试试在日落前的半小时拍一组逆光。", False),
    (3, 1, "今天把搜索框的快捷键加上了。按 ⌘ K 可以从任何地方开始搜索，Esc 清空关键词。", False),
    (2, 1, "上次的路线我整理好了，这一段经过旧书店，走到码头大概四十分钟。", True),
    (4, 2, "读书笔记 · 关于注意力\n\n今天试着只摘录能让我联想到自己经历的段落，留下来的内容反而更容易记住。", False),
    (0, 3, "想给这次的摄影小册取名《沿岸》。按光线从清晨到夜晚排序，留一页空白给下一次散步。", False),
    (1, 4, "照片挑好了，最喜欢桥下倒影那一张。", False),
    (3, 7, "备忘：打包之前记得在断网状态下跑一遍导入、备份和恢复。", True),
    (4, 8, "给自己留个问题：如果只能把这一章讲成一个故事，我会从哪里开始？", False),
    (0, 10, "每周五翻一次灵感收集，把还能打动自己的想法写进周末的计划。", False),
]


def populate(db):
    for i, (name, kind, guild) in enumerate(CHANNELS):
        archive.channel(db, str(i + 1), name, kind, str(10 + i) if guild else "", guild)
    for i, (ch, days, body, star) in enumerate(MESSAGES):
        stamp = datetime.now(timezone.utc) - timedelta(days=days, minutes=i * 37)
        files = {3: ["https://example.invalid/route.pdf"], 6: ["https://example.invalid/river.jpg"]}
        mid = str(1000 + i)
        archive.save(db, str(ch + 1), dict(id=mid, timestamp=stamp.isoformat(),
                     content=body, attachments=files.get(i, [])), "demo")
        if star:
            db.execute("UPDATE messages SET starred=1 WHERE id=?", (mid,))
