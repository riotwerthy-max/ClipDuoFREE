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
        CREATE TABLE IF NOT EXISTS posts(day TEXT PRIMARY KEY, sent INTEGER);
        """)
        with self.c:
            self.c.executemany(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT DO NOTHING",
                [(k, str(v[1])) for k, v in SETTINGS.items()],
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
        value = self.scalar("SELECT v FROM settings WHERE k=?", key)
        return fallback if value is None else value

    def n(self, key):
        if self.temporary and key in ("posts", "sales"):
            return 0
        return int(self.get(key))

    def set(self, key, value):
        if self.temporary and key in ("posts", "sales") and int(value):
            raise Notice("Нужна постоянная база. Задайте DATABASE_URL в Render.")
        if key in SETTINGS:
            _, _, lo, hi = SETTINGS[key]
            if not lo <= int(value) <= hi:
                raise Notice(f"Введите число от {lo} до {hi}.")
        self.run(
            "INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
            key,
            str(value),
        )

    def user(self, uid):
        return self.one("SELECT * FROM users WHERE uid=?", uid)

    def register(self, uid):
        self.run(
            "INSERT INTO users(uid,created) VALUES(?,?) ON CONFLICT DO NOTHING",
            uid,
            int(time.time()),
        )

    def change(self, uid, **fields):
        assert set(fields) <= {"state", "pending", "banner", "loop", "reminder"}
        keys = ", ".join(f"{key}=?" for key in fields)
        self.run(f"UPDATE users SET {keys} WHERE uid=?", *fields.values(), uid)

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
            users=self.scalar("SELECT count(*) FROM users"),
            creators=self.scalar("SELECT count(DISTINCT uid) FROM jobs WHERE status='done'"),
            buyers=self.scalar(
                "SELECT count(DISTINCT uid) FROM invoices WHERE charge IS NOT NULL AND refunded=0"
            ),
            clips=2 * self.scalar("SELECT count(*) FROM jobs WHERE status='done'"),
            today=2 * self.scalar("SELECT count(*) FROM jobs WHERE status='done' AND day=?", day),
            queue=self.scalar(f"SELECT count(*) FROM jobs WHERE status IN {ACTIVE}"),
            stars=self.scalar(
                "SELECT coalesce(sum(amount),0) FROM invoices WHERE charge IS NOT NULL AND refunded=0"
            ),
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
                raise Notice(
                    "Нужен баннер. В разделе «Материалы» загрузите картинку и повторите ссылку."
                )
            if plan == "max" and not loop:
                raise Notice("Загрузите нижнее видео в разделе «Материалы» и повторите ссылку.")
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
                    self.n("clip"),
                    self.n("ad"),
                    int(time.time()),
                    update_id,
                ),
            ).fetchone()["id"]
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
