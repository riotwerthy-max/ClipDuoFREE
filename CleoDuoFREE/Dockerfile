# syntax=docker/dockerfile:1
# ClipDuo 2.3 Free - standalone Render build. Set credentials in Render Environment only.
FROM node:24-trixie-slim AS js
FROM python:3.12-slim-trixie
COPY --from=js /usr/local/bin/node /usr/local/bin/node
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/tmp/clipduo TZ=Europe/Moscow MALLOC_ARENA_MAX=2 HOME=/home/clip
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates tzdata libstdc++6 libatomic1 gosu \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 clip \
    && node --version && ffmpeg -version >/dev/null
WORKDIR /app
COPY <<'END_CLIPDUO' /app/requirements.txt
aiohttp==3.14.5
yt-dlp[default]==2026.12.14.235905.dev0
psycopg[binary]==3.3.10
END_CLIPDUO
RUN pip install --no-cache-dir -r requirements.txt && python -m yt_dlp --version
COPY <<'END_CLIPDUO' /app/clipduo/__init__.py
"""ClipDuo Telegram bot."""
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/admin.py
import re
import secrets
import time
from datetime import datetime

from .check import diagnose
from .config import PLANS, SETTINGS, Notice
from .posts import post
from .source import video_id
from .telegram import button as b
from .telegram import keys

BACK = [b("‹ Управление", "admin"), b("🏠 Меню", "home")]


class Admin:
    def guard(self, uid):
        if uid != self.cfg.admin:
            raise Notice("Этот раздел доступен владельцу бота.")

    async def admin_page(self, uid, action, send):
        self.guard(uid)
        db = self.db
        if action in ("a.pc", "a.pair", "a.stop"):
            from .link import panel

            return await panel(self, action, send, BACK)
        if action == "admin":
            s = db.stats(self.day())
            return await send(
                f"🛠 <b>ClipDuo 2.3  ·  Управление</b>\n\n"
                f"Пользователей — {s['users']}   ·   С клипами — {s['creators']}\n"
                f"Покупателей — {s['buyers']}   ·   Оплат — {s['stars']} ⭐\n"
                f"Клипов за сутки — {s['today']}   ·   Всего — {s['clips']}\n"
                f"В работе и очереди — {s['queue']}\n\n"
                f"Продажи {'открыты' if db.n('sales') else 'закрыты'}   ·   "
                f"Посты {'включены' if db.n('posts') else 'выключены'}",
                keys(
                    [b("🎁 Дать тариф", "a.gift", "success"), b("👤 Найти по ID", "a.lookup")],
                    [b("📢 Подключить канал", "a.channel"), b("🧪 Тест YouTube", "a.test")],
                    [b("💻 YouTube через ПК", "a.pc")],
                    [b("⚡ Проверка скорости", "ping"), b("👀 Реклама", "preview.common")],
                    [b("⚙️ Настроить бота", "a.config", "primary")],
                    [b("🎞 Общий баннер", "a.banner"), b("🎮 Нижнее видео", "a.loop")],
                    [b("🎉 Стикер", "a.sticker"), b("🗞 Пример поста", "a.preview")],
                    [b("⭐ Платежи и возврат", "a.orders")],
                    [b("🏠 В меню", "home")],
                ),
            )
        if action == "a.test":
            if not await self.member(uid):
                raise Notice("Сначала подпишитесь на канал.")
            db.change(uid, state="a.test")
            return await send(
                "Пришлите ссылку на открытое видео, которое разрешено использовать. "
                "Проверю доступ с хостинга и монтаж двух коротких фрагментов без списания лимита.",
                keys(BACK),
            )
        if action == "a.channel":
            if self.channel_env:
                raise Notice("Канал задан в переменной CHANNEL_ID на сервере. Измените её там.")
            db.change(uid, state="a.channel")
            return await send(
                "Добавьте меня в администраторы публичного канала с правом публикации. "
                "Пришлите его @username. Первый пост выйдет автоматически, если публикации включены. "
                "Канал будет обязательным для нарезки.",
                keys(BACK),
            )
        if action == "a.config":
            rows = []
            for key, (title, _, _low, high) in SETTINGS.items():
                value = db.n(key)
                current = ("🟢" if value else "⚪") if high == 1 else str(value)
                rows.append([b(f"{title}  ·  {current}", "a.edit." + key)])
            return await send(
                "⚙️ <b>Настройки</b>\nДля изменения нажмите на строку. "
                "Новые значения применяются сразу.",
                keys(*rows, BACK),
            )
        if action.startswith("a.edit."):
            key = action.split(".")[-1]
            if key not in SETTINGS:
                return
            title, _, lo, hi = SETTINGS[key]
            if db.temporary and key in ("posts", "sales"):
                raise Notice("Нужна постоянная база. Задайте DATABASE_URL в Render.")
            if hi == 1:
                if key == "sales" and not db.n(key):
                    return await send(
                        "⭐ <b>Открыть продажи за настоящие звёзды?</b>\n"
                        f"Pro — {db.n('price_pro')} ⭐, Max — {db.n('price_max')} ⭐ за 30 дней.\n"
                        f"Поддержка — {self.cfg.support}. Проверьте /terms и монтаж перед запуском.",
                        keys([b("Подтверждаю цены и условия", "a.open", "success")], BACK),
                    )
                db.set(key, 1 - db.n(key))
                return await self.admin_page(uid, "a.config", send)
            db.change(uid, state=action)
            return await send(
                f"{title} · сейчас {db.n(key)}.\nПришлите число от {lo} до {hi}.", keys(BACK)
            )
        if action == "a.open":
            db.set("sales", 1)
            return await self.admin_page(uid, "a.config", send)
        if action in ("a.banner", "a.loop", "a.sticker"):
            kind = action[2:]
            db.change(uid, state=action)
            note = {
                "banner": "видеобаннер MP4 или MOV до 10 секунд, до 20 МБ. В середине клипа он займёт весь экран без обрезки и звука",
                "loop": "видео MP4 до 20 МБ (1–300 секунд)",
                "sticker": "один стикер для приветствия и выдачи",
            }[kind]
            return await send(
                "Пришлите " + note + ".\nЭто общая настройка. Личные материалы "
                "пользователей имеют приоритет.",
                keys([b("Очистить", "a.clear." + kind)] if db.get(kind) else [], BACK),
            )
        if action.startswith("a.clear."):
            kind = action.split(".")[-1]
            if kind in ("banner", "loop", "sticker"):
                db.set(kind, "")
            return await send("Настройка очищена.", keys(BACK))
        if action == "a.preview":
            return await send(
                "<i>Предпросмотр следующей публикации</i>\n\n" + post(db, self.day()), keys(BACK)
            )
        if action in ("a.gift", "a.lookup"):
            db.change(uid, state=action)
            return await send(
                (
                    "🎁 Введите ID, тариф и число дней через пробел.\n"
                    "Например, <code>123456789 max 30</code> или <code>123456789 pro 7</code>."
                    if action == "a.gift"
                    else "Пришлите числовой ID из профиля пользователя."
                ),
                keys(BACK),
            )
        if action == "a.orders":
            entries = db.c.execute("""SELECT * FROM invoices WHERE charge IS NOT NULL AND refunded=0
                                    ORDER BY issued DESC LIMIT 10""")
            rows = [
                [b(f"{x['uid']} · {x['plan']} · {x['amount']} ⭐", "a.refund." + x["token"])]
                for x in entries
            ]
            return await send(
                "⭐ <b>Последние покупки</b>\nДля старых оплат используйте «Найти по ID».",
                keys(*rows, BACK),
            )
        if action.startswith("a.refund."):
            token = action.split(".")[-1]
            row = db.one(
                "SELECT * FROM invoices WHERE token=? AND charge IS NOT NULL AND refunded=0", token
            )
            if row:
                return await self.confirm(
                    send,
                    f"Вернуть {row['amount']} ⭐ пользователю {row['uid']} "
                    f"и отменить период {row['plan']}?",
                    "refund",
                    token,
                )
            raise Notice("Возврат уже учтён или платёж не найден.")
        if action.startswith("a.revoke."):
            target = int(action.split(".")[-1])
            return await self.confirm(
                send, f"Отозвать все подарки у {target}? Покупки сохранятся.", "revoke", str(target)
            )
        if action.startswith("a.confirm."):
            saved = db.get("confirm").split("|")
            if len(saved) != 4 or saved[0] != action or int(saved[1]) < time.time():
                raise Notice("Подтверждение устарело.")
            db.set("confirm", "")
            _, _, kind, payload = saved
            if kind == "channel":
                await self.check_channel(payload)
                db.set("channel", payload)
                self.cfg.channel = payload
                self.cfg.invite = "https://t.me/" + payload[1:]
                return await send(f"✅ Подключён {payload}.", keys(BACK))
            if kind == "gift":
                target, plan, days = payload.split()
                target = int(target)
                db.gift(target, plan, int(days))
                message = f"🎁 Вам подарили {PLANS[plan]} на {days} дн. Откройте /profile."
            elif kind == "revoke":
                target = int(payload)
                db.revoke_gifts(target)
                message = "Подарочный доступ завершён. Текущий тариф — /profile."
            else:
                x = db.one("SELECT * FROM invoices WHERE token=? AND refunded=0", payload)
                if not x:
                    raise Notice("Платёж уже возвращён.")
                target = x["uid"]
                await self.tg.call(
                    "refundStarPayment", user_id=target, telegram_payment_charge_id=x["charge"]
                )
                db.refund(x["charge"])
                message = f"Возврат {x['amount']} ⭐ оформлен. Тариф обновлён."
            await self.soft(target, message)
            return await send(f"✅ Готово. ID {target}.", keys(BACK))

    async def confirm(self, send, text, kind, value):
        action = "a.confirm." + secrets.token_hex(8)
        self.db.set("confirm", f"{action}|{int(time.time()) + 300}|{kind}|{value}")
        return await send(
            text, keys([b("Подтвердить", action, "success" if kind == "gift" else "danger")], BACK)
        )

    async def admin_input(self, uid, state, msg, send):
        self.guard(uid)
        text = msg.get("text", "").strip()
        db = self.db
        if state == "a.test":
            vid = video_id(text)
            if not vid:
                raise Notice("Нужна ссылка YouTube.")
            if not await self.member(uid):
                raise Notice("Сначала подпишитесь на канал.")
            db.change(uid, state="")
            await send("🧪 Проверяю доступ к фрагментам и монтаж…")

            async def test_video():
                async with self.encoding:
                    report, _ = await diagnose(self.session, vid, self)
                await send(report, keys(BACK))

            return self.background_media(uid, test_video)
        if state == "a.channel":
            if not re.fullmatch(r"@[a-zA-Z0-9_]{4,32}", text):
                raise Notice("Нужен @username публичного канала.")
            await self.check_channel(text)
            return await self.confirm(
                send, f"Подключить {text} для подписки и публикаций?", "channel", text
            )
        if state.startswith("a.edit."):
            key = state.split(".")[-1]
            if not text.isdecimal() or len(text) > 5:
                raise Notice("Пришлите целое число.")
            db.set(key, int(text))
        elif state in ("a.gift", "a.lookup"):
            words = text.lower().split()
            if (
                not words
                or not words[0].isdecimal()
                or len(words[0]) > 17
                or not db.user(int(words[0]))
            ):
                raise Notice(
                    "Пользователь не найден. Попросите его нажать /start и открыть /profile."
                )
            target = int(words[0])
            if state == "a.gift":
                if (
                    len(words) != 3
                    or words[1] not in ("pro", "max")
                    or not words[2].isdecimal()
                    or len(words[2]) > 4
                    or not 1 <= int(words[2]) <= 3650
                ):
                    raise Notice("Пример — 123456789 pro 7. Срок от 1 до 3650 дней.")
                db.change(uid, state="")
                return await self.confirm(
                    send,
                    f"Подарить {PLANS[words[1]]} на {words[2]} дн. "
                    f"пользователю {target}? Если тарифы совпадают, срок продлится.",
                    "gift",
                    " ".join(words),
                )
            db.change(uid, state="")
            orders = db.c.execute(
                """SELECT * FROM invoices WHERE uid=? AND charge IS NOT NULL
                                  AND refunded=0 ORDER BY issued DESC LIMIT 50""",
                (target,),
            )
            return await send(
                self.profile(target),
                keys(
                    [b("Отозвать подарки", f"a.revoke.{target}")],
                    *[
                        [
                            b(
                                f"Вернуть {r['amount']} ⭐ · {r['plan']} · "
                                + datetime.fromtimestamp(r["issued"], self.cfg.zone).strftime(
                                    "%d.%m.%y"
                                ),
                                "a.refund." + r["token"],
                            )
                        ]
                        for r in orders
                    ],
                    BACK,
                ),
            )
        elif state == "a.sticker":
            if "sticker" not in msg:
                raise Notice("Пришлите стикер из Telegram.")
            db.set("sticker", msg["sticker"]["file_id"])
        elif state in ("a.loop", "a.banner"):
            await self.upload(uid, state[2:], msg, common=True)
            db.change(uid, state="")
            return await self.saved(uid, send, state[2:], True)
        db.change(uid, state="")
        return await send("✅ Сохранено.", keys(BACK))
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/bot.py
import asyncio
import random
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from . import media
from .admin import Admin
from .config import PLANS, Notice
from .source import video_id
from .studio import Studio
from .telegram import LIMIT, TelegramError, keys
from .telegram import button as b

HOME = [b("🏠 Меню", "home")]
SUPPORT = (
    "По вопросам оплаты и возврата пишите {support}. Укажите свой ID, дату и сумму. "
    "Не отправляйте пароли или коды. Поддержка Telegram не обрабатывает покупки этого бота."
)


