import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from clipduo.config import Notice
from clipduo.db import DB
from clipduo.webhook import make_app, make_secret


class FreeRender(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = SimpleNamespace(cfg=SimpleNamespace(token="test"), handle=AsyncMock())
        self.queue = asyncio.Queue(1)
        self.trigger = asyncio.Event()
        self.client = TestClient(TestServer(make_app(self.bot, [self.queue], self.trigger)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.headers = {"X-Telegram-Bot-Api-Secret-Token": make_secret("test")}

    async def test_health(self):
        self.assertEqual(await (await self.client.get("/health")).json(), {"ok": True})
        self.assertEqual((await self.client.get("/")).status, 200)

    async def test_auth_and_retry(self):
        update = {"update_id": 25, "message": {"from": {"id": 42}, "text": "/start"}}
        self.assertEqual((await self.client.post("/telegram", json=update)).status, 403)
        self.assertTrue(self.queue.empty())
        for _ in range(2):
            self.assertEqual(
                (await self.client.post("/telegram", json=update, headers=self.headers)).status, 200
            )
        self.assertEqual(self.queue.qsize(), 1)
        self.assertEqual(self.queue.get_nowait(), update)

    async def test_payment_direct(self):
        update = {"update_id": 26, "message": {"successful_payment": {"currency": "XTR"}}}
        self.assertEqual(
            (await self.client.post("/telegram", json=update, headers=self.headers)).status, 200
        )
        self.bot.handle.assert_awaited_once_with(update)
        self.assertTrue(self.queue.empty())

    async def test_schedule(self):
        with patch.dict(os.environ, {"SCHEDULE_SECRET": "x" * 32}):
            self.assertEqual((await self.client.post("/schedule")).status, 403)
            self.assertFalse(self.trigger.is_set())
            headers = {"Authorization": "Bearer " + "x" * 32}
            self.assertEqual((await self.client.post("/schedule", headers=headers)).status, 200)
            self.assertTrue(self.trigger.is_set())

    def test_ephemeral(self):
        db = DB(":memory:", temporary=True)
        self.addCleanup(db.c.close)
        for key in ("posts", "sales"):
            self.assertEqual(db.n(key), 0)
            with self.assertRaises(Notice):
                db.set(key, 1)
