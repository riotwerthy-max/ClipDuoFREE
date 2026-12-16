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
from .telegram import LIMIT, TelegramError, keys
from .telegram import button as b

HOME = [b("🏠 Меню", "home")]
SUPPORT = (
    "По вопросам оплаты и возврата пишите {support}. Укажите свой ID, дату и сумму. "
    "Не отправляйте пароли или коды. Поддержка Telegram не обрабатывает покупки этого бота."
)


class Bot(Admin):
    def __init__(self, cfg, db, tg, session):
        self.cfg, self.db, self.tg, self.session = cfg, db, tg, session
        self.name, self.me = "", 0
        self.warn_after = {}
        self.stickers = []
        self.channel_env = bool(cfg.channel)
        if not cfg.channel and db.get("channel"):
            cfg.channel = db.get("channel")
            cfg.invite = "https://t.me/" + cfg.channel[1:]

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
        left = max(0, self.db.n(plan) - self.db.used(uid, self.day()))
        text = (
            "🎬 <b>ClipDuo</b>   ·   Два клипа по одной ссылке\n\n"
            "Отправьте ссылку на YouTube. Я выберу два разных момента и соберу вертикальные видео. "
            "На бесплатном сервере монтаж может занять несколько минут.\n\n"
            f"{PLANS[plan]}   ·   Сегодня осталось запросов — <b>{left}</b>"
        )
        if not self.cfg.channel:
            text += (
                "\n\nСначала откройте «Управление» и подключите канал."
                if uid == self.cfg.admin
                else "\n\n⏳ Владелец заканчивает настройку."
            )
        return text, keys(
            [b("✂️ Сделать нарезку", "cut", "success")],
            [b("⭐ Тарифы", "plans", "primary"), b("👤 Профиль", "profile")],
            [b("🎨 Материалы", "assets"), b("💬 Помощь", "help")],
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
            "Другой тариф можно купить после истечения текущего. Для Pro нужен баннер, для Max ещё и нижний ролик. "
            "Если общих материалов нет, загрузите свои. "
            "При недоступности услуги обратитесь за возвратом к владельцу.\n\n"
            + SUPPORT.format(support=self.cfg.support)
        )

    async def upload(self, uid, kind, message, common=False):
        if common:
            self.guard(uid)
        else:
            self.asset_access(uid, kind)
        file = message.get("document") or message.get("video") or (message.get("photo") or [{}])[-1]
        if not file.get("file_id") or file.get("file_size", 0) > LIMIT:
            raise Notice("Пришлите файл размером до 20 МБ.")
        fid = file["file_id"]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / ("loop.mp4" if kind == "loop" else "image")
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
                keys(HOME),
            )
        jid = self.db.reserve(uid, self.day(), vid, update_id)
        if jid:
            position = self.db.scalar(
                "SELECT count(*) FROM jobs WHERE id<? AND status IN ('queued','working','sending')",
                jid,
            )
            note = f"Впереди запросов — {position}." if position else "Начинаю подбор моментов."
            result = await self.soft(uid, f"🎬 <b>Пара №{jid}</b>\n{note}")
            if result:
                self.db.run("UPDATE jobs SET msg=? WHERE id=?", result["message_id"], jid)

    async def page(self, uid, action, send, update_id):
        db = self.db
        db.change(uid, state="")
        if action.startswith("a.") or action == "admin":
            return await self.admin_page(uid, action, send)
        if action in ("start", "home"):
            if action == "start":
                await self.sticker(uid, True)
            return await send(*self.home(uid))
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
                    [b("⭐ Выбрать тариф", "plans", "primary"), b("🎨 Материалы", "assets")],
                    HOME,
                ),
            )
        if action in ("cut", "check"):
            vid = db.user(uid)["pending"] if action == "check" else ""
            return await self.request(uid, vid, update_id, send)
        if action in ("help", "support", "paysupport"):
            return await send(
                "💬 <b>Как получить клипы</b>\n\n"
                "1. Подпишитесь на канал.\n2. Для платных режимов проверьте раздел «Материалы».\n"
                "3. Пришлите ссылку на YouTube. Я отправлю оба MP4 одним альбомом.\n\n"
                "Если YouTube закрыл доступ, попробуйте другое публичное видео. "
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
                f"В центре каждого клипа на {db.n('ad')} сек. остаётся только баннер без звука.\n\n"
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
                "Пришлите горизонтальное или вертикальное фото, JPG или PNG. Для точной передачи "
                "отправьте картинку файлом. Я впишу её целиком."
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
                f"🎨 <b>Материалы</b>\n\nБаннер — {label('banner')}\n"
                f"Нижнее видео — {label('loop')}\n\nЛичные файлы заменяют общие только для вас. "
                "Во время баннера оба видео на паузе.",
                keys(
                    [b("🖼 Загрузить баннер · Pro и Max", "upload.banner", "primary")],
                    [b("🎮 Загрузить залипалку · Max", "upload.loop")],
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
        if callback:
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
            return await self.tg.say(uid, body, markup, msg["message_id"] if callback else None)

        try:
            if callback or text.startswith("/"):
                action = (
                    callback.get("data") if callback else text.split()[0].split("@")[0][1:].lower()
                )
                # Administrative callback names are never accepted as typed commands.
                if not callback and action not in (
                    "start",
                    "profile",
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
                return await send(
                    "✅ Файл принят. Можно прислать ссылку.",
                    keys([b("🎨 Материалы", "assets")], HOME),
                )
            vid = video_id(text)
            if not vid:
                raise Notice(
                    "Нужна одна ссылка на ролик YouTube. Например, https://youtu.be/aqz-KE-bpKQ"
                )
            await self.request(uid, vid, update["update_id"], send)
        except Notice as e:
            await self.soft(
                uid, str(e), keys([b("🎨 Материалы", "assets"), b("⭐ Тарифы", "plans")], HOME)
            )