class Bot(Admin, Studio):
    def __init__(self, cfg, db, tg, session):
        self.cfg, self.db, self.tg, self.session = cfg, db, tg, session
        self.name, self.me = "", 0
        self.warn_after = {}
        self.stickers = []
        self.wake = asyncio.Event()
        self.encoding = asyncio.Lock()
        self.last_api_ms = 0
        self.background = set()
        self.in_progress = set()
        self.channel_env = bool(cfg.channel)
        if not cfg.channel and db.get("channel"):
            cfg.channel = db.get("channel")
            cfg.invite = "https://t.me/" + cfg.channel[1:]

    def background_media(self, uid, fn):
        if uid in self.in_progress:
            raise Notice("Уже готовлю предпросмотр или проверку. Меню доступно.")
        self.in_progress.add(uid)

        async def task_body():
            try:
                await fn()
            except Notice as error:
                await self.soft(uid, str(error), keys(HOME))
            except Exception:
                await self.soft(
                    uid, "Не удалось подготовить результат. Проверьте файл и повторите.", keys(HOME)
                )
            finally:
                self.in_progress.discard(uid)

        task = asyncio.create_task(task_body())
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    def day(self):
        return self.cfg.now().date().isoformat()

    async def soft(self, uid, text, markup=None, edit=None):
        try:
            return await self.tg.say(uid, text, markup, edit)
        except TelegramError:
            return None

    async def warn(self, text, key):
        if self.cfg.admin and self.warn_after.get(key, 0) <= time.monotonic():
            self.warn_after[key] = time.monotonic() + 1800
            await self.soft(self.cfg.admin, "⚠️ " + text)

    @staticmethod
    async def throttle():
        await asyncio.sleep(0.075)

    async def sticker(self, uid, welcome=False):
        if not self.db.n("stickers"):
            return
        try:
            fid = self.db.get("sticker")
            if not fid:
                if not self.stickers:
                    pack = await self.tg.call("getStickerSet", name="HotCherry")
                    self.stickers = [
                        x["file_id"]
                        for x in pack["stickers"]
                        if x.get("emoji") in ("👋", "👍", "🎉", "🔥", "❤️", "😍", "🤗", "😎")
                    ]
                    if not self.stickers:
                        self.stickers = [x["file_id"] for x in pack["stickers"][:3]]
                if not self.stickers:
                    return
                fid = self.stickers[0] if welcome else random.choice(self.stickers)
            await self.tg.call("sendSticker", chat_id=uid, sticker=fid, disable_notification=True)
        except TelegramError:
            pass

    async def check_channel(self, channel):
        try:
            info = await self.tg.call("getChat", chat_id=channel)
            role = await self.tg.call("getChatMember", chat_id=channel, user_id=self.me)
            owner = await self.tg.call("getChatMember", chat_id=channel, user_id=self.cfg.admin)
            if (
                info["type"] == "channel"
                and role.get("can_post_messages")
                and owner["status"] in ("administrator", "creator")
            ):
                return
        except TelegramError:
            pass
        raise Notice(
            "Проверьте канал. Вы и бот должны быть администраторами, боту нужно право публикации."
        )

    async def member(self, uid):
        if not self.cfg.channel:
            raise Notice("Канал ещё настраивается. Нарезка и оплата откроются после подключения.")
        try:
            role = await self.tg.call("getChatMember", chat_id=self.cfg.channel, user_id=uid)
        except TelegramError as e:
            await self.warn("Не удалось проверить подписку. Проверьте права бота.", "membership")
            raise Notice("Не могу проверить подписку. Попробуйте позже.") from e
        return role["status"] in ("administrator", "creator", "member") or (
            role["status"] == "restricted" and role.get("is_member")
        )

    def home(self, uid):
        plan = self.db.plan(uid)[0]
        limit = self.db.n(plan)
        left = max(0, limit - self.db.used(uid, self.day()))
        filled = round(8 * left / limit)
        text = (
            "🎬 <b>ClipDuo 2.3</b>     ✦     " + PLANS[plan] + "\n\n"
            "Кидайте ссылку YouTube или видео до 20 МБ — я соберу два вертикальных клипа. "
            "В студии можно выбрать длину и моменты.\n\n"
            f"{'🟩' * filled}{'⬜' * (8 - filled)}  <b>{left}/{limit}</b>\n"
            f"Сегодня можно получить ещё до {left * 2} клипов."
        )
        if not self.cfg.channel:
            text += (
                "\n\nСначала откройте «Управление» и подключите канал."
                if uid == self.cfg.admin
                else "\n\n⏳ Владелец заканчивает настройку."
            )
        return text, keys(
            [b("🔗 YouTube", "cut", "success"), b("📤 Из видео", "local", "primary")],
            [b("🎛 Студия", "studio", "primary"), b("🍿 Мои клипы", "history")],
            [b("🎞 Мои файлы", "assets", "primary"), b("💡 Идеи", "tips")],
            [b("⭐ Тарифы", "plans", "primary"), b("👤 Профиль", "profile")],
            [b("⚡ Отклик", "ping"), b("💬 Помощь", "help")],
            [b("📢 Канал", self.cfg.invite)] if self.cfg.channel else [],
            [b("🛠 Управление", "admin")] if uid == self.cfg.admin else [],
        )

    def profile(self, uid):
        plan, expiry = self.db.plan(uid)
        until = (
            datetime.fromtimestamp(expiry, self.cfg.zone).strftime("%d.%m.%Y %H:%M")
            if expiry
            else "бессрочно"
        )
        return (
            f"👤 <b>Профиль</b>   ·   ID <code>{uid}</code>\n\n"
            f"{PLANS[plan]}   ·   {until}\nЗапросов сегодня — {self.db.used(uid, self.day())}/{self.db.n(plan)}\n"
            f"Новый лимит в 00:00 ({self.cfg.zone}).\n\n"
            f"Напоминания каждый час — {'🔔 включены' if self.db.user(uid)['reminder'] else '🔕 выключены'}."
        )

    def terms(self):
        return (
            "📄 <b>Условия ClipDuo</b>\n\n"
            "Одна ссылка даёт два клипа. Подписка на канал бота обязательна. "
            "Используйте только ролики и материалы, на которые у вас есть права. "
            "Нужна публичная запись без ограничений и с доступными дорожками MP4, от 24 секунд до 12 часов. "
            "Нарезка автоматическая, точное время и выбор моментов не гарантируются. "
            "Ошибка обработки не расходует запрос.\n\n"
            "Оплата разовая на 30 дней без автопродления. Повторная покупка того же тарифа продлевает его. "
            "Другой тариф можно купить после истечения текущего. Для Pro нужен видеобаннер до 10 секунд, для Max ещё и нижний ролик. "
            "Если общих материалов нет, загрузите свои. "
            "При недоступности услуги обратитесь за возвратом к владельцу.\n\n"
            + SUPPORT.format(support=self.cfg.support)
        )

    async def upload(self, uid, kind, message, common=False):
        if common:
            self.guard(uid)
        else:
            self.asset_access(uid, kind)
        file = message.get("document") or message.get("video") or message.get("animation") or {}
        if kind == "banner" and not file:
            raise Notice(
                "Нужен видеобаннер MP4 или MOV до 10 секунд. Пришлите его как видео или файл."
            )
        if not file.get("file_id") or file.get("file_size", 0) > LIMIT:
            raise Notice("Пришлите файл размером до 20 МБ.")
        fid = file["file_id"]
        await self.soft(uid, "📥 Проверяю видео…")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / ("loop.mp4" if kind == "loop" else "advert.mp4")
            await self.tg.download(fid, path)
            await media.validate(path, kind)
        if common:
            self.db.set(kind, fid)
        else:
            self.db.change(uid, **{kind: fid})

    def asset_access(self, uid, kind):
        if kind not in ("banner", "loop"):
            raise Notice("Неизвестный материал.")
        plan = self.db.plan(uid)[0]
        if plan == "free" or (kind == "loop" and plan != "max"):
            raise Notice("Баннер доступен с Pro, нижнее видео — с Max.")

    async def request(self, uid, vid, update_id, send):
        if not await self.member(uid):
            if vid:
                self.db.change(uid, pending=vid)
            return await send(
                "📢 <b>Сначала подпишитесь на канал</b>\nЗатем нажмите «Проверить». "
                "Если вы уже прислали ссылку, я продолжу с ней.",
                keys(
                    [b("Подписаться", self.cfg.invite, "primary")],
                    [b("✅ Проверить", "check", "success")],
                    HOME,
                ),
            )
        if not vid:
            return await send(
                "🔗 Пришлите одним сообщением ссылку на доступное вам видео YouTube.\n"
                "Подойдут и ссылки youtu.be, и Shorts от 24 секунд.",
                keys([b("📤 Из видео", "local", "primary")], HOME),
            )
        try:
            jid = self.db.reserve(uid, self.day(), vid, update_id)
        except Notice as e:
            if "видеобаннер" not in str(e) and "нижнее видео" not in str(e):
                raise
            self.db.change(uid, pending=vid)
            kind = "banner" if "видеобаннер" in str(e) else "loop"
            return await send(
                str(e) + "\n\n🔖 Ссылку сохранил. После загрузки нажмите «Продолжить».",
                keys(
                    [
                        b(
                            "🎞 Загрузить рекламу" if kind == "banner" else "🎮 Загрузить залипалку",
                            "upload." + kind,
                            "success",
                        )
                    ],
                    [b("🛠 Загрузить для всех", "a." + kind)] if uid == self.cfg.admin else [],
                    HOME,
                ),
            )
        if jid:
            position = self.db.scalar(
                "SELECT count(*) FROM jobs WHERE id<? AND status IN ('queued','working','sending')",
                jid,
            )
            note = f"Впереди запросов — {position}." if position else "Начинаю подбор моментов."
            result = await self.soft(uid, f"🎬 <b>Пара №{jid}</b>\n{note}")
            if result:
                self.db.run("UPDATE jobs SET msg=? WHERE id=?", result["message_id"], jid)
            self.wake.set()

    async def page(self, uid, action, send, update_id):
        db = self.db
        db.change(uid, state="")
        if action in ("preview", "preview.common"):
            if action == "preview.common":
                self.guard(uid)
            return self.background_media(
                uid, lambda: self.preview(uid, action == "preview.common", send)
            )
        if action in (
            "studio",
            "reset",
            "history",
            "ping",
            "tips",
        ) or action.startswith(("duration.", "mode.", "tips.")):
            return await self.studio_page(uid, action, send)
        if action.startswith("a.") or action == "admin":
            return await self.admin_page(uid, action, send)
        if action in ("start", "home"):
            result = await send(*self.home(uid))
            if action == "start":
                task = asyncio.create_task(self.sticker(uid, True))
                self.background.add(task)
                task.add_done_callback(self.background.discard)
                await asyncio.sleep(0)
            return result
        if action in ("profile", "on", "off", "stop"):
            if action != "profile":
                db.change(uid, reminder=int(time.time()) + 3600 if action == "on" else 0)
            active = db.user(uid)["reminder"]
            return await send(
                self.profile(uid),
                keys(
                    [
                        b(
                            "🔕 Выключить напоминания" if active else "🔔 Напоминать каждый час",
                            "off" if active else "on",
                        )
                    ],
                    [b("⭐ Выбрать тариф", "plans", "primary"), b("🎞 Мои файлы", "assets")],
                    HOME,
                ),
            )
        if action == "local":
            return await send(
                "📤 <b>Пришлите исходник в этот чат</b>\n\nMP4 или MOV до 20 МБ, от 24 секунд до 30 минут. Можно отправить как видео или документ. Если файл большой, выберите нужный отрывок и уменьшите качество перед отправкой.\n\nРеклама и нижний ролик добавятся по вашему тарифу.",
                keys(HOME),
            )
        if action in ("cut", "check"):
            vid = db.user(uid)["pending"] if action == "check" else ""
            return await self.request(uid, vid, update_id, send)
        if action in ("help", "support", "paysupport"):
            return await send(
                "💬 <b>Как получить клипы</b>\n\n"
                "1. Подпишитесь на канал.\n2. Для платных режимов проверьте раздел «Мои файлы».\n"
                "3. Пришлите ссылку на YouTube или MP4 до 20 МБ. Я отправлю оба MP4 одним альбомом.\n\n"
                "Если YouTube не отдаёт запись, отправьте свой файл. "
                "Напоминания отключаются командой /stop.\n\n"
                + SUPPORT.format(support=self.cfg.support),
                keys(
                    [b("Написать в поддержку", "https://t.me/" + self.cfg.support[1:])],
                    [b("📄 Условия", "terms"), b("🔐 Данные", "privacy")],
                    HOME,
                ),
            )
        if action == "privacy":
            return await send(
                "🔐 В базе остаются Telegram ID, настройки, история запросов без ссылок "
                "после обработки, сведения об оплатах и идентификаторы загруженных материалов. "
                "Временные файлы удаляются после задачи. Личные материалы можно убрать в «Материалах». "
                "Для удаления других данных напишите " + self.cfg.support + ".",
                keys(HOME),
            )
        if action == "terms":
            return await send(self.terms(), keys([b("⭐ Тарифы", "plans")], HOME))
        if action == "plans":
            text = (
                f"⭐ <b>Тарифы на 30 дней</b>\nОдин запрос — два клипа.\n\n"
                f"🌱 <b>Free</b>   ·   {db.n('free')} в день\nБез оплаты и рекламы.\n\n"
                f"⚡ <b>Pro</b>   ·   {db.n('pro')} в день   ·   {db.n('price_pro')} ⭐\n"
                f"В центре каждого клипа — видеобаннер до 10 сек. без звука.\n\n"
                f"💎 <b>Max</b>   ·   {db.n('max')} в день   ·   {db.n('price_max')} ⭐\n"
                f"Тот же баннер. Сверху исходник целиком, снизу ваша зацикленная залипалка без звука.\n\n"
                "Свои материалы можно загрузить в меню. Лимит обновляется каждый день."
            )
            offers = [b("⚡ Pro", "buy.pro", "primary"), b("💎 Max", "buy.max", "success")]
            if not db.n("sales") or not self.cfg.channel:
                text += "\n\nПродажи пока закрыты."
                offers = []
            return await send(text, keys(offers, [b("📄 Условия", "terms")], HOME))
        if action.startswith(("buy.", "pay.")):
            parts = action.split(".")
            plan = parts[1]
            if plan not in ("pro", "max"):
                return
            if not await self.member(uid):
                return await send(
                    "Для покупки подпишитесь на канал и снова выберите тариф.",
                    keys([b("Подписаться", self.cfg.invite)], [b("⭐ Тарифы", "plans")]),
                )
            price = db.n("price_" + plan)
            if parts[0] == "buy":
                return await send(
                    self.terms() + f"\n\n{PLANS[plan]} · {db.n(plan)} в день · {price} ⭐",
                    keys(
                        [b("Принимаю условия · к оплате", f"pay.{plan}.{price}", "success")], HOME
                    ),
                )
            token = db.order(uid, plan, int(parts[2]))
            return await self.tg.call(
                "sendInvoice",
                chat_id=uid,
                title="ClipDuo " + plan.upper(),
                description=f"{db.n(plan)} запросов в сутки на 30 дней. Два клипа за запрос.",
                payload=token,
                provider_token="",
                currency="XTR",
                start_parameter="plans",
                prices=[{"label": plan.upper(), "amount": price}],
            )
        if action.startswith("upload."):
            kind = action.split(".")[-1]
            self.asset_access(uid, kind)
            db.change(uid, state=action)
            prompt = (
                "Пришлите ролик MP4 или MOV до 10 секунд как видео или файл. "
                "Его будет видно целиком. Во время рекламы весь звук выключен."
                if kind == "banner"
                else "Пришлите MP4 длительностью от 1 секунды до 5 минут. Видео зациклится без звука. "
                "Края могут подрезаться, чтобы заполнить нижнюю половину экрана."
            )
            return await send(prompt + "\nРазмер до 20 МБ.", keys([b("Отмена", "assets")]))
        if action.startswith("del."):
            kind = action.split(".")[-1]
            if kind in ("banner", "loop"):
                db.change(uid, **{kind: ""})
            action = "assets"
        if action == "assets":
            user = db.user(uid)

            def label(k):
                return "свой файл" if user[k] else "общий файл" if db.get(k) else "нет файла"

            return await send(
                f"🎞 <b>Мои файлы</b>\n\nБаннер — {label('banner')}\n"
                f"Нижнее видео — {label('loop')}\n\nЛичные файлы заменяют общие только для вас. "
                "Во время баннера оба видео на паузе.",
                keys(
                    [b("🎞 Видеобаннер · до 10 секунд", "upload.banner", "primary")],
                    [b("🎮 Загрузить залипалку · Max", "upload.loop")],
                    [b("👀 Предпросмотр рекламы", "preview", "success")]
                    if (user["banner"] or db.get("banner")) and db.plan(uid)[0] != "free"
                    else [],
                    self.resume(uid),
                    [b("Удалить мой баннер", "del.banner")] if user["banner"] else [],
                    [b("Удалить моё видео", "del.loop")] if user["loop"] else [],
                    HOME,
                ),
            )
        return await send(*self.home(uid))

    async def payment(self, msg):
        uid = msg["from"]["id"]
        db = self.db
        if "refunded_payment" in msg:
            db.refund(msg["refunded_payment"]["telegram_payment_charge_id"])
            return
        try:
            plan = db.paid(uid, msg["successful_payment"])
        except Notice:
            await self.warn(
                f"Нужно сверить платёж пользователя {uid} с историей Telegram Stars.", f"pay{uid}"
            )
            await self.soft(uid, "Платёж требует проверки. Свяжитесь с " + self.cfg.support)
            return
        if plan:
            await self.soft(
                uid,
                f"✅ Оплата прошла. {PLANS[plan]} активирован на 30 дней.\n\n" + self.profile(uid),
                keys([b("🎨 Мои материалы", "assets", "success")], HOME),
            )

    async def handle(self, update):
        if "pre_checkout_query" in update:
            q = update["pre_checkout_query"]
            ok = bool(self.cfg.channel and self.db.approve(q))
            reason = (
                {}
                if ok
                else {"error_message": "Счёт устарел или покупка уже идёт. Откройте /plans."}
            )
            return await self.tg.call(
                "answerPreCheckoutQuery", pre_checkout_query_id=q["id"], ok=ok, **reason
            )
        callback = update.get("callback_query", {})
        msg = callback.get("message") or update.get("message") or {}
        uid = (callback or msg).get("from", {}).get("id")
        if (
            msg.get("chat", {}).get("type") != "private"
            or uid != msg.get("chat", {}).get("id")
            or not uid
        ):
            return
        if "successful_payment" in msg or "refunded_payment" in msg:
            return await self.payment(msg)
        if callback and not update.get("_answered"):
            try:
                await self.tg.call("answerCallbackQuery", callback_query_id=callback["id"])
            except TelegramError:
                pass
        self.db.register(uid)
        text = msg.get("text", "").strip()
        if not self.cfg.admin or text == "/id":
            return await self.soft(
                uid,
                f"Ваш Telegram ID — <code>{uid}</code>."
                + ("\nБот ещё настраивается." if not self.cfg.admin else ""),
            )

        async def send(body, markup=None):
            t = time.monotonic()
            result = await self.tg.say(uid, body, markup, msg["message_id"] if callback else None)
            self.last_api_ms = round((time.monotonic() - t) * 1000)
            return result

        try:
            if callback or text.startswith("/"):
                action = (
                    callback.get("data") if callback else text.split()[0].split("@")[0][1:].lower()
                )
                # Administrative callback names are never accepted as typed commands.
                if not callback and action not in (
                    "start",
                    "profile",
                    "studio",
                    "history",
                    "ping",
                    "plans",
                    "admin",
                    "stop",
                    "help",
                    "support",
                    "paysupport",
                    "terms",
                    "privacy",
                    "cut",
                    "assets",
                ):
                    action = "home"
                return await self.page(uid, action or "home", send, update["update_id"])
            state = self.db.user(uid)["state"]
            if state.startswith("a."):
                return await self.admin_input(uid, state, msg, send)
            if state.startswith("upload."):
                await self.upload(uid, state.split(".")[-1], msg)
                self.db.change(uid, state="")
                return await self.saved(uid, send, state.split(".")[-1])
            file = msg.get("video") or msg.get("document")
            if file:
                if not file.get("file_id") or file.get("file_size", 0) > LIMIT:
                    raise Notice(
                        "Видео больше 20 МБ. Отправьте отрывок или уменьшите качество в Telegram."
                    )
                if "document" in msg and not (
                    file.get("mime_type", "").startswith("video/")
                    or file.get("file_name", "").lower().endswith((".mp4", ".mov"))
                ):
                    raise Notice("Пришлите исходное видео MP4 или MOV.")
                return await self.request(uid, "tg:" + file["file_id"], update["update_id"], send)
            vid = video_id(text)
            if not vid:
                raise Notice("Пришлите ссылку YouTube либо файл MP4 или MOV до 20 МБ.")
            await self.request(uid, vid, update["update_id"], send)
        except Notice as e:
            await self.soft(
                uid, str(e), keys([b("🎞 Мои файлы", "assets"), b("⭐ Тарифы", "plans")], HOME)
            )
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/check.py
"""Small in-host diagnostic. No Telegram token required."""

