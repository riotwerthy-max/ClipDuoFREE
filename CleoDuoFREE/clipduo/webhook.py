"""Public Render entry point. Only authenticated Telegram updates reach the bot."""

import asyncio
import hashlib
import hmac
import os
from collections import deque
from urllib.parse import urlsplit

from aiohttp import web


def make_secret(token):
    return hmac.new(token.encode(), b"clipduo-telegram-webhook-v1", hashlib.sha256).hexdigest()


def make_app(bot, queues, schedule=None):
    secret = make_secret(bot.cfg.token)
    seen = deque(maxlen=4096)
    app = web.Application(client_max_size=1024 * 1024)

    async def health(request):
        return web.json_response({"ok": True})

    async def receive(request):
        supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(supplied.encode(), secret.encode()):
            raise web.HTTPForbidden()
        try:
            update = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest() from None
        if not isinstance(update, dict) or type(update.get("update_id")) is not int:
            raise web.HTTPBadRequest()
        key = update["update_id"]
        if key in seen:
            return web.Response(text="ok")
        msg = update.get("message", {})
        if (
            "pre_checkout_query" in update
            or "successful_payment" in msg
            or "refunded_payment" in msg
        ):
            # Successful payments reach durable storage before a 2xx response.
            await bot.handle(update)
        else:
            uid = (update.get("callback_query") or msg).get("from", {}).get("id", 0)
            q = queues[uid % len(queues)]
            if q.full():
                raise web.HTTPServiceUnavailable()
            q.put_nowait(update)
        seen.append(key)
        return web.Response(text="ok")

    async def scheduled(request):
        token = os.getenv("SCHEDULE_SECRET", "")
        if (
            not schedule
            or len(token) < 24
            or not hmac.compare_digest(
                request.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
            )
        ):
            raise web.HTTPForbidden()
        schedule.set()
        return web.Response(text="scheduled")

    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    app.router.add_post("/telegram", receive)
    app.router.add_post("/schedule", scheduled)
    return app


async def serve(bot, queues, schedule):
    base = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if not base:
        from .runtime import polling

        return await polling(bot, queues)
    parsed = urlsplit(base)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise SystemExit("Некорректный RENDER_EXTERNAL_URL.")
    url = base + "/telegram"
    info = await bot.tg.call("getWebhookInfo")
    if info.get("url") and info["url"] != url:
        raise SystemExit(
            "У бота другой вебхук. Создайте отдельного бота или отключите старую интеграцию."
        )
    runner = web.AppRunner(make_app(bot, queues, schedule), access_log=None)
    await runner.setup()
    try:
        await bot.tg.call(
            "setWebhook",
            url=url,
            secret_token=make_secret(bot.cfg.token),
            max_connections=4,
            allowed_updates=["message", "callback_query", "pre_checkout_query"],
        )
        await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "10000"))).start()
        print("Webhook OK · /health")
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
