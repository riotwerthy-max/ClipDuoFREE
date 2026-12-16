"""Generate fragmented MP4, expose only HTTP ranges, run real FFmpeg, inspect pixels and PCM."""

import array
import asyncio
import json
import math
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, web

from clipduo import media, source
from clipduo.bot import Bot
from clipduo.config import Config, Notice
from clipduo.db import DB
from clipduo.runtime import process
from clipduo.telegram import Telegram


def ff(*opts):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, opts)])


def frame(path, t, w, h):
    data = ff("-ss", t, "-i", path, "-frames:v", 1, "-pix_fmt", "rgb24", "-f", "rawvideo", "-")
    assert len(data) == w * h * 3

    def rgb(x, y):
        i = (y * w + x) * 3
        return tuple(data[i : i + 3])

    return rgb


def level(path, t):
    pcm = array.array("h")
    pcm.frombytes(
        ff(
            "-ss",
            t,
            "-i",
            path,
            "-map",
            "0:a",
            "-t",
            "0.35",
            "-ac",
            1,
            "-ar",
            8000,
            "-f",
            "s16le",
            "-",
        )
    )
    return math.sqrt(sum(x * x for x in pcm) / len(pcm))


class RenderTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.tmp.name)
        p = cls.folder
        flags = "+empty_moov+global_sidx+default_base_moof"
        ff(
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=400x224:r=30:duration=78",
            "-g",
            90,
            "-threads",
            2,
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-movflags",
            flags + "+frag_keyframe",
            p / "v.mp4",
        )
        ff(
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=78:sample_rate=48000",
            "-c:a",
            "aac",
            "-frag_duration",
            3000000,
            "-movflags",
            flags,
            p / "a.mp4",
        )
        ff(
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=360x200:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:duration=2",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            p / "loop.mp4",
        )
        ff(
            "-f",
            "lavfi",
            "-i",
            "color=red:s=700x270,drawbox=x=0:y=0:w=iw:h=ih:c=yellow:t=18",
            "-frames:v",
            1,
            p / "still.png",
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 15
        self.ranges = []
        self.received = []
        self.site = web.Application(client_max_size=50_000_000)
        self.site.router.add_get("/track/{name}", self.track)
        self.site.router.add_get("/whole", self.whole)
        self.site.router.add_get("/files/{name}", self.asset)
        self.site.router.add_post("/bot/{method}", self.api)
        self.runner = web.AppRunner(self.site)
        await self.runner.setup()
        host = web.TCPSite(self.runner, "127.0.0.1", 0)
        await host.start()
        self.base = "http://127.0.0.1:" + str(self.runner.addresses[0][1])
        self.client = ClientSession()
        self.p = self.folder
        self.formats = ([dict(url=self.base + "/track/v")], [dict(url=self.base + "/track/a")])

    async def asyncTearDown(self):
        await self.client.close()
        await self.runner.cleanup()

    async def whole(self, req):
        return web.Response(body=b"refuse this stream")

    async def track(self, req):
        name = req.match_info["name"]
        p = self.p / (name + ".mp4")
        a, b = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", req.headers["Range"]).groups())
        self.ranges.append((name, a, b))
        with p.open("rb") as f:
            f.seek(a)
            return web.Response(
                status=206,
                body=f.read(b - a + 1),
                headers={"Content-Range": f"bytes {a}-{b}/{p.stat().st_size}"},
            )

    async def asset(self, req):
        return web.FileResponse(self.p / req.match_info["name"])

    async def api(self, req):
        method = req.match_info["method"]
        result = True
        if method == "sendMediaGroup":
            data = await req.post()
            items = json.loads(data["media"])
            for i, item in enumerate(items):
                target = self.p / f"result{i}.mp4"
                target.write_bytes(data[item["media"].split("//")[-1]].file.read())
                self.received.append(target)
        elif method == "getChatMember":
            result = {"status": "member"}
        elif method == "getFile":
            result = {"file_path": (await req.json())["file_id"]}
        return web.json_response({"ok": True, "result": result})

    async def test_range_refusal(self):
        with self.assertRaises(Notice):
            await source.read_range(self.client, {"url": self.base + "/whole"}, 0, 3)

    async def test_free_and_pro(self):
        with patch.object(source, "formats", return_value=self.formats):
            tracks, starts, length, _ = await source.parts_for(
                self.client, {"duration": 78}, 9, self.p
            )
        for ad in (False, True):
            path = self.p / ("pro.mp4" if ad else "free.mp4")
            await media.render(
                tracks[0], length, path, self.p / "still.png" if ad else None, width=360
            )
            self.assertAlmostEqual(
                float((await media.probe(path))["format"]["duration"]), 12 if ad else 9, delta=0.1
            )
            self.assertGreater(level(path, 2), 500)
            if ad:
                self.assertLess(level(path, 5), 2)
                self.assertGreater(level(path, 8), 500)
                # Compare the first second after the advert with the corresponding Free frame.
                ref = frame(self.p / "free.mp4", 5.5, 360, 640)
                after = frame(path, 8.5, 360, 640)
                diff = [
                    abs(x - y)
                    for j in range(225, 410, 7)
                    for i in range(5, 355, 7)
                    for x, y in zip(ref(i, j), after(i, j), strict=True)
                ]
                self.assertLess(sum(diff) / len(diff), 7)

    async def test_end_to_end_max(self):
        db = DB(":memory:")
        self.addCleanup(db.c.close)
        cfg = Config(
            "fake", 1, "@clips", "https://t.me/clips", "@support", self.p, ZoneInfo("Europe/Moscow")
        )
        tg = Telegram(cfg.token, self.client)
        tg.api = self.base + "/bot/"
        tg.files = self.base + "/files/"
        bot = Bot(cfg, db, tg, self.client)
        db.register(8)
        db.gift(8, "max", 1)
        db.set("clip", 9)
        db.set("stickers", 0)
        db.change(8, banner="still.png", loop="loop.mp4")
        db.reserve(8, bot.day(), "aqz-KE-bpKQ", 12345)
        with (
            patch.object(source, "metadata", return_value={"duration": 78}),
            patch.object(source, "formats", return_value=self.formats),
        ):
            await process(bot, db.claim())
        self.assertEqual(len(self.received), 2)
        self.assertEqual(db.stats(bot.day())["clips"], 2)
        for name in ("v", "a"):
            n = sum(b - a + 1 for k, a, b in self.ranges if k == name)
            self.assertLess(n, (self.p / (name + ".mp4")).stat().st_size * 0.55)
        self.assertNotEqual(self.received[0].read_bytes(), self.received[1].read_bytes())
        for path in self.received:
            self.assertGreater(level(path, 2), 500)
            self.assertLess(level(path, 5.2), 2)
            self.assertGreater(level(path, 9), 500)
            before = frame(path, 2, 432, 768)
            during = frame(path, 6, 432, 768)
            after = frame(path, 9, 432, 768)
            for view in (before, after):
                self.assertGreater(view(180, 570)[2], 230)
                self.assertLess(view(180, 570)[0], 20)
                self.assertNotEqual(view(180, 156), view(180, 570))
            self.assertGreater(during(216, 384)[0], 230)
            self.assertLess(during(216, 384)[1], 20)
            # Yellow outline intact on all four sides, black outside the fitted banner.
            for x, y in [(5, 384), (426, 384), (216, 305), (216, 462)]:
                self.assertGreater(during(x, y)[1], 200)
            for y in (120, 570):
                self.assertLess(max(during(216, y)), 12)