import asyncio
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import aiohttp

from . import media, source
from .config import Notice


async def diagnose(session, vid, bot=None):
    start = time.monotonic()
    stage = "метаданные YouTube"
    try:
        async with asyncio.timeout(240):
            from .link import active

            pc = active(bot)
            info = None if pc else await source.metadata(vid)
            stage = "выборочная загрузка"
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                if pc:
                    tracks, starts, length, method = await pc.fetch(vid, 8, folder, "auto")
                else:
                    tracks, starts, length, method = await source.parts_for(
                        session, info, 8, folder
                    )
                size = sum(f.stat().st_size for f in folder.iterdir())
                stage = "проверка монтажа FFmpeg"
                for i, pair in enumerate(tracks):
                    await media.render(pair, length, folder / f"demo{i}.mp4")
        return (
            f"✅ Тест прошёл за {round(time.monotonic() - start)} сек.\n"
            f"Источник — {'ПК' if pc else 'Render'}. Отрезки с {starts[0]} и {starts[1]} сек.\n"
            f"Выбор — {method}. Данные дорожек на диске — {size / 1e6:.1f} МБ.\n"
            f"Собрано два пробных клипа по {length} сек. Пробные файлы удалены."
        ), True
    except Notice as e:
        return f"⚠️ Этап «{stage}». {e}", False
    except (TimeoutError, RuntimeError, aiohttp.ClientError, OSError, ValueError):
        return f"⚠️ Не выполнен этап «{stage}». Проверьте сеть и версию yt-dlp.", False


async def main():
    vid = source.video_id(sys.argv[1]) if len(sys.argv) == 2 else None
    if not vid:
        raise SystemExit("Передайте одну ссылку на открытый ролик YouTube.")
    async with aiohttp.ClientSession(trust_env=True) as session:
        message, ok = await diagnose(session, vid)
        print(message)
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/config.py
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass
class Config:
    token: str
    admin: int
    channel: str
    invite: str
    support: str
    data: Path
    zone: ZoneInfo

    def now(self):
        return datetime.now(self.zone)

    @classmethod
    def load(cls):
        def var(key, default=""):
            return os.getenv(key, default).strip()

        token = var("BOT_TOKEN")
        admin = var("ADMIN_ID") or "0"
        channel = var("CHANNEL_ID")
        support = var("SUPPORT")
        if not re.fullmatch(r"[0-9]+:[\w-]{25,}", token):
            raise SystemExit("Задайте BOT_TOKEN из BotFather.")
        if not admin.isdecimal():
            raise SystemExit("Укажите числовой ADMIN_ID владельца.")
        if channel and not re.fullmatch(r"@[a-zA-Z0-9_]{4,32}|-100[0-9]{6,}", channel):
            raise SystemExit("Нужен CHANNEL_ID вида @channel или -100…")
        invite = var("CHANNEL_URL") or (
            "https://t.me/" + channel[1:] if channel.startswith("@") else ""
        )
        if channel and not re.fullmatch(r"https://t\.me/[+\w-]+(?:/[\w-]+)?", invite):
            raise SystemExit("Задайте CHANNEL_URL как ссылку https://t.me/…")
        if not re.fullmatch(r"@[a-zA-Z0-9_]{4,32}", support):
            raise SystemExit("Укажите контакт поддержки SUPPORT в формате @username.")
        data = Path(var("DATA_DIR", "data")).resolve()
        data.mkdir(exist_ok=True, parents=True)
        return cls(
            token,
            int(admin),
            channel,
            invite,
            support,
            data,
            ZoneInfo(var("TZ", "Europe/Moscow")),
        )


PLANS = {"free": "🌱 Free", "pro": "⚡ Pro", "max": "💎 Max"}
# Название, значение при первом запуске, минимум, максимум.
SETTINGS = {
    "free": ("🌱 Free · запросов в сутки", 2, 1, 500),
    "pro": ("⚡ Pro · запросов в сутки", 10, 1, 500),
    "max": ("💎 Max · запросов в сутки", 30, 1, 500),
    "price_pro": ("⚡ Pro · цена в ⭐", 149, 1, 10000),
    "price_max": ("💎 Max · цена в ⭐", 299, 1, 10000),
    "clip": ("✂️ Длина клипа, сек.", 15, 8, 30),
    "hour": ("🕐 Час поста", 12, 0, 23),
    "posts": ("📢 Посты в канал", 1, 0, 1),
    "sales": ("⭐ Продажи", 0, 0, 1),
    "pause": ("⏸ Пауза приёма ссылок", 0, 0, 1),
    "stickers": ("🎉 Стикеры", 1, 0, 1),
}


class Notice(Exception):
    """Текст, который можно безопасно показать в чате."""
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/db.py
"""One event loop, one database connection. Never await inside a transaction."""

import secrets
import sqlite3
import time

from .config import SETTINGS, Notice

DAY = 86400
ACTIVE = "('queued','working','sending')"


