import time
import unittest
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from clipduo import source
from clipduo.bot import Bot
from clipduo.config import Config, Notice
from clipduo.db import DAY, DB
from clipduo.posts import tick
from clipduo.runtime import process


class FakeTelegram:
    def __init__(self):
        self.events = []
        self.member = True

    async def say(self, uid, text, markup=None, edit=None, silent=False):
        self.events.append(("message", uid, text, markup))
        return {"message_id": len(self.events)}

    async def call(self, method, **kw):
        self.events.append((method, kw))
        if method == "getChatMember":
            uid = kw["user_id"]
            if uid == 777:
                return dict(status="administrator", can_post_messages=True)
            return dict(status="creator" if uid == 1 else "member" if self.member else "left")
        if method == "getChat":
            return {"type": "channel"}
        if method == "getStickerSet":
            return {"stickers": [{"file_id": "STICKER", "emoji": "👋"}]}
        return True

    def messages(self, uid):
        return [e[2] for e in self.events if e[0] == "message" and e[1] == uid]


class Cases(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.addCleanup(self.db.c.close)
        self.tg = FakeTelegram()
        self.cfg = Config(
            "dummy",
            1,
            "@cliptest",
            "https://t.me/cliptest",
            "@support",
            Path("."),
            ZoneInfo("Europe/Moscow"),
        )
        self.bot = Bot(self.cfg, self.db, self.tg, None)
        self.bot.me = 777
        self.bot.name = "duo_bot"
        self.i = 0

    async def event(self, uid, text=None, action=None, **extra):
        self.i += 1
        msg = {
            "chat": {"type": "private", "id": uid},
            "from": {"id": uid},
            "text": text or "",
            "message_id": self.i,
            **extra,
        }
        up = (
            {"message": msg}
            if not action
            else {
                "callback_query": {"id": "x", "from": {"id": uid}, "data": action, "message": msg}
            }
        )
        await self.bot.handle({"update_id": self.i, **up})

    def test_links(self):
        v = "aqz-KE-bpKQ"
        for link in (
            "https://youtu.be/" + v + "?si=2",
            "https://youtube.com/watch?v=" + v + "&t=3",
            "m.youtube.com/shorts/" + v,
            "https://youtube.com/live/" + v,
        ):
            self.assertEqual(source.video_id(link), v)
        for link in (
            "https://youtube.com.example.org/watch?v=" + v,
            "http://127.0.0.1",
            "https://evil@youtu.be/" + v,
            "file:///dev/null",
            "https://youtube.com/playlist?list=42",
            "https://youtu.be/" + v + "?x=3 --no",
        ):
            self.assertIsNone(source.video_id(link))

    def test_moments(self):
        m = [
            {"start_time": 10 * i, "end_time": 10 * i + 10, "value": 1 if i in (4, 15) else 0.01}
            for i in range(20)
        ]
        t, l, how = source.moments(dict(duration=200, heatmap=m), 25)
        self.assertEqual((t, l), ([35, 145], 25))
        for n in range(24, 240):
            t, l, _ = source.moments(dict(duration=n), 25)
            self.assertGreaterEqual(t[1] - t[0], l)
            self.assertLessEqual(t[1] + l, n)
        t, l, how = source.moments(dict(duration=500), 25, [(60, "секрет!"), (320, "unexpected!")])
        self.assertEqual(how, "субтитры")
        self.assertTrue(t[0] <= 60 <= t[0] + l)

    async def test_subscription_then_queue(self):
        self.tg.member = False
        await self.event(2, "https://youtu.be/aqz-KE-bpKQ")
        self.assertEqual(self.db.user(2)["pending"], "aqz-KE-bpKQ")
        self.assertIsNone(self.db.claim())
        self.tg.member = True
        await self.event(2, action="check")
        j = self.db.claim()
        self.assertEqual(j["video"], "aqz-KE-bpKQ")
        self.tg.member = False
        await process(self.bot, j)
        self.assertEqual(self.db.used(2, self.bot.day()), 0)
        self.assertIn("не списан", self.tg.messages(2)[-1])

    async def test_limits_restart(self):
        db = self.db
        db.register(2)
        first = db.reserve(2, "day", "video", 1)
        self.assertIsNone(db.reserve(2, "day", "video", 1))
        with self.assertRaises(Notice):
            db.reserve(2, "day", "video", 2)
        db.claim()
        db.recover()
        self.assertEqual(db.claim()["id"], first)
        db.finish(first, True)
        db.finish(db.reserve(2, "day", "video", 3), True)
        with self.assertRaises(Notice):
            db.reserve(2, "day", "video", 4)
        db.reserve(2, "tomorrow", "video", 5)
        db.run("UPDATE jobs SET status='sending' WHERE day='tomorrow'")
        self.assertEqual(len(db.recover()), 1)
        self.assertEqual(db.used(2, "tomorrow"), 0)

    async def test_plans(self):
        for uid, plan, limit in ((3, "pro", 10), (4, "max", 30)):
            self.db.register(uid)
            self.db.gift(uid, plan, 30)
            self.db.set("banner", "common")
            if plan == "max":
                with self.assertRaises(Notice):
                    self.db.reserve(uid, "day", "url", 0)
                self.db.change(uid, loop="user-loop", banner="personal")
            for n in range(limit):
                jid = self.db.reserve(uid, "day", "url", uid * 100 + n)
                job = self.db.claim()
                self.assertEqual(job["banner"], "personal" if plan == "max" else "common")
                self.assertEqual(job["loop"], "user-loop" if plan == "max" else "")
                self.db.finish(jid, True)
            with self.assertRaises(Notice):
                self.db.reserve(uid, "day", "url", uid * 100 + 80)

    async def test_payment(self):
        await self.event(2, "/start")
        self.db.set("sales", 1)
        await self.event(2, action="pay.pro.149")
        inv = next(e[1] for e in self.tg.events if e[0] == "sendInvoice")
        self.assertEqual(inv["currency"], "XTR")
        data = dict(currency="XTR", total_amount=149, invoice_payload=inv["payload"])
        q = {**data, "id": "check1", "from": {"id": 2}}
        self.assertFalse(self.db.approve({**q, "total_amount": 1}))
        self.assertFalse(self.db.approve({**q, "from": {"id": 3}}))
        await self.bot.handle(dict(pre_checkout_query=q))
        self.assertTrue(self.tg.events[-1][1]["ok"])
        self.assertFalse(self.db.approve({**q, "id": "check2"}))
        self.assertEqual(self.db.plan(2)[0], "free")
        paid = dict(**data, telegram_payment_charge_id="charge")
        await self.event(2, successful_payment=paid)
        await self.event(2, successful_payment=paid)
        self.assertEqual(self.db.plan(2)[0], "pro")
        self.assertAlmostEqual(self.db.plan(2)[1] - time.time(), 30 * DAY, delta=2)
        self.db.gift(2, "pro", 7)
        self.assertAlmostEqual(self.db.plan(2)[1] - time.time(), 37 * DAY, delta=2)
        self.db.revoke_gifts(2)
        self.assertEqual(self.db.plan(2)[0], "pro")
        self.assertEqual(self.db.stats("day")["buyers"], 1)
        await self.event(1, action="a.refund." + inv["payload"])
        await self.event(1, action=self.db.get("confirm").split("|")[0])
        self.assertEqual(self.db.plan(2)[0], "free")
        self.assertEqual(self.db.stats("day")["buyers"], 0)

    async def test_admin(self):
        await self.event(2, "/admin")
        await self.event(2, action="a.edit.sales")
        self.assertFalse(self.db.n("sales"))
        await self.event(1, action="a.gift")
        await self.event(1, "2 max 7")
        cb = self.db.get("confirm").split("|")[0]
        await self.event(2, action=cb)
        self.assertEqual(self.db.plan(2)[0], "free")
        await self.event(1, action=cb)
        self.assertEqual(self.db.plan(2)[0], "max")
        self.assertEqual(self.db.stats("today")["buyers"], 0)
        await self.event(1, action="a.edit.price_max")
        await self.event(1, "500")
        self.assertEqual(self.db.n("price_max"), 500)
        await self.event(1, action="a.open")
        self.assertTrue(self.db.n("sales"))
        await self.event(1, action="a.edit.sales")
        self.assertFalse(self.db.n("sales"))

    async def test_daily_reminders(self):
        await self.event(2, "/start")
        self.assertTrue(any(x[0] == "sendSticker" for x in self.tg.events))
        now = self.cfg.now().replace(hour=12)
        await tick(self.bot, now)
        await tick(self.bot, now)
        self.assertEqual(len(self.tg.messages(self.cfg.channel)), 1)
        await tick(self.bot, now + timedelta(days=1))
        self.assertIn("Купили тариф — 0", self.tg.messages(self.cfg.channel)[-1])
        self.assertEqual(len(self.tg.messages(2)), 1)
        await self.event(2, action="on")
        await tick(self.bot, self.cfg.now() + timedelta(seconds=3601))
        self.assertEqual(len(self.tg.messages(2)), 3)
        await self.event(2, "/stop")
        self.assertEqual(self.db.user(2)["reminder"], 0)

    async def test_channel_setup(self):
        self.cfg.admin = 0
        self.cfg.channel = ""
        self.bot.channel_env = False
        await self.event(2, "/admin")
        self.assertIn("ID", self.tg.messages(2)[-1])
        self.cfg.admin = 1
        await self.event(2, "https://youtu.be/aqz-KE-bpKQ")
        self.assertIsNone(self.db.claim())
        await self.event(1, action="a.channel")
        await self.event(1, "@clipduo_test")
        await self.event(1, action=self.db.get("confirm").split("|")[0])
        self.assertEqual(self.cfg.invite, "https://t.me/clipduo_test")
