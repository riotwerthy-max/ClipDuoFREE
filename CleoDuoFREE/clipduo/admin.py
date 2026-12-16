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
        if action == "admin":
            s = db.stats(self.day())
            return await send(
                f"🛠 <b>Управление ClipDuo</b>\n\n"
                f"Пользователей — {s['users']}   ·   С клипами — {s['creators']}\n"
                f"Покупателей — {s['buyers']}   ·   Оплат — {s['stars']} ⭐\n"
                f"Клипов за сутки — {s['today']}   ·   Всего — {s['clips']}\n"
                f"В работе и очереди — {s['queue']}\n\n"
                f"Продажи {'открыты' if db.n('sales') else 'закрыты'}   ·   "
                f"Посты {'включены' if db.n('posts') else 'выключены'}",
                keys(
                    [b("🎁 Дать тариф", "a.gift", "success"), b("👤 Найти по ID", "a.lookup")],
                    [b("📢 Подключить канал", "a.channel"), b("🧪 Тест YouTube", "a.test")],
                    [b("⚙️ Настроить бота", "a.config", "primary")],
                    [b("🖼 Общий баннер", "a.banner"), b("🎮 Нижнее видео", "a.loop")],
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
                "banner": "картинку JPG или PNG без сжатия, до 20 МБ",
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
            report, _ = await diagnose(self.session, vid)
            return await send(report, keys(BACK))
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
        return await send("✅ Сохранено.", keys(BACK))
