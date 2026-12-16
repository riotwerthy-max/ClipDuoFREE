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
    "ad": ("🖼 Вставка, сек.", 3, 1, 10),
    "hour": ("🕐 Час поста", 12, 0, 23),
    "posts": ("📢 Посты в канал", 1, 0, 1),
    "sales": ("⭐ Продажи", 0, 0, 1),
    "pause": ("⏸ Пауза приёма ссылок", 0, 0, 1),
    "stickers": ("🎉 Стикеры", 1, 0, 1),
}


class Notice(Exception):
    """Текст, который можно безопасно показать в чате."""