class DB:
    def __init__(self, path, *, temporary=False):
        self.temporary = temporary
        self.pg = str(path).startswith(("postgresql://", "postgres://"))
        if self.pg:
            from .postgres import Postgres

            self.c = Postgres(path)
        else:
            self.c = sqlite3.connect(path, timeout=8)
            self.c.row_factory = sqlite3.Row
        self.c.executescript(f"""
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users(
          uid INTEGER PRIMARY KEY, created INTEGER, state TEXT DEFAULT '',
          pending TEXT DEFAULT '', banner TEXT DEFAULT '', loop TEXT DEFAULT '',
          reminder INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS access(
          id INTEGER PRIMARY KEY, uid INTEGER, plan TEXT, added INTEGER, seconds INTEGER,
          charge TEXT UNIQUE, void INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS expiry ON access(uid,void);
        CREATE TABLE IF NOT EXISTS invoices(
          token TEXT PRIMARY KEY, uid INTEGER, plan TEXT, amount INTEGER,
          issued INTEGER, approved TEXT, charge TEXT UNIQUE, refunded INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS jobs(
          id INTEGER PRIMARY KEY, uid INTEGER, day TEXT, video TEXT, plan TEXT, status TEXT,
          banner TEXT, loop TEXT, duration INTEGER, ad INTEGER, msg INTEGER,
          created INTEGER, update_id INTEGER UNIQUE);
        CREATE UNIQUE INDEX IF NOT EXISTS single_job ON jobs(uid) WHERE status IN {ACTIVE};
        CREATE INDEX IF NOT EXISTS quota ON jobs(uid,day,status);
        CREATE TABLE IF NOT EXISTS studio(uid INTEGER PRIMARY KEY, seconds INTEGER DEFAULT 0, mode TEXT DEFAULT 'auto');
        CREATE TABLE IF NOT EXISTS selections(job INTEGER PRIMARY KEY, mode TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS posts(day TEXT PRIMARY KEY, sent INTEGER);
        """)
        with self.c:
            self.c.executemany(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT DO NOTHING",
                [(k, str(v[1])) for k, v in SETTINGS.items()],
            )

        self.run("INSERT INTO settings VALUES('ad','10') ON CONFLICT(k) DO UPDATE SET v='10'")
        self.settings = {r["k"]: r["v"] for r in self.c.execute("SELECT k,v FROM settings")}
        self.known = set()
        self.states = {}

    def studio(self, uid):
        return self.one("SELECT seconds,mode FROM studio WHERE uid=?", uid) or {
            "seconds": 0,
            "mode": "auto",
        }

    def customize(self, uid, seconds, mode):
        if seconds not in (0, 10, 15, 20, 25) or mode not in ("auto", "random", "ends"):
            raise Notice("Выберите вариант кнопкой.")
        self.run(
            """INSERT INTO studio(uid,seconds,mode) VALUES(?,?,?) ON CONFLICT(uid)
                DO UPDATE SET seconds=excluded.seconds,mode=excluded.mode""",
            uid,
            seconds,
            mode,
        )

    def one(self, sql, *params):
        return self.c.execute(sql, params).fetchone()

    def scalar(self, sql, *params):
        row = self.one(sql, *params)
        return next(iter(row.values())) if self.pg and row else (row[0] if row else None)

    def run(self, sql, *params):
        with self.c:
            return self.c.execute(sql, params)

    def get(self, key, fallback=""):
        return self.settings.get(key, fallback)

    def n(self, key):
        if self.temporary and key in ("posts", "sales"):
            return 0
        return int(self.get(key))

    def set(self, key, value):
        if self.temporary and key in ("posts", "sales") and int(value):
            raise Notice("Нужна постоянная база. Задайте DATABASE_URL в Render.")
        if key == "ad":
            value = 10
        if key in SETTINGS:
            _, _, lo, hi = SETTINGS[key]
            if not lo <= int(value) <= hi:
                raise Notice(f"Введите число от {lo} до {hi}.")
        self.run(
            "INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
            key,
            str(value),
        )

        self.settings[key] = str(value)

    def user(self, uid):
        return self.one("SELECT * FROM users WHERE uid=?", uid)

    def register(self, uid):
        if uid in self.known:
            return
        self.run(
            "INSERT INTO users(uid,created) VALUES(?,?) ON CONFLICT DO NOTHING",
            uid,
            int(time.time()),
        )

        if len(self.known) > 4096:
            self.known.clear()
            self.states.clear()
        self.known.add(uid)

    def change(self, uid, **fields):
        if fields == {"state": ""} and self.states.get(uid) == "":
            return
        assert set(fields) <= {"state", "pending", "banner", "loop", "reminder"}
        keys = ", ".join(f"{key}=?" for key in fields)
        self.run(f"UPDATE users SET {keys} WHERE uid=?", *fields.values(), uid)

        if "state" in fields:
            self.states[uid] = fields["state"]

    def plan(self, uid, now=None):
        now = int(time.time()) if now is None else now
        until = {"pro": 0, "max": 0}
        for row in self.c.execute(
            "SELECT * FROM access WHERE uid=? AND void=0 ORDER BY id", (uid,)
        ):
            k = row["plan"]
            until[k] = max(until[k], row["added"]) + row["seconds"]
        for k in ("max", "pro"):
            if until[k] > now:
                return k, until[k]
        return "free", 0

    def gift(self, uid, plan, days):
        if plan not in ("pro", "max") or not 1 <= days <= 3650 or not self.user(uid):
            raise Notice("Проверьте ID и срок. Пользователь должен запустить бота.")
        self.run(
            "INSERT INTO access(uid,plan,added,seconds) VALUES(?,?,?,?)",
            uid,
            plan,
            int(time.time()),
            days * DAY,
        )

    def revoke_gifts(self, uid):
        self.run("UPDATE access SET void=1 WHERE uid=? AND charge IS NULL", uid)

    def order(self, uid, plan, expected):
        if not self.n("sales") or self.n("pause"):
            raise Notice("Продажи временно закрыты.")
        if plan not in ("pro", "max") or self.n("price_" + plan) != expected:
            raise Notice("Цена изменилась. Откройте тарифы заново.")
        if self.plan(uid)[0] not in ("free", plan):
            raise Notice("Дождитесь окончания другого тарифа, чтобы не потерять дни.")
        token = secrets.token_urlsafe(20)
        self.run(
            "INSERT INTO invoices(token,uid,plan,amount,issued) VALUES(?,?,?,?,?)",
            token,
            uid,
            plan,
            expected,
            int(time.time()),
        )
        return token

    def invoice(self, uid, data):
        if data.get("currency") != "XTR":
            return None
        return self.one(
            "SELECT * FROM invoices WHERE token=? AND uid=? AND amount=?",
            data.get("invoice_payload"),
            uid,
            data.get("total_amount"),
        )

    def approve(self, q):
        uid = q["from"]["id"]
        inv = self.invoice(uid, q)
        if not inv or inv["charge"] or time.time() - inv["issued"] > 1800:
            return False
        if (
            not self.n("sales")
            or self.n("pause")
            or inv["amount"] != self.n("price_" + inv["plan"])
        ):
            return False
        if self.plan(uid)[0] not in ("free", inv["plan"]):
            return False
        if inv["approved"]:
            return inv["approved"] == q["id"]
        if self.one(
            """SELECT 1 FROM invoices WHERE uid=? AND charge IS NULL
                    AND approved IS NOT NULL AND issued>?""",
            uid,
            time.time() - 1800,
        ):
            return False
        self.run("UPDATE invoices SET approved=? WHERE token=?", q["id"], inv["token"])
        return True

    def paid(self, uid, payment):
        charge = payment["telegram_payment_charge_id"]
        with self.c:
            inv = self.invoice(uid, payment)
            if not inv or not charge:
                raise Notice("Не совпадают данные платежа.")
            if inv["charge"] == charge:
                return None
            if inv["charge"] or self.one("SELECT 1 FROM invoices WHERE charge=?", charge):
                raise Notice("У этого платежа уже есть другой счёт.")
            self.c.execute("UPDATE invoices SET charge=? WHERE token=?", (charge, inv["token"]))
            self.c.execute(
                """INSERT INTO access(uid,plan,added,seconds,charge)
                              VALUES(?,?,?,?,?)""",
                (uid, inv["plan"], int(time.time()), 30 * DAY, charge),
            )
            return inv["plan"]

    def refund(self, charge):
        with self.c:
            self.c.execute("UPDATE invoices SET refunded=1 WHERE charge=?", (charge,))
            self.c.execute("UPDATE access SET void=1 WHERE charge=?", (charge,))

    def used(self, uid, day):
        return self.scalar(
            """SELECT count(*) FROM jobs WHERE uid=? AND day=?
                            AND status IN ('queued','working','sending','done')""",
            uid,
            day,
        )

    def stats(self, day):
        return dict(
            self.one(
                f"""SELECT
         (SELECT count(*) FROM users) AS users,
         count(DISTINCT CASE WHEN status='done' THEN uid END) AS creators,
         (SELECT count(DISTINCT uid) FROM invoices WHERE charge IS NOT NULL AND refunded=0) AS buyers,
         2*count(CASE WHEN status='done' THEN 1 END) AS clips,
         2*count(CASE WHEN status='done' AND day=? THEN 1 END) AS today,
         count(CASE WHEN status IN {ACTIVE} THEN 1 END) AS queue,
         (SELECT coalesce(sum(amount),0) FROM invoices WHERE charge IS NOT NULL AND refunded=0) AS stars
         FROM jobs""",
                day,
            )
        )

    def reserve(self, uid, day, video, update_id):
        """Reserve a slot before any rendering. Failed attempts never consume quota."""
        with self.c:
            if self.pg:
                self.c.execute("SELECT uid FROM users WHERE uid=? FOR UPDATE", (uid,))
            else:
                self.c.execute("BEGIN IMMEDIATE")
            if self.one("SELECT 1 FROM jobs WHERE update_id=?", update_id):
                return None
            if self.n("pause"):
                raise Notice("🛠 Идёт обслуживание. Попробуйте немного позже.")
            account = self.user(uid)
            plan = self.plan(uid)[0]
            if self.one(f"SELECT 1 FROM jobs WHERE uid=? AND status IN {ACTIVE}", uid):
                raise Notice("⏳ Предыдущая пара ещё в работе.")
            if self.used(uid, day) >= self.n(plan):
                raise Notice("На сегодня запросы закончились. Лимит обновится в полночь.")
            if self.scalar(f"SELECT count(*) FROM jobs WHERE status IN {ACTIVE}") >= 20:
                raise Notice("Очередь заполнена. Пришлите ссылку через пару минут.")
            banner = (account["banner"] or self.get("banner")) if plan != "free" else ""
            loop = (account["loop"] or self.get("loop")) if plan == "max" else ""
            if plan != "free" and not banner:
                raise Notice("Загрузите видеобаннер MP4 до 10 секунд в разделе «Мои файлы».")
            if plan == "max" and not loop:
                raise Notice("Загрузите нижнее видео в разделе «Мои файлы» и повторите ссылку.")
            pref = self.studio(uid)
            jid = self.c.execute(
                """INSERT INTO jobs(uid,day,video,plan,status,banner,loop,
                duration,ad,created,update_id) VALUES(?,?,?,?,'queued',?,?,?,?,?,?) RETURNING id""",
                (
                    uid,
                    day,
                    video,
                    plan,
                    banner,
                    loop,
                    pref["seconds"] or self.n("clip"),
                    self.n("ad"),
                    int(time.time()),
                    update_id,
                ),
            ).fetchone()["id"]
            self.c.execute("INSERT INTO selections(job,mode) VALUES(?,?)", (jid, pref["mode"]))
            self.c.execute("UPDATE users SET pending='',state='' WHERE uid=?", (uid,))
        return jid

    def claim(self):
        return self.one("""UPDATE jobs SET status='working' WHERE id=(
        SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1)
        AND status='queued' RETURNING *""")

    def finish(self, jid, success):
        self.run(
            """UPDATE jobs SET status=?,banner='',loop='',video='' WHERE id=?""",
            "done" if success else "failed",
            jid,
        )

    def recover(self):
        self.run("UPDATE jobs SET status='queued' WHERE status='working'")
        uncertain = list(self.c.execute("SELECT * FROM jobs WHERE status='sending'"))
        for j in uncertain:
            self.finish(j["id"], False)
        return uncertain
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/hls.py
import shutil

"""Small HLS VOD reader. Only selected public, unencrypted, whole segments."""

import math
import re
from urllib.parse import urljoin

import aiohttp
from yarl import URL

from .config import Notice
from .source import NO_PARTS, parallel, run, trusted


def allowed(url):
    return trusted(url, "googlevideo.com") or trusted(url, "youtube.com")


async def get(session, url, limit, fmt):
    if not allowed(url):
        raise Notice(NO_PARTS)
    headers = {
        k: v
        for k, v in fmt.get("http_headers", {}).items()
        if k.lower() in ("user-agent", "accept-language", "referer", "origin")
    }
    async with session.get(
        URL(url, encoded=True),
        headers=headers,
        allow_redirects=False,
        timeout=aiohttp.ClientTimeout(total=16),
    ) as resp:
        if resp.status != 200:
            raise Notice(f"YouTube не выдал фрагменты HLS (HTTP {resp.status}).")
        if (resp.content_length or 0) > limit:
            raise Notice(NO_PARTS)
        buf = bytearray()
        async for piece in resp.content.iter_chunked(65536):
            if len(buf) + len(piece) > limit:
                raise Notice(NO_PARTS)
            buf.extend(piece)
        return bytes(buf)


def playlist(base, raw, starts, length):
    text = raw.decode("utf8", "replace")
    if (
        not text.startswith("#EXTM3U")
        or "#EXT-X-ENDLIST" not in text
        or any(tag in text for tag in ("#EXT-X-KEY:", "#EXT-X-BYTERANGE", "#EXT-X-STREAM-INF"))
    ):
        raise Notice(NO_PARTS)
    t = 0.0
    dt = None
    init = None
    parts = []
    for line in map(str.strip, text.splitlines()):
        if line.startswith("#EXT-X-MAP:"):
            m = re.search(r'URI="([^"]+)"', line)
            if not m or init or "BYTERANGE" in line:
                raise Notice(NO_PARTS)
            init = urljoin(base, m[1])
        elif line.startswith("#EXTINF:"):
            dt = float(line[8:].split(",")[0])
            if not math.isfinite(dt) or dt <= 0 or dt > 60:
                raise Notice(NO_PARTS)
        elif line and not line.startswith("#"):
            if not dt:
                raise Notice(NO_PARTS)
            parts.append((t, t + dt, urljoin(base, line)))
            t += dt
            dt = None
    windows = [[s for s in parts if s[1] > a + 0.001 and s[0] < a + length - 0.001] for a in starts]
    selected = {s[2] for w in windows for s in w}
    if not selected or len(selected) >= len({s[2] for s in parts}) or len(selected) > 100:
        raise Notice(NO_PARTS)
    if any(not w or w[-1][1] + 0.1 < a + length for w, a in zip(windows, starts, strict=True)):
        raise Notice(NO_PARTS)
    return init, windows


async def load_track(session, fmt, starts, length, folder, name):
    base = fmt["url"]
    init, windows = playlist(base, await get(session, base, 3_000_000, fmt), starts, length)
    preamble = await get(session, init, 1_000_000, fmt) if init else b""

    async def window(i, segments):
        path = folder / f"{name}{i}.bin"
        with path.open("wb") as stream:
            stream.write(preamble)
            for _, _, url in segments:
                stream.write(
                    await get(session, url, min(16_000_000, 60_000_000 - stream.tell()), fmt)
                )
        with path.open("rb") as f:
            head = f.read(32)
        if not (
            head.startswith((b"G", b"ID3", b"\xff")) or head[4:8] in (b"ftyp", b"styp", b"moof")
        ):
            raise Notice(NO_PARTS)
        return path, max(0, starts[i] - segments[0][0])

    return await parallel(*(window(i, w) for i, w in enumerate(windows)))


