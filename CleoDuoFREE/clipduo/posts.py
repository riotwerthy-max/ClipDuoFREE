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
    "🎧 Хотите вставить рекламу? На Pro и Max я поставлю ролик на паузу и покажу баннер целиком. В эту секунду будет тихо.",
    "💡 Для первого клипа попробуйте выпуск с главами. Они помогают найти начало новой темы.",
    "🎮 На Max можно добавить второе видео вниз. Его звук выключен, поэтому голос ведущего останется слышен.",
    "🎬 У двух клипов разные таймкоды. Сравните их первые три секунды и решите, какой опубликовать первым.",
    "🖼 Для баннера удобно использовать вертикальную картинку 9∶16. Горизонтальные баннеры тоже помещаются целиком.",
    "📎 Можно отправлять и короткие ссылки youtu.be. Один запрос даёт сразу два файла.",
    "📊 Когда у видео есть карта повторных просмотров, я ищу на ней отдельные пики интереса.",
    "🎨 Чтобы сменить оформление следующей пары, откройте «Материалы» и загрузите новую картинку.",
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
