import asyncio
import logging
import os
import signal
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import aiohttp

from . import media, posts, source
from .bot import Bot
from .config import Config, Notice
from .db import DB
from .telegram import Telegram, TelegramError, button, keys
from .webhook import serve

LOG = logging.getLogger("clipduo")


async def process(bot, job):
    db, tg, uid, jid = bot.db, bot.tg, job["uid"], job["id"]
    started = time.monotonic()
    stage = "подписка"

    async def status(text):
        if job["msg"]:
            await bot.soft(uid, f"🎬 <b>Пара №{jid}</b>\n{text}", edit=job["msg"])

    async def asset(kind, folder):
        if not job[kind]:
            return None
        path = folder / ("lower.mp4" if kind == "loop" else "image")
        await tg.download(job[kind], path)
        await media.validate(path, kind)
        return path

    try:
        with TemporaryDirectory(prefix="clipduo-") as tmp:
            folder = Path(tmp)
            async with asyncio.timeout(420):
                if not await bot.member(uid):
                    raise Notice("Подпишитесь на канал и отправьте ссылку снова.")
                stage = "метаданные"
                await status("🔎 Ищу два разных момента…")
                info, banner, loop = await source.parallel(
                    source.metadata(job["video"]), asset("banner", folder), asset("loop", folder)
                )
                stage = "отрезки"
                tracks, starts, length, method = await source.parts_for(
                    bot.session, info, job["duration"], folder
                )
                stage = "монтаж"
                await status(f"✂️ Монтирую два клипа по {length} сек.\nВыбор — {method}.")
                paths = []
                for i, pair in enumerate(tracks):
                    paths.append(
                        await media.render(
                            pair, length, folder / f"clip{i + 1}.mp4", banner, loop, job["ad"]
                        )
                    )
            stage = "отправка"
            await status("📤 Загружаю оба клипа…")
            db.run("UPDATE jobs SET status='sending' WHERE id=?", jid)
            await tg.album(uid, paths, starts, length, method)
            db.finish(jid, True)
    except Exception as e:
        LOG.warning("Задача %s, этап %s, ошибка %s", jid, stage, type(e).__name__)
        db.finish(jid, False)
        text = (
            str(e)
            if isinstance(e, Notice)
            else (
                "Не удалось подтвердить отправку. Проверьте чат."
                if stage == "отправка"
                else f"Не удалось закончить этап «{stage}». Попробуйте позже или выберите другое видео."
            )
        )
        if stage == "отрезки":
            await bot.warn(
                "Не удалось получить отрезки с YouTube. Если ошибка повторяется, "
                "проверьте доступность видео с сервера.",
                "segments",
            )
        await bot.soft(
            uid, f"⚠️ {text}\nЗапрос не списан.", keys([button("🏠 В меню", "home")]), job["msg"]
        )
        return
    elapsed = round(time.monotonic() - started)
    LOG.info("Задача %s завершена за %s сек.", jid, elapsed)
    await bot.soft(
        uid,
        f"✅ <b>Оба клипа готовы!</b>   ·   {elapsed} сек. в работе",
        keys([button("✂️ Ещё два", "cut", "success"), button("👤 Профиль", "profile")]),
        job["msg"],
    )
    await bot.sticker(uid)


async def worker(bot):
    while True:
        job = bot.db.claim()
        if job:
            await process(bot, job)
        else:
            await asyncio.sleep(2)


async def planner(bot, schedule):
    while True:
        try:
            if bot.cfg.admin:
                await posts.tick(bot, bot.cfg.now())
        except Exception as e:
            LOG.error("Планировщик — %s", type(e).__name__)
        try:
            await asyncio.wait_for(schedule.wait(), timeout=30)
        except TimeoutError:
            pass
        schedule.clear()


async def consumer(bot, inbox):
    while True:
        update = await inbox.get()
        try:
            await bot.handle(update)
        except Exception as e:
            LOG.error("Сообщение %s — %s", update["update_id"], type(e).__name__)
            msg = update.get("message") or update.get("callback_query", {}).get("message", {})
            if msg.get("chat", {}).get("type") == "private":
                await bot.soft(
                    msg["chat"]["id"], "Не удалось выполнить действие. Повторите его через /start."
                )
        finally:
            inbox.task_done()