async def hls_parts(session, data, starts, length, folder):
    usable = [
        f
        for f in data.get("formats", [])
        if f.get("protocol") in ("m3u8", "m3u8_native")
        and not f.get("has_drm")
        and allowed(f.get("url", ""))
    ]
    videos = [
        f for f in usable if 144 <= (f.get("height") or 0) <= 1280 and f.get("vcodec") != "none"
    ]
    audio = [f for f in usable if f.get("vcodec") == "none" and f.get("acodec") != "none"]
    if not videos:
        raise Notice(NO_PARTS)
    videos.sort(key=lambda f: (f.get("acodec") == "none", abs(f["height"] - 480)))
    fmt = videos[0]
    try:
        if fmt.get("acodec") == "none" and audio:
            v, a = await parallel(
                load_track(session, fmt, starts, length, folder, "hv"),
                load_track(session, audio[0], starts, length, folder, "ha"),
            )
        else:
            v = await load_track(session, fmt, starts, length, folder, "hv")
            a = v
        for path, _ in a if shutil.which("ffprobe") else []:
            result = await run(
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mpegts,mov,aac",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "csv=p=0",
                path,
                timeout=10,
            )
            if b"audio" not in result:
                raise Notice(NO_PARTS)
        return list(zip(v, a, strict=True))
    except (aiohttp.ClientError, TimeoutError, ValueError, RuntimeError) as e:
        raise Notice(NO_PARTS) from e
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/link.py
"""One owner-paired outbound connection. Only video IDs, modes and selected tracks cross it."""

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets

from aiohttp import WSMsgType, web

from .config import Notice
from .telegram import button as b
from .telegram import keys


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def active(bot):
    link = getattr(bot, "pc", None)
    return link if link and not link.ws.closed else None


async def panel(bot, action, send, back):
    base = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if not re.fullmatch(r"https://[a-zA-Z0-9-]+\.onrender\.com", base):
        raise Notice("Нужен адрес сервиса Render в RENDER_EXTERNAL_URL.")
    code = ""
    if action in ("a.pair", "a.stop"):
        token = secrets.token_urlsafe(32) if action == "a.pair" else ""
        bot.db.set("pc_hash", digest(token) if token else "")
        old = active(bot)
        if old:
            await old.ws.close()
        if token:
            code = f"\n\nСкопируйте в окно программы на своём ПК. Код секретный, не пересылайте его.\n<code>{base}#{token}</code>"
    status = "🟢 Подключён" if active(bot) else "⚪ Отключён"
    await send(
        f"💻 <b>YouTube через ПК</b> · {status}\n\nПри подключении ссылки всех пользователей обрабатывает этот компьютер. Он получает ID ролика и параметры нарезки. На Render уходят только фрагменты. Старый код перестаёт работать при замене."
        + code,
        keys(
            [b("🔑 Новый код", "a.pair"), b("🔄 Статус", "a.pc")],
            [b("Отключить и отозвать код", "a.stop")],
            back,
        ),
    )


def install(app, bot):
    async def connect(req):
        value = req.headers.get("Authorization", "")
        saved = bot.db.get("pc_hash")
        if (
            not saved
            or not value.startswith("Bearer ")
            or not hmac.compare_digest(saved, digest(value[7:]))
        ):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=150000, heartbeat=25, compress=False)
        await ws.prepare(req)
        if saved != bot.db.get("pc_hash") or active(bot):
            await ws.close(code=1008)
            return ws
        pc = bot.pc = Connection(ws)
        try:
            async for msg in ws:
                if not pc.busy or msg.type not in (WSMsgType.TEXT, WSMsgType.BINARY):
                    break
                await asyncio.wait_for(pc.queue.put(msg.data), 15)
        finally:
            if bot.pc is pc:
                bot.pc = None
            if not pc.queue.full():
                pc.queue.put_nowait(None)
            await ws.close()
        return ws

    app.router.add_get("/pc", connect)


class Connection:
    def __init__(self, ws):
        self.ws = ws
        self.queue = asyncio.Queue(8)
        self.busy = False

    async def fetch(self, vid, target, folder, mode):
        if self.busy:
            raise Notice("ПК занят. Повторите через минуту.")
        self.busy = True
        try:
            async with asyncio.timeout(175):
                await self.ws.send_json(dict(vid=vid, target=target, mode=mode))
                header = json.loads(await self.queue.get())
                if "error" in header:
                    reason = re.sub(r"[^А-Яа-яёЁA-Za-z0-9 .,()—\[\]!-]", "", str(header["error"]))[
                        :200
                    ]
                    raise Notice("ПК · " + reason)
                starts = header["starts"]
                size = header["length"]
                offsets = header["offsets"]
                method = header["method"]
                if not (
                    len(starts) == 2
                    and all(type(t) is int and 0 <= t <= 43200 for t in starts)
                    and type(size) is int
                    and 7 <= size <= target
                    and starts[1] - starts[0] >= size
                    and len(offsets) == 4
                    and all(0 <= float(t) <= 60 for t in offsets)
                    and re.fullmatch("[а-яёА-ЯЁ ]{1,60}", method)
                ):
                    raise ValueError()
                tracks = []
                for i, offset in enumerate(offsets):
                    path = folder / f"part{i}.bin"
                    with path.open("wb") as stream:
                        while True:
                            chunk = await self.queue.get()
                            if (
                                not isinstance(chunk, bytes)
                                or stream.tell() + len(chunk) > 60000000
                            ):
                                raise ValueError()
                            if not chunk:
                                break
                            stream.write(chunk)
                        if not stream.tell():
                            raise ValueError()
                    tracks.append((path, float(offset)))
                return [tracks[:2], tracks[2:]], starts, size, method
        except Notice:
            raise
        except asyncio.CancelledError:
            await self.ws.close()
            raise
        except Exception as exc:
            await self.ws.close()
            raise Notice("Передача с ПК прервалась. Проверьте подключение в /admin.") from exc
        finally:
            self.busy = False
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/media.py
"""FFmpeg pipeline. Only local MP4 tracks enter the encoder."""

import json
from pathlib import Path

from .config import Notice
from .source import run


async def probe(path):
    raw = await run(
        "ffprobe",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,image2,png_pipe,jpeg_pipe,webp_pipe",
        "-of",
        "json",
        "-show_entries",
        "stream=codec_name,codec_type,width,height,duration:format=duration",
        path,
        timeout=10,
    )
    return json.loads(raw)


async def validate(path, kind):
    try:
        info = await probe(path)
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        if v["width"] * v["height"] > 9000000:
            raise ValueError()
        if v["codec_name"] not in ("h264", "hevc", "av1", "mpeg4", "vp9"):
            raise ValueError()
        seconds = float(v.get("duration") or info["format"]["duration"])
        if kind == "banner":
            if not 0 < seconds <= 10:
                raise Notice(
                    f"⏱ Длина баннера — {seconds:.2f} с. Пришлите ролик до 10 секунд, чтобы он вошёл целиком."
                )
            return max(1, round(seconds * 30))
        elif not 1 <= seconds <= 300:
            raise ValueError()
    except (RuntimeError, ValueError, StopIteration, KeyError, TimeoutError) as e:
        raise Notice(
            "🎞 Нужен видеобаннер MP4 или MOV до 10 секунд, до 20 МБ. Лучше H.264."
            if kind == "banner"
            else "Нужен MP4 от 1 секунды до 5 минут, лучше H.264."
        ) from e


def ad_filter(width, height, frames):
    # Normalize small container timebase differences without cutting the last scene.
    return (
        f"setpts=PTS-STARTPTS,fps=30,tpad=stop_mode=clone:stop_duration=0.2,"
        f"trim=end_frame={frames},setpts=N,{fit(width, height)}"
    )


async def ad_preview(src, out):
    frames = await validate(src, "banner")
    await run(
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-y",
        *local(src),
        "-map",
        "0:v:0",
        "-an",
        "-vf",
        ad_filter(432, 768, frames),
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-threads",
        "1",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        out,
        timeout=60,
    )
    return out


def fit(w, h):
    return (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p"
    )


def local(path, seek=None):
    opts = ["-protocol_whitelist", "file", "-format_whitelist", "mov,mpegts,aac", "-threads", "1"]
    if seek is not None:
        opts.extend(["-ss", str(seek)])
    return [*opts, "-i", str(path)]


async def render(tracks, length, out, banner=None, loop=None, ad=10, width=432):
    (vp, vo), (ap, ao) = tracks
    height = width * 16 // 9
    direct = vp.name == "telegram-source.mp4"
    vs, aus = (vo, ao) if direct else (None, None)
    if direct:
        vo = ao = 0
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-filter_complex_threads",
        "1",
        *local(vp, vs),
        *(
            local(ap, aus)
            if ap
            else ["-f", "lavfi", "-t", str(length), "-i", "anullsrc=r=48000:cl=stereo"]
        ),
    ]
    # Input fragment timestamps can start far into the original programme.
    video = (
        f"[0:v]setpts=PTS-STARTPTS,trim=start={vo:.6f}:duration={length},"
        f"setpts=PTS-STARTPTS,fps=30,tpad=stop_mode=clone:stop_duration=0.15,trim=duration={length},"
    )
    audio = (
        f"[1:a]asetpts=PTS-STARTPTS,atrim=start={ao:.6f}:duration={length},"
        "asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={length},atrim=duration={length}[audio]"
    )
    filters = [audio]
    if loop:
        h = height // 2
        args += ["-stream_loop", "-1", *local(loop)]
        filters += [
            video + fit(width, h) + "[upper]",
            f"[2:v]setpts=PTS-STARTPTS,fps=30,trim=duration={length},"
            f"scale={width}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,"
            f"crop={width}:{h},setsar=1,format=yuv420p[lower]",
            "[upper][lower]vstack=inputs=2:shortest=1[base]",
        ]
    else:
        # Keep the entire picture in focus with a matching soft background.
        filters += [
            video + "split=2[wide][front]",
            f"[wide]scale={width // 4}:{height // 4}:force_original_aspect_ratio=increase,"
            f"crop={width // 4}:{height // 4},boxblur=10:2,eq=brightness=-0.16,"
            f"scale={width}:{height},setsar=1[bg]",
            f"[front]scale={width}:{height}:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2,setsar=1[fg]",
            "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,format=yuv420p,setsar=1[base]",
        ]
    v, a = "[base]", "[audio]"
    expected = length
    if banner:
        b = 3 if loop else 2
        half = length / 2
        frames = await validate(banner, "banner")
        ad = frames / 30
        expected += ad
        args += local(banner)
        filters += [
            "[base]split=2[vl][vr]",
            "[audio]asplit=2[al][ar]",
            f"[vl]trim=end={half},setpts=PTS-STARTPTS[v1]",
            f"[vr]trim=start={half},setpts=PTS-STARTPTS[v2]",
            f"[al]atrim=end={half},asetpts=PTS-STARTPTS[a1]",
            f"[ar]atrim=start={half},asetpts=PTS-STARTPTS[a2]",
            f"[{b}:v]{ad_filter(width, height, frames)}[advert]",
            f"anullsrc=r=48000:cl=stereo,atrim=duration={ad},aformat=sample_fmts=fltp[silence]",
            "[v1][a1][advert][silence][v2][a2]concat=n=3:v=1:a=1[video][sound]",
        ]
        v, a = "[video]", "[sound]"
    await run(
        *args,
        "-filter_complex",
        ";".join(filters),
        "-map",
        v,
        "-map",
        a,
        "-t",
        str(expected),
        "-c:v",
        "libx264",
        "-threads",
        "1",
        "-preset",
        "ultrafast",
        "-crf",
        "21",
        "-maxrate",
        "3600k",
        "-bufsize",
        "6000k",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        "-map_metadata",
        "-1",
        out,
        timeout=180,
    )
    info = await probe(out)
    depths = {s["codec_type"]: float(s.get("duration") or 0) for s in info["streams"]}
    if out.stat().st_size > 48_000_000 or any(
        abs(depths.get(k, 0) - expected) > 0.25 for k in ("video", "audio")
    ):
        raise Notice("Фрагмент получился неполным. Попробуйте другую ссылку.")
    return Path(out)
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/page.py
"""Read only public metadata and directly advertised, unencrypted DASH tracks."""

import json
import re

import aiohttp

from .config import Notice
from .source import formats, trusted, youtube_error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"


def embedded(page, name):
    match = re.search(r"(?:\b" + name + r'|window\["' + name + r'"\])\s*=\s*(?=\{)', page)
    return json.JSONDecoder().raw_decode(page, match.end())[0] if match else {}