async def polling(bot, queues):
    offset = int(bot.db.get("offset", "0"))
    while True:
        try:
            updates = await bot.tg.call(
                "getUpdates",
                offset=offset,
                timeout=25,
                allowed_updates=["message", "callback_query", "pre_checkout_query"],
            )
            for update in updates:
                msg = update.get("message", {})
                # Persist payments before acknowledging their update to Telegram.
                if "successful_payment" in msg or "refunded_payment" in msg:
                    await bot.handle(update)
                elif "pre_checkout_query" in update:
                    try:
                        await bot.handle(update)
                    except TelegramError:
                        LOG.warning("Не удалось подтвердить предварительную проверку счёта")
                else:
                    uid = (update.get("callback_query") or msg).get("from", {}).get("id", 0)
                    await queues[uid % len(queues)].put(update)
                offset = update["update_id"] + 1
                bot.db.set("offset", offset)
        except TelegramError as e:
            if e.code in (401, 409):
                raise SystemExit(
                    "Проверьте BOT_TOKEN, webhook и что запущен один экземпляр."
                ) from None
            LOG.warning("Telegram недоступен, повторяю подключение (код %s)", e.code)
            await asyncio.sleep(max(4, e.retry))


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.load()
    url = os.getenv("DATABASE_URL", "").strip()
    if url and not url.startswith(("postgresql://", "postgres://")):
        raise SystemExit("DATABASE_URL должна начинаться с postgresql://")
    try:
        db = DB(url or cfg.data / "clipduo.sqlite3", temporary=not url)
    except Exception as e:
        raise SystemExit(f"Проверьте DATABASE_URL и доступ к базе ({type(e).__name__}).") from None
    LOG.info("PostgreSQL OK" if url else "Демо без постоянной базы. Продажи и автопосты отключены.")
    schedule = asyncio.Event()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    async with aiohttp.ClientSession(trust_env=True) as session:
        tg = Telegram(cfg.token, session)
        bot = Bot(cfg, db, tg, session)
        try:
            identity = await tg.call("getMe")
            if not os.getenv("RENDER_EXTERNAL_URL") and (await tg.call("getWebhookInfo")).get(
                "url"
            ):
                raise SystemExit(
                    "Для этого бота активен webhook. Используйте отдельного бота для ClipDuo."
                )
        except TelegramError as e:
            raise SystemExit(
                f"Telegram недоступен. Код {e.code}. Проверьте токен и сеть."
            ) from None
        bot.name, bot.me = identity["username"], identity["id"]
        LOG.info(
            "Запущен @%s. Администратор %s. Канал %s.",
            bot.name,
            "задан" if cfg.admin else "не задан, отправьте /id",
            "задан" if cfg.channel else "не задан, откройте /admin",
        )
        commands = {
            "start": "Главное меню",
            "cut": "Сделать два клипа",
            "profile": "Мой профиль и ID",
            "plans": "Тарифы",
            "assets": "Баннер и нижний ролик",
            "stop": "Отключить напоминания",
            "support": "Помощь",
            "paysupport": "Помощь с оплатой",
            "terms": "Условия",
        }
        try:
            await tg.call(
                "setMyCommands",
                commands=[{"command": k, "description": v} for k, v in commands.items()],
            )
        except TelegramError:
            LOG.warning("Меню команд не обновилось")
        for j in db.recover():
            await bot.soft(
                j["uid"], "Бот перезапустился при отправке. Проверьте чат. Попытка возвращена."
            )
        queues = [asyncio.Queue(64) for _ in range(8)]
        tasks = [
            asyncio.create_task(fn)
            for fn in [
                serve(bot, queues, schedule),
                planner(bot, schedule),
                stop.wait(),
                *(consumer(bot, q) for q in queues),
                worker(bot),
            ]
        ]
        try:
            done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            db.c.close()


if __name__ == "__main__":
    asyncio.run(main())