def parse(page, vid):
    player = embedded(page, "ytInitialPlayerResponse")
    status = player.get("playabilityStatus", {})
    if status.get("status") != "OK":
        reason = youtube_error(str(status.get("reason", "")).encode())
        if status.get("status") == "LOGIN_REQUIRED" and "YT-META" in str(reason):
            raise Notice("YouTube требует вход для этой записи.")
        raise reason
    video = player["videoDetails"]
    if (
        video.get("videoId") != vid
        or video.get("isLive")
        or video.get("isPrivate")
        or player.get("streamingData", {}).get("drmFamilies")
    ):
        raise Notice("Нужна открытая запись завершённого видео.")
    duration = int(video["lengthSeconds"])
    if not 24 <= duration <= 43200:
        raise Notice("Выберите запись длиной от 24 секунд до 12 часов.")
    data = dict(id=vid, duration=duration, formats=[], heatmap=[], subtitles={})
    for f in player["streamingData"].get("adaptiveFormats", []):
        mime = f.get("mimeType", "").split(";")[0]
        if (
            mime not in ("video/mp4", "audio/mp4")
            or f.get("drmFamilies")
            or not trusted(f.get("url", ""), "googlevideo.com")
        ):
            continue
        audio = mime == "audio/mp4"
        data["formats"].append(
            dict(
                url=f["url"],
                format_id=str(f["itag"]),
                protocol="https",
                ext="m4a" if audio else "mp4",
                acodec="aac" if audio else "none",
                vcodec="none" if audio else ("avc" if "avc" in f["mimeType"] else "video"),
                width=f.get("width"),
                height=f.get("height"),
                fps=f.get("fps"),
                http_headers={"User-Agent": UA},
            )
        )
    formats(data)
    for t in (
        player.get("captions", {})
        .get("playerCaptionsTracklistRenderer", {})
        .get("captionTracks", [])
    ):
        url = t.get("baseUrl", "")
        if trusted(url, "youtube.com"):
            lang = t.get("languageCode", "en")
            data.setdefault("language", lang)
            data["subtitles"][lang] = [
                dict(ext="json3", url=url + ("&" if "?" in url else "?") + "fmt=json3")
            ]
    for match in re.finditer(r'"markersList"\s*:\s*(?=\{)', page):
        try:
            markers = json.JSONDecoder().raw_decode(page, match.end())[0]
            if markers.get("markerType") == "MARKER_TYPE_HEATMAP":
                for marker in markers["markers"]:
                    t = float(marker["startMillis"]) / 1000
                    end = t + float(marker["durationMillis"]) / 1000
                    val = float(marker["intensityScoreNormalized"])
                    if 0 <= t < end <= duration + 10 and 0 <= val <= 1:
                        data["heatmap"].append(dict(start_time=t, end_time=end, value=val))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    if data["heatmap"]:
        return data
    for m in re.finditer(r'"(?:heatMarkerRenderer|heatMarker)"\s*:\s*(?=\{)', page):
        try:
            item = json.JSONDecoder().raw_decode(page, m.end())[0]
            start = float(item.get("timeRangeStartMillis", item.get("startMillis"))) / 1000
            end = start + float(item["durationMillis"]) / 1000
            score = float(
                item.get("heatMarkerIntensityScoreNormalized", item.get("intensityScoreNormalized"))
            )
            if 0 <= start < end <= duration + 10 and 0 <= score <= 1:
                data["heatmap"].append(dict(start_time=start, end_time=end, value=score))
        except (ValueError, TypeError, KeyError):
            continue
    return data


async def public_page(vid):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
        raise ValueError()
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=12)) as s:
        async with s.get(
            "https://www.youtube.com/watch?v=" + vid,
            headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"},
            allow_redirects=False,
        ) as r:
            if r.status != 200:
                raise youtube_error(f"HTTP error {r.status}".encode())
            raw = bytearray()
            async for chunk in r.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > 6_000_000:
                    raise ValueError()
    return parse(raw.decode("utf8", "replace"), vid)
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/postgres.py
"""Small DB-API adapter for the fixed, parameterized ClipDuo statements."""

from psycopg import connect
from psycopg.rows import dict_row


class Postgres:
    def __init__(self, url):
        self.conn = connect(
            url, autocommit=True, row_factory=dict_row, connect_timeout=10, prepare_threshold=None
        )

    def executescript(self, schema):
        with self.conn.transaction():
            for sql in schema.split(";"):
                if not sql.strip() or sql.strip().startswith("PRAGMA"):
                    continue
                sql = (
                    sql.replace("id INTEGER PRIMARY KEY,", "id BIGSERIAL PRIMARY KEY,")
                    if "uid INTEGER PRIMARY KEY" not in sql
                    else sql
                )
                self.conn.execute(sql.replace("INTEGER", "BIGINT"))

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s"), params)

    def executemany(self, sql, params):
        with self.conn.cursor() as cur:
            cur.executemany(sql.replace("?", "%s"), params)

    def __enter__(self):
        self.tx = self.conn.transaction()
        return self.tx.__enter__()

    def __exit__(self, *exc):
        return self.tx.__exit__(*exc)

    def close(self):
        self.conn.close()
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/posts.py
from datetime import timedelta

from .telegram import TelegramError, button, keys

NUDGES = (
    "✂️ Я готов к монтажу! Какой ролик нарежем на этот раз?",
    "🎬 Пришли ссылку на YouTube. Подберу два момента для твоей ленты.",
    "👋 Нашёл классный выпуск? Давай превратим его в пару коротких видео.",
    "⚡ Есть минутка? Выбери ролик, монтаж я беру на себя.",
    "🍿 Что сегодня смотрим? Жду ссылку, чтобы сделать два клипа.",
    "🎞 Время для новой пары! Кидай видео, когда будешь готов.",
)
TIPS = (
    "🎧 Хотите вставить рекламу? На Pro и Max я поставлю ролик на паузу и покажу баннер целиком. Вся реклама идёт без звука.",
    "💡 Для первого клипа попробуйте выпуск с главами. Они помогают найти начало новой темы.",
    "🎮 На Max можно добавить второе видео вниз. Его звук выключен, поэтому голос ведущего останется слышен.",
    "🎬 У двух клипов разные таймкоды. Сравните их первые три секунды и решите, какой опубликовать первым.",
    "🎞 Для баннера удобно использовать вертикальный ролик 9∶16. Горизонтальные баннеры тоже помещаются целиком.",
    "📎 Можно отправлять и короткие ссылки youtu.be. Один запрос даёт сразу два файла.",
    "📊 Когда у видео есть карта повторных просмотров, я ищу на ней отдельные пики интереса.",
    "🎨 Чтобы сменить оформление следующей пары, откройте «Мои файлы» и загрузите видеорекламу до 10 секунд.",
    "🔔 В профиле есть напоминания. Их можно включить на время монтажа и в любой момент отключить.",
    "⏱ Если исходник короткий, клипы тоже будут короче. Так два отрывка не повторяют друг друга.",
)


def post(db, day):
    n = db.scalar("SELECT count(*) FROM posts WHERE sent=1")
    if n == 0:
        return (
            f"👋 <b>Знакомьтесь, ClipDuo!</b>\n\n"
            "Отправьте боту ссылку на YouTube и получите два вертикальных клипа. "
            f"Запросов в сутки на Free — {db.n('free')}.\n\n"
            "На Pro можно вставить свой баннер, а на Max ещё и добавить видео в нижнюю половину экрана. "
            "Начните с записи, которую вам можно использовать. 🎬"
        )
    st = db.stats(day)
    if n == 1:
        return (
            f"🎉 <b>Как прошёл старт ClipDuo?</b>\n\n"
            f"Открыли бота — {st['users']}\nПолучили клипы — {st['creators']}\n"
            f"Купили тариф — {st['buyers']}\nГотовых клипов — {st['clips']}\n\n"
            "Вот наши первые результаты. Заходите за своей парой! ✂️"
        )
    return (
        f"<b>ClipDuo · день {n + 1}</b>\n\n{TIPS[(n - 2) % len(TIPS)]}\n\n"
        f"Всего клипов — {st['clips']}   ·   Авторов — {st['creators']}"
    )


async def tick(bot, now):
    db, tg, cfg = bot.db, bot.tg, bot.cfg
    day = now.date().isoformat()
    first = not db.scalar("SELECT count(*) FROM posts WHERE sent=1")
    if cfg.channel and db.n("posts") and (first or now.hour >= db.n("hour")):
        row = db.run("INSERT INTO posts VALUES(?,0) ON CONFLICT DO NOTHING", day)
        if row.rowcount:
            try:
                await tg.say(
                    cfg.channel,
                    post(db, day),
                    keys(
                        [
                            button(
                                "✂️ Сделать два клипа",
                                "https://t.me/" + bot.name + "?start=channel",
                                "primary",
                            )
                        ]
                    ),
                )
                db.run("UPDATE posts SET sent=1 WHERE day=?", day)
            except TelegramError as e:
                # A response timeout is ambiguous. Do not duplicate an accepted post.
                if e.code:
                    db.run("DELETE FROM posts WHERE day=?", day)
                await bot.warn(
                    "Не удалось подтвердить публикацию. Проверьте права бота и канал.", "channel"
                )
    due = list(
        db.c.execute(
            """SELECT uid FROM users WHERE reminder>0 AND reminder<=?
                             ORDER BY reminder LIMIT 60""",
            (int(now.timestamp()),),
        )
    )
    for row in due:
        uid = row["uid"]
        db.change(uid, reminder=int((now + timedelta(hours=1)).timestamp()))
        try:
            if not db.n("pause"):
                line = NUDGES[(now.hour + uid) % len(NUDGES)]
                await tg.say(
                    uid,
                    line,
                    keys([button("🎬 Начать", "cut", "primary"), button("🔕 Выключить", "off")]),
                    silent=True,
                )
        except TelegramError as e:
            if e.code in (400, 403):
                db.change(uid, reminder=0)
            if e.retry:
                break
        await bot.throttle()
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/runtime.py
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
from .link import active
from .telegram import Telegram, TelegramError, button, keys
from .uploads import uploaded_parts
from .webhook import serve

LOG = logging.getLogger("clipduo")


async def process(bot, job):
    db, tg, uid, jid = bot.db, bot.tg, job["uid"], job["id"]
    started = time.monotonic()
    stage = "подписка"
    direct = job["video"].startswith("tg:")

    async def status(text):
        if job["msg"]:
            await bot.soft(uid, f"🎬 <b>Пара №{jid}</b>\n{text}", edit=job["msg"])

    async def asset(kind, folder):
        if not job[kind]:
            return None
        path = folder / ("lower.mp4" if kind == "loop" else "advert.mp4")
        await tg.download(job[kind], path)
        if kind != "banner":
            await media.validate(path, kind)
        return path

    try:
        with TemporaryDirectory(prefix="clipduo-") as tmp:
            folder = Path(tmp)
            async with asyncio.timeout(420):
                if not await bot.member(uid):
                    raise Notice("Подпишитесь на канал и отправьте ссылку снова.")
                mode = db.scalar("SELECT mode FROM selections WHERE job=?", jid) or "auto"
                stage = "материалы"
                banner, loop = await source.parallel(asset("banner", folder), asset("loop", folder))
                if direct:
                    stage = "файл Telegram"
                    await status("📥 Проверяю исходник и выбираю моменты…")
                    tracks, starts, length, method = await uploaded_parts(
                        tg, job["video"][3:], job["duration"], folder, mode
                    )
                else:
                    stage = "метаданные"
                    pc = active(bot)
                    if pc:
                        await status("🔎 Выбираю моменты и получаю фрагменты через ПК…")
                        tracks, starts, length, method = await pc.fetch(
                            job["video"], job["duration"], folder, mode
                        )
                    else:
                        await status("🔎 Проверяю доступ к записи на YouTube…")
                        info = await source.metadata(job["video"])
                        stage = "отрезки"
                        await status("🎞 Загружаю выбранные фрагменты…")
                        tracks, starts, length, method = await source.parts_for(
                            bot.session, info, job["duration"], folder, mode
                        )
                stage = "монтаж"
                await status(f"✂️ Монтирую два клипа по {length} сек.\nВыбор — {method}.")
                async with bot.encoding:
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
        keyboard = keys([button("🏠 В меню", "home")])
        if stage in ("метаданные", "отрезки"):
            LOG.warning("YouTube %s · %s", stage, text)
            if uid == bot.cfg.admin and not active(bot):
                text += "\n\n💻 В /admin → «YouTube через ПК» можно подключить свой компьютер для обработки ссылок."
            keyboard = keys(
                [button("🔗 Другая ссылка", "cut")],
                [button("🏠 В меню", "home")],
            )
        await bot.soft(uid, f"⚠️ {text}\nЗапрос не списан.", keyboard, job["msg"])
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
            try:
                await asyncio.wait_for(bot.wake.wait(), timeout=60)
            except TimeoutError:
                pass
            bot.wake.clear()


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
            t = time.monotonic()
            await bot.handle(update)
            elapsed = time.monotonic() - t
            if elapsed > 1:
                LOG.info("Slow update %s · %.2f sec", update["update_id"], elapsed)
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
            "studio": "Студия монтажа",
            "history": "Мои нарезки",
            "ping": "Замер отклика",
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
            pending = list(bot.background)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            db.c.close()


if __name__ == "__main__":
    asyncio.run(main())
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/source.py
"""YouTube metadata, moment ranking and bounded DASH MP4 range reads."""

import asyncio
import json
import math
import os
import re
import secrets
import signal
import struct
import sys
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import aiohttp
from yarl import URL

from .config import Notice

BAD_SOURCE = "Не удалось получить данные ролика с YouTube."


def youtube_error(stderr):
    text = stderr.decode("utf8", "replace").lower().replace("’", "'")
    for tokens, reason in [
        (
            ("not a bot", "confirm you're", "automated queries", "unusual traffic"),
            "YouTube требует проверку для этого сервера. Открытая ссылка тоже может не сработать.",
        ),
        (
            (
                "private video",
                "members-only",
                "members only",
                "sign in to confirm your age",
                "age-restricted",
                "login required",
            ),
            "YouTube требует вход или ограничил доступ к этой записи.",
        ),
        (("429", "too many requests"), "YouTube временно ограничил запросы с сервера (HTTP 429)."),
        (("403", "forbidden"), "YouTube отклонил запрос с сервера (HTTP 403)."),
        (
            ("certificate verify failed", "sslcertverificationerror"),
            "Не удалось проверить сертификат соединения с YouTube.",
        ),
        (
            ("not available in your country", "geo restricted"),
            "Видео недоступно в регионе сервера.",
        ),
        (
            ("video unavailable", "video is unavailable", "has been removed"),
            "YouTube сообщает, что запись недоступна на сервере.",
        ),
        (
            ("timed out", "timeout", "connection reset", "temporary failure", "http error 50"),
            "Сеть не ответила вовремя [YT-NET].",
        ),
        (
            ("requested format", "no video formats", "only images"),
            "YouTube не предоставил дорожки видео [YT-FORMAT].",
        ),
        (
            ("javascript runtime", "challenge solving", "signature extraction"),
            "Не удалось прочитать данные проигрывателя YouTube [YT-JS].",
        ),
    ]:
        if any(t in text for t in tokens):
            return Notice(reason)
    return Notice("Не удалось прочитать страницу видео [YT-META].")


NO_PARTS = "У ролика нет доступных фрагментов нужного формата. Целиком его скачивать не буду."
HOOKS = re.compile(
    r"вдруг|оказал|неожидан|никогда|секрет|смотри|лучш|побед|финал|смешн|рекорд|ошибк|почему|[!?]|laugh|surpris|secret|best|reveal|win\b|final|amazing|why\b",
    re.I,
)
SKIP = re.compile(r"реклам|спонсор|вступлен|интро|подпиш|sponsor|intro|subscribe|outro", re.I)


def video_id(text):
    text = text.strip()
    if len(text) > 2048 or any(c.isspace() for c in text):
        return None
    try:
        u = urlsplit(text if "://" in text else "https://" + text)
        if u.scheme not in ("http", "https") or u.username or u.password or u.port:
            return None
        parts = u.path.strip("/").split("/")
        if u.hostname == "youtu.be" and len(parts) == 1:
            val = parts[0]
        elif u.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
            if parts == ["watch"]:
                val = parse_qs(u.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in ("shorts", "embed", "live", "v"):
                val = parts[1]
            else:
                return None
        else:
            return None
        return val if re.fullmatch(r"[a-zA-Z0-9_-]{11}", val) else None
    except ValueError:
        return None


async def run(*cmd, timeout=60):
    # No shell. The tool subprocess does not inherit Telegram credentials.
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "HOME",
            "SystemRoot",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "PATHEXT",
            "COMSPEC",
            "WINDIR",
            "PYTHONUTF8",
            "LANG",
            "PYTHONPATH",
            "TMPDIR",
            "SSL_CERT_FILE",
            "DENO_DIR",
            "REQUESTS_CA_BUNDLE",
            "http_proxy",
            "HTTP_PROXY",
            "https_proxy",
            "HTTPS_PROXY",
            "NO_PROXY",
            "no_proxy",
        )
    }
    proc = await asyncio.create_subprocess_exec(
        *map(str, cmd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        start_new_session=os.name != "nt",
    )
    try:
        stdout, _stderr = await asyncio.wait_for(proc.communicate(), timeout)
    finally:
        if proc.returncode is None:
            try:
                if os.name == "nt":
                    proc.kill()
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
    if proc.returncode:
        if "yt_dlp" in cmd:
            if proc.returncode == -9 or b"MemoryError" in _stderr:
                raise Notice(
                    "Процесс чтения YouTube остановлен. Проверьте память сервера [YT-MEM]."
                )
            raise youtube_error(_stderr)
        # The command and stderr may contain signed URLs.
        raise RuntimeError(f"{os.path.basename(str(cmd[0]))} exited {proc.returncode}")
    return stdout


async def metadata(vid):
    for attempt in range(2):
        try:
            return await extract(vid)
        except TimeoutError:
            if attempt:
                raise Notice("YouTube дважды не ответил вовремя [YT-NET].") from None
        except Notice as error:
            if any(k in str(error) for k in ("YT-META", "YT-FORMAT", "YT-JS", "YT-MEM")):
                from .page import public_page

                try:
                    return await public_page(vid)
                except Notice as alt:
                    if "YT-META" not in str(alt):
                        raise
                except (
                    TimeoutError,
                    aiohttp.ClientError,
                    ValueError,
                    AttributeError,
                    TypeError,
                    KeyError,
                    RecursionError,
                ):
                    pass
                raise error from None
            if attempt or "YT-NET" not in str(error):
                raise
        await asyncio.sleep(1)


async def extract(vid):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
        raise Notice(BAD_SOURCE)
    try:
        raw = await run(
            sys.executable,
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--no-playlist",
            "--skip-download",
            "--no-cache-dir",
            "--js-runtimes",
            "node",
            "--no-warnings",
            "--no-check-formats",
            "--compat-options",
            "no-certifi",
            "--socket-timeout",
            "9",
            "--retries",
            "1",
            "--extractor-retries",
            "1",
            "--dump-single-json",
            "--",
            "https://www.youtube.com/watch?v=" + vid,
            timeout=65,
        )
        data = json.loads(raw)
    except (RuntimeError, ValueError) as e:
        raise Notice(BAD_SOURCE) from e
    if data.get("id") != vid or data.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        raise Notice("Нужна запись завершённого видео, доступная без входа.")
    if not 24 <= float(data.get("duration") or 0) <= 43200:
        raise Notice("Выберите запись длиной от 24 секунд до 12 часов.")
    return data


def trusted(url, domain):
    try:
        u = urlsplit(url)
        return (
            u.scheme == "https"
            and u.hostname
            and not u.username
            and not u.password
            and not u.port
            and (u.hostname == domain or u.hostname.endswith("." + domain))
        )
    except ValueError:
        return False


async def captions(session, data):
    for group in ("subtitles", "automatic_captions"):
        tracks = data.get(group) or {}
        for lang in dict.fromkeys([data.get("language"), "ru-orig", "ru", "en-orig", "en"]):
            url = next(
                (
                    f["url"]
                    for f in tracks.get(lang, [])
                    if f.get("ext") == "json3" and trusted(f.get("url", ""), "youtube.com")
                ),
                None,
            )
            if not url:
                continue
            try:
                async with (
                    asyncio.timeout(5),
                    session.get(URL(url, encoded=True), allow_redirects=False) as r,
                ):
                    if r.status != 200:
                        return []
                    raw = bytearray()
                    async for piece in r.content.iter_chunked(65536):
                        raw.extend(piece)
                        if len(raw) > 3_000_000:
                            return []
                    events = json.loads(raw).get("events") or []
                    return [
                        (e["tStartMs"] / 1000, "".join(s.get("utf8", "") for s in e["segs"]))
                        for e in events
                        if e.get("segs") and "tStartMs" in e
                    ]
            except (ValueError, KeyError, TypeError, aiohttp.ClientError, TimeoutError):
                return []
    return []


def moments(data, target, transcript=()):
    total = float(data["duration"])
    length = min(target, int(total * 0.30))
    maxstart = max(0, math.floor(total - length - 0.5))
    candidates = [(0.01, 0.24 * total - length / 2), (0.01, 0.72 * total - length / 2)]
    method = "разные части записи"
    for t, text in transcript:
        if text.strip() and not SKIP.search(text):
            candidates.append((0.6 + min(3, len(HOOKS.findall(text))) * 0.45, t - length * 0.25))
            method = "субтитры"
    for item in data.get("chapters") or []:
        title = item.get("title", "")
        if item.get("start_time") is not None and not SKIP.search(title):
            candidates.append((1 + bool(HOOKS.search(title)), item["start_time"]))
            method = "главы" if not transcript else "главы и субтитры"
    heat = data.get("heatmap") or []
    for i, item in enumerate(heat):
        if any(item.get(k) is None for k in ("value", "start_time", "end_time")):
            continue
        center = (item["start_time"] + item["end_time"]) / 2
        if center < min(6, total * 0.05) or item["value"] < 0.03:
            continue
        # Compare with neighbours to avoid a whole plateau or end credits.
        local = [x.get("value") or 0 for x in heat[max(i - 4, 0) : i + 5]]
        if item["value"] < max(local) or center > total - min(20, total * 0.055):
            continue
        score = 2.2 + 3 * item["value"] + 6 * (item["value"] - sum(local) / len(local))
        candidates.append((score, center - length * 0.4))
        method = "повторные просмотры"
    ranked = [(score, max(0, min(maxstart, round(t)))) for score, t in candidates]
    first = max(ranked, key=lambda x: x[0])[1]
    pool = [(s, t) for s, t in ranked if abs(first - t) >= length + 1]
    # Penalize neighbouring peaks of the same event.
    second = max(
        pool,
        key=lambda p: p[0] * min(1, abs(p[1] - first) / (length * 2)),
        default=(0, maxstart if first < maxstart / 2 else 0),
    )[1]
    return sorted([first, second]), length, method


def formats(data):
    usable = [
        f
        for f in data.get("formats", [])
        if f.get("protocol") == "https"
        and not f.get("has_drm")
        and trusted(f.get("url", ""), "googlevideo.com")
    ]
    video = [
        f
        for f in usable
        if f.get("ext") == "mp4"
        and f.get("acodec") == "none"
        and 140 <= (f.get("height") or 0) <= 1280
        and (f.get("width") or 0) <= 1920
    ]
    audio = [
        f
        for f in usable
        if f.get("ext") == "m4a"
        and f.get("vcodec") == "none"
        and (f.get("audio_channels") or 2) <= 2
    ]
    video.sort(
        key=lambda f: (
            abs(min(f.get("width") or 480, f["height"]) - 480),
            not str(f.get("vcodec")).startswith("avc"),
            (f.get("fps") or 30) > 30,
        )
    )
    audio.sort(
        key=lambda f: (
            not str(f["format_id"]).startswith("140"),
            -(f.get("language_preference") or 0),
            "drc" in f["format_id"],
        )
    )
    if not video or not audio:
        raise Notice(NO_PARTS)
    return video, audio


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    offset: int
    size: int


def index_mp4(buf):
    """Parse ISO BMFF sidx v0/v1. Preserve ftyp + moov, omit obsolete sidx."""
    pos = 0
    while pos + 8 <= len(buf):
        size, kind = struct.unpack_from(">I4s", buf, pos)
        if size < 8 or size > 1_000_000:
            raise Notice(NO_PARTS)
        if pos + size > len(buf):
            return None
        if kind == b"sidx":
            version = buf[pos + 8]
            if version not in (0, 1) or b"moov" not in buf[:pos]:
                raise Notice(NO_PARTS)
            (scale,) = struct.unpack_from(">I", buf, pos + 16)
            start, delta = struct.unpack_from(">QQ" if version else ">II", buf, pos + 20)
            p = pos + (36 if version else 28)
            (count,) = struct.unpack_from(">H", buf, p + 2)
            offset = pos + size + delta
            if not count or not scale or p + 4 + 12 * count > pos + size:
                raise Notice(NO_PARTS)
            segments = []
            for i in range(count):
                n, ticks = struct.unpack_from(">II", buf, p + 4 + i * 12)
                if n >> 31 or not n or not ticks:
                    raise Notice(NO_PARTS)
                segments.append(Segment(start / scale, (start + ticks) / scale, offset, n))
                start += ticks
                offset += n
            return buf[:pos], segments
        if kind not in (b"ftyp", b"moov", b"free", b"pdin", b"styp"):
            raise Notice(NO_PARTS)
        pos += size
    return None


async def read_range(session, fmt, start, end):
    if start < 0 or end < start or end - start >= 5_000_000:
        raise Notice(NO_PARTS)
    headers = {
        k: v
        for k, v in fmt.get("http_headers", {}).items()
        if k.lower() in ("user-agent", "accept", "accept-language", "referer", "origin")
    }
    headers.update({"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
    async with session.get(
        URL(fmt["url"], encoded=True),
        headers=headers,
        allow_redirects=False,
        timeout=aiohttp.ClientTimeout(total=18),
    ) as r:
        # Never accept a server's fallback to an entire file.
        cr = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("Content-Range", ""))
        if (
            r.status != 206
            or not cr
            or int(cr[1]) != start
            or int(cr[2]) != end
            or end - start + 1 >= int(cr[3])
        ):
            if r.status in (403, 429):
                raise Notice(
                    f"Сервер YouTube отклонил запрос (HTTP {r.status}). Попробуйте позже или выберите другое видео."
                )
            raise Notice(NO_PARTS if r.status in (200, 206) else BAD_SOURCE)
        return await r.content.readexactly(end - start + 1)


async def parallel(*tasks):
    group = [asyncio.create_task(t) for t in tasks]
    try:
        return await asyncio.gather(*group)
    finally:
        for t in group:
            if not t.done():
                t.cancel()
        await asyncio.gather(*group, return_exceptions=True)


async def track(session, choices, starts, length, folder, kind):
    for fmt in choices[:3]:
        try:
            head = await read_range(session, fmt, 0, 8191)
            index = index_mp4(head)
            if index is None:
                head += await read_range(session, fmt, len(head), 131071)
                index = index_mp4(head)
            if not index:
                raise Notice(NO_PARTS)
            init, parts = index
            windows = [[s for s in parts if s.end > t and s.start < t + length] for t in starts]
            if any(not w for w in windows) or len(set().union(*windows)) >= len(parts):
                raise Notice(NO_PARTS)
            if any(sum(s.size for s in window) > 60_000_000 for window in windows):
                raise Notice(NO_PARTS)

            async def fetch(i, window, init=init, fmt=fmt):
                path = folder / f"{kind}{i}.mp4"
                last = window[-1].offset + window[-1].size
                with path.open("wb") as stream:
                    stream.write(init)
                    for a in range(window[0].offset, last, 4_000_000):
                        stream.write(
                            await read_range(session, fmt, a, min(last - 1, a + 3_999_999))
                        )
                return path, max(0, starts[i] - window[0].start)

            return await parallel(*(fetch(i, w) for i, w in enumerate(windows)))
        except (
            aiohttp.ClientError,
            TimeoutError,
            asyncio.IncompleteReadError,
            Notice,
            struct.error,
        ) as e:
            failure = e
            if isinstance(e, Notice) and "429" in str(e):
                break
    if isinstance(failure, Notice):
        raise failure
    raise Notice(BAD_SOURCE) from failure


def choose(data, target, mode, subs=()):
    starts, length, method = moments(data, target, subs)
    total = int(data["duration"])
    if mode == "random":
        span = max(1, total // 2 - length - 1)
        starts = [secrets.randbelow(span), total // 2 + secrets.randbelow(span)]
        method = "случайные моменты из двух половин"
    elif mode == "ends":
        starts = [0, total - length - 1]
        method = "начало и финал"
    return starts, length, method


async def parts_for(session, data, target, folder, mode="auto"):
    from .hls import hls_parts

    subs = await captions(session, data) if mode == "auto" and not data.get("heatmap") else []
    starts, length, method = choose(data, target, mode, subs)
    try:
        video, audio = formats(data)
        v, a = await parallel(
            track(session, video, starts, length, folder, "v"),
            track(session, audio, starts, length, folder, "a"),
        )
        return list(zip(v, a, strict=True)), starts, length, method
    except Notice as original:
        if "429" in str(original):
            raise
        try:
            windows = await hls_parts(session, data, starts, length, folder)
            return windows, starts, length, method
        except Notice as alt:
            if "429" in str(alt) or str(original) == NO_PARTS:
                raise
            raise original from None
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/studio.py
"""User-facing studio and history. No extra tables containing source URLs."""

import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from . import media
from .config import PLANS, Notice
from .telegram import button as b
from .telegram import keys

HOME = [b("‹ В меню", "home")]
MODES = {"auto": "🔥 Популярные", "random": "🎲 Случайные", "ends": "🏁 Старт и финал"}
TIPS = [
    "🎙 <b>Интервью</b>\nПоставьте 25 секунд, чтобы в клип уместились и вопрос, и ответ.",
    "🎮 <b>Геймплей</b>\nВыберите 10 секунд и случайные моменты. Попробуйте разные пары на длинной записи.",
    "🌱 <b>До и после</b>\nДля видео с преображением выберите «Старт и финал». Получите результат и исходную точку.",
    "🎞 <b>Реклама</b>\nВидеобаннер 9∶16 займёт весь экран. Для других пропорций останутся поля, но края будут видны.",
    "🎧 <b>Чистый звук</b>\nНа Max слышно только верхний ролик. Во время рекламы все аудиодорожки молчат.",
]


class Studio:
    def resume(self, uid):
        return (
            [b("▶️ Продолжить по ссылке", "check", "success")]
            if self.db.user(uid)["pending"]
            else []
        )

    async def saved(self, uid, send, kind, common=False):
        rows = []
        if kind == "banner":
            rows.append(
                [b("👀 Посмотреть без звука", "preview.common" if common else "preview", "primary")]
            )
        if not common:
            rows.append(
                [b("🎮 Нижнее видео", "upload.loop")]
                if self.db.plan(uid)[0] == "max" and kind == "banner"
                else []
            )
        rows.append(self.resume(uid))
        rows.append([b("🛠 Управление", "admin")] if common else [b("🎞 Мои файлы", "assets")])
        label = "Общий файл" if common else "Личный файл"
        note = (
            "🎞 Видеобаннер · до 10 сек. · без звука и обрезки"
            if kind == "banner"
            else "🎮 Нижнее видео · без звука"
        )
        return await send(f"✅ <b>{label} сохранён</b>\n{note}", keys(*rows, HOME))

    async def preview(self, uid, common, send):
        if common:
            self.guard(uid)
        else:
            self.asset_access(uid, "banner")
        fid = ("" if common else self.db.user(uid)["banner"]) or self.db.get("banner")
        if not fid:
            raise Notice("Сначала загрузите видеорекламу до 10 секунд.")
        await send("🎞 Готовлю предпросмотр без звука. Лимит не расходуется.", keys(HOME))
        async with self.encoding:
            with TemporaryDirectory() as tmp:
                src = Path(tmp) / "source.mp4"
                await self.tg.download(fid, src)
                out = await media.ad_preview(src, Path(tmp) / "preview.mp4")
                await self.tg.call(
                    "sendVideo",
                    chat_id=uid,
                    video="attach://ad",
                    files={"ad": out},
                    supports_streaming=True,
                    caption="🎬 Реклама в середине клипа · до 10 с · 🔇",
                )
        return await self.soft(
            uid,
            "Как выглядит вставка?",
            keys(
                self.resume(uid),
                [
                    b("🔄 Заменить", "a.banner" if common else "upload.banner"),
                    b("✅ Оставить", "admin" if common else "assets", "success"),
                ],
                HOME,
            ),
        )

    async def studio_page(self, uid, action, send):
        db = self.db
        if action.startswith("tips"):
            index = int(action.split(".")[-1]) % len(TIPS) if "." in action else 0
            return await send(
                f"💡 Идеи для клипов   ·   {index + 1}/{len(TIPS)}\n\n" + TIPS[index],
                keys(
                    [
                        b("‹ Назад", f"tips.{(index - 1) % len(TIPS)}"),
                        b("Дальше ›", f"tips.{index + 1}", "primary"),
                    ],
                    [b("🎛 В студию", "studio", "success")],
                    HOME,
                ),
            )
        if action == "history":
            rows = list(
                db.c.execute(
                    "SELECT id,created,plan,duration,status FROM jobs WHERE uid=? ORDER BY id DESC LIMIT 6",
                    (uid,),
                )
            )
            count = db.scalar("SELECT count(*) FROM jobs WHERE uid=? AND status='done'", uid)
            text = f"🍿 <b>Мои клипы</b>\n\nГотово за всё время — <b>{count * 2}</b>\n"
            if not rows:
                text += "\nЗдесь появятся последние шесть запросов. Начните со ссылки на YouTube."
            for r in rows:
                state = {
                    "queued": "🕐 в очереди",
                    "working": "✂️ монтаж",
                    "sending": "📤 отправка",
                    "done": "✅ готово",
                    "failed": "↩️ не списано",
                }[r["status"]]
                when = datetime.fromtimestamp(r["created"], self.cfg.zone).strftime("%d.%m %H:%M")
                text += f"\n№{r['id']}  ·  {when}  ·  {state}"
            return await send(
                text, keys([b("🔄 Обновить", "history"), b("✂️ Новая пара", "cut", "success")], HOME)
            )
        if action == "ping":
            t = time.perf_counter()
            db.scalar("SELECT 1")
            sql = round((time.perf_counter() - t) * 1000)
            cached = self.last_api_ms
            return await send(
                f"⚡ <b>Отклик сервиса</b>\n\nБаза данных — {sql} мс\nПоследний запрос меню к Telegram — {cached} мс\n\nЭто время работы сервера без ожидания пробуждения и доставки на телефон.",
                keys([b("🔄 Повторить", "ping", "primary")], HOME),
            )
        pref = db.studio(uid)
        seconds, mode = pref["seconds"], pref["mode"]
        if action.startswith("duration."):
            seconds = int(action.split(".")[-1])
        if action.startswith("mode."):
            mode = action.split(".")[-1]
        if action == "reset":
            seconds, mode = 0, "auto"
        if action != "studio":
            db.customize(uid, seconds, mode)
        length = seconds or db.n("clip")
        plan = db.plan(uid)[0]
        ad = 10 if plan != "free" else 0
        detail = {
            "auto": "Пики повторов, главы или субтитры, если они доступны. Иначе беру разные части записи.",
            "random": "Один случайный момент из каждой половины записи.",
            "ends": "Первые и последние секунды записи.",
        }[mode]
        note = (
            "Без рекламы"
            if not ad
            else "🔇 В середине до 10 секунд рекламы"
            + (" · 🎮 снизу видео" if plan == "max" else "")
        )

        def select(text, key, on):
            return b(("✓ " if on else "") + text, key, "success" if on else None)

        return await send(
            f"🎛 <b>Студия</b>   ·   {PLANS[plan]}\n\n"
            f"Два клипа до <b>{length + ad} с</b> каждый   ·   9∶16\n{note}\n\n"
            f"<b>{MODES[mode]}</b>\n{detail}\n\nВыберите длину исходного фрагмента и способ подбора. Настройки сохранятся.",
            keys(
                [select(f"{x} с", f"duration.{x}", x == length) for x in (10, 15, 20, 25)],
                [select(MODES[m], "mode." + m, m == mode) for m in ("auto", "random")],
                [select(MODES["ends"], "mode.ends", mode == "ends"), b("↺ Сбросить", "reset")],
                self.resume(uid),
                [b("✂️ Прислать ссылку", "cut", "primary")],
                HOME,
            ),
        )
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/telegram.py
import json
import re
from contextlib import ExitStack

import aiohttp

from .config import Notice

LIMIT = 20_000_000


class TelegramError(Exception):
    def __init__(self, code, method, retry=0):
        self.code, self.retry = code, retry
        super().__init__(f"Telegram {method} HTTP {code}")


def button(text, action, style=None):
    value = {"text": text, "url" if action.startswith("https://") else "callback_data": action}
    if style:
        value["style"] = style
    return value


def keys(*rows):
    return {"inline_keyboard": [list(r) for r in rows if r]}


class Telegram:
    def __init__(self, token, session):
        self.api = "https://api.telegram.org/bot" + token + "/"
        self.files = "https://api.telegram.org/file/bot" + token + "/"
        self.session = session

    async def call(self, method, files=None, **data):
        with ExitStack() as stack:
            opts = {"json": data}
            if files:
                form = aiohttp.FormData()
                for key, value in data.items():
                    form.add_field(
                        key,
                        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
                    )
                for name, path in files.items():
                    form.add_field(
                        name,
                        stack.enter_context(path.open("rb")),
                        filename=path.name,
                        content_type="video/mp4",
                    )
                opts = {"data": form}
            deadline = 100 if files else (40 if method == "getUpdates" else 9)
            try:
                async with self.session.post(
                    self.api + method,
                    **opts,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=deadline),
                ) as r:
                    result = await r.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                raise TelegramError(0, method) from e
        if not result.get("ok"):
            if method == "editMessageText" and "not modified" in result.get("description", ""):
                return None
            raise TelegramError(
                result.get("error_code", 0),
                method,
                result.get("parameters", {}).get("retry_after", 0),
            )
        return result["result"]

    async def say(self, chat, text, markup=None, edit=None, silent=False):
        data = {
            "chat_id": chat,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if markup:
            data["reply_markup"] = markup
        if edit:
            try:
                return await self.call("editMessageText", **data, message_id=edit)
            except TelegramError as e:
                if e.code != 400:
                    raise
        return await self.call("sendMessage", **data, disable_notification=silent)

    async def download(self, fid, path):
        file = await self.call("getFile", file_id=fid)
        remote = file["file_path"]
        if (
            file.get("file_size", 0) > LIMIT
            or ".." in remote
            or not re.fullmatch(r"[a-zA-Z0-9_./-]+", remote)
        ):
            raise Notice("Выберите файл меньше 20 МБ.")
        async with self.session.get(
            self.files + remote, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=30)
        ) as r:
            if r.status != 200:
                raise Notice("Telegram не отдал файл. Загрузите его ещё раз.")
            with path.open("wb") as stream:
                async for piece in r.content.iter_chunked(65536):
                    if stream.tell() + len(piece) > LIMIT:
                        raise Notice("Выберите файл меньше 20 МБ.")
                    stream.write(piece)
        return path

    async def album(self, uid, paths, starts, length, method):
        def stamp(t):
            return f"{t // 3600:d}:{(t // 60) % 60:02d}:{t % 60:02d}"

        media = [
            {
                "type": "video",
                "media": f"attach://clip{i}",
                "supports_streaming": True,
                "caption": f"🎬 {i + 1}/2  ·  {stamp(t)} – {stamp(t + length)}\nВыбор моментов — {method}",
            }
            for i, t in enumerate(starts)
        ]
        return await self.call(
            "sendMediaGroup",
            chat_id=uid,
            media=media,
            files={f"clip{i}": path for i, path in enumerate(paths)},
        )
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/uploads.py
"""Support MP4/MOV submitted directly in a private Telegram chat."""

import math
from array import array

from . import media, source
from .config import Notice


async def uploaded_parts(tg, file_id, target, folder, mode):
    path = folder / "telegram-source.mp4"
    await tg.download(file_id, path)
    try:
        meta = await media.probe(path)
        v = next(s for s in meta["streams"] if s["codec_type"] == "video")
        duration = float(v.get("duration") or meta["format"]["duration"])
        if (
            v["codec_name"] not in ("h264", "hevc", "vp9", "av1", "mpeg4")
            or v["height"] * v["width"] > 4200000
        ):
            raise ValueError()
    except (ValueError, TypeError, KeyError, StopIteration, RuntimeError, TimeoutError) as e:
        raise Notice(
            "Нужен MP4 или MOV. Попробуйте отправить видео с разрешением 720p и кодеком H.264."
        ) from e
    if not 24 <= duration <= 1800:
        raise Notice("Нужен исходник от 24 секунд до 30 минут. Пришлите подходящий отрывок.")
    has_audio = any(s["codec_type"] == "audio" for s in meta["streams"])
    data = {"duration": duration}
    if has_audio and mode == "auto":
        try:
            raw = await source.run(
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mov",
                "-threads",
                "1",
                "-i",
                path,
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "2000",
                "-t",
                str(duration),
                "-f",
                "s16le",
                "-",
                timeout=30,
            )
            pcm = array("h", raw)
            energy = [sum(map(abs, pcm[i : i + 2000])) for i in range(0, len(pcm), 2000)]
            top = max(energy, default=0)
            if top > 0:
                data["heatmap"] = [
                    {"start_time": i, "end_time": i + 1, "value": math.sqrt(val / top)}
                    for i, val in enumerate(energy)
                ]
        except (RuntimeError, TimeoutError, ValueError):
            pass
    starts, length, method = source.choose(data, target, mode)
    if method == "повторные просмотры":
        method = "активные моменты по звуку"
    pairs = [((path, t), (path if has_audio else None, t)) for t in starts]
    return pairs, starts, length, method
END_CLIPDUO
COPY <<'END_CLIPDUO' /app/clipduo/webhook.py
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
            if "callback_query" in update:
                update["_answered"] = True
            q.put_nowait(update)
        seen.append(key)
        if update.get("_answered") and "callback_query" in update:
            return web.json_response(
                {
                    "method": "answerCallbackQuery",
                    "callback_query_id": update["callback_query"]["id"],
                }
            )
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
    from .link import install

    install(app, bot)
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
END_CLIPDUO
RUN python -c "import clipduo.runtime, clipduo.postgres, clipduo.webhook"
COPY <<'END_CLIPDUO' /app/entrypoint.sh
#!/bin/sh
set -eu
if [ "$(id -u)" = 0 ]; then
    mkdir -p "$DATA_DIR"
    chown clip:clip "$DATA_DIR"
    exec gosu clip "$@"
fi
exec "$@"
END_CLIPDUO
ENTRYPOINT ["sh", "/app/entrypoint.sh"]
CMD ["python", "-m", "clipduo.runtime"]
