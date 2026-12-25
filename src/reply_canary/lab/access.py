"""One local SQLite writer. No network operation spans a transaction."""

import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from ..billing import Halt

DDL = """
CREATE TABLE IF NOT EXISTS keys(
 id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL,
 revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS runs(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES keys(id), ticket TEXT NOT NULL,
 day INTEGER NOT NULL, state TEXT NOT NULL, charged INTEGER NOT NULL DEFAULT 1,
 reason TEXT, UNIQUE(owner,ticket));
CREATE UNIQUE INDEX IF NOT EXISTS active ON runs(owner) WHERE state='active';
CREATE TABLE IF NOT EXISTS attempts(
 run TEXT NOT NULL REFERENCES runs(id), slot INTEGER NOT NULL, arm TEXT NOT NULL,
 state TEXT NOT NULL, reserved INTEGER NOT NULL, bound INTEGER NOT NULL, cost INTEGER,
 prompt INTEGER, completion INTEGER, cached INTEGER, ms INTEGER, error TEXT,
 PRIMARY KEY(run,slot,arm),CHECK(reserved>0 AND bound>=0));
CREATE TABLE IF NOT EXISTS throttle(bucket TEXT PRIMARY KEY, first_seen INTEGER, failures INTEGER);
CREATE TABLE IF NOT EXISTS breakers(reason TEXT PRIMARY KEY);
CREATE INDEX IF NOT EXISTS daily ON runs(day,owner);
"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Refused(Exception):
    def __init__(self, reason, status=409):
        self.reason, self.status = reason, status
        super().__init__(reason)


class Store:
    def __init__(self, path, day_limit=0, daily_usd=0, clock=time.time, active_limit=2):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.day_limit, self.budget, self.clock, self.limit = (
            day_limit,
            daily_usd,
            clock,
            active_limit,
        )
        with self.db() as c:
            c.executescript(DDL)

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=2, isolation_level=None)
        try:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def create(self):
        secret = "rc_" + secrets.token_urlsafe(32)
        kid = secrets.token_hex(8)
        with self.db() as c:
            c.execute(
                "INSERT INTO keys(id,digest,expires) VALUES (?,?,?)",
                (kid, digest(secret), int(self.clock()) + 30 * 86400),
            )
        return secret

    def keys(self):
        with self.db() as c:
            return [
                dict(row)
                for row in c.execute("SELECT id,expires,revoked FROM keys ORDER BY expires,id")
            ]

    def change(self, kid, days=None):
        with self.db() as c:
            if days is None:
                cur = c.execute("UPDATE keys SET revoked=1 WHERE id=?", (kid,))
            else:
                if not 1 <= days <= 3650:
                    raise ValueError("invalid extension")
                cur = c.execute(
                    "UPDATE keys SET expires=max(expires,?)+? WHERE id=? AND revoked=0",
                    (int(self.clock()), days * 86400, kid),
                )
            if cur.rowcount != 1:
                raise Refused("key_unavailable", 404)

    def verify(self, token, origin):
        now = int(self.clock())
        buckets = [("all", 120), (digest("client:" + origin), 10)]
        if len(token) > 120:
            token = ""
        with self.db() as c:
            c.execute("DELETE FROM throttle WHERE first_seen<=?", (now - 900,))
            # A valid key always wins. Otherwise anyone could lock every visitor out by guessing.
            row = c.execute(
                "SELECT id FROM keys WHERE digest=? AND expires>? AND revoked=0",
                (digest(token), now),
            ).fetchone()
            if row:
                return row[0]
            for k, limit in buckets:
                trial = c.execute("SELECT failures FROM throttle WHERE bucket=?", (k,)).fetchone()
                if trial and trial[0] >= limit:
                    raise Refused("slow_down", 429)
            for k, _ in buckets:
                c.execute(
                    "INSERT INTO throttle VALUES (?,?,1) ON CONFLICT(bucket) DO UPDATE SET failures=failures+1",
                    (k, now),
                )
        raise Refused("invalid_key", 401)

    def daily(self, c, day):
        return c.execute(
            "SELECT coalesce(sum(bound),0) FROM attempts t JOIN runs r ON r.id=t.run WHERE r.day=?",
            (day,),
        ).fetchone()[0]

    def access(self, kid):
        day = int(self.clock()) // 86400
        with self.db() as c:
            used = c.execute(
                "SELECT coalesce(sum(charged),0) FROM runs WHERE day=? AND owner=?", (day, kid)
            ).fetchone()[0]
            return {"remaining": max(0, 10 - used), "per_day": 10}

    def admit(self, kid, ticket, minimum):
        now = int(self.clock())
        day = now // 86400
        rid = secrets.token_hex(16)
        with self.db() as c:
            previous = c.execute(
                "SELECT state FROM runs WHERE owner=? AND ticket=?", (kid, ticket)
            ).fetchone()
            if previous:
                raise Refused("duplicate_" + previous[0])
            if not self.allowed(c, kid, now):
                raise Refused("invalid_key", 401)
            if c.execute("SELECT 1 FROM runs WHERE owner=? AND state='active'", (kid,)).fetchone():
                raise Refused("busy")
            issued, local = c.execute(
                "SELECT count(*),coalesce(sum(owner=?),0) FROM runs WHERE day=? AND charged=1",
                (kid, day),
            ).fetchone()
            if local >= 10 or issued >= self.day_limit:
                raise Refused("daily_quota", 429)
            if (
                c.execute("SELECT count(*) FROM runs WHERE state='active'").fetchone()[0]
                >= self.limit
            ):
                raise Refused("server_busy", 429)
            if (
                minimum + self.daily(c, day) > self.budget
                or c.execute("SELECT 1 FROM breakers").fetchone()
            ):
                raise Refused("daily_budget", 429)
            c.execute(
                "INSERT INTO runs(id,owner,ticket,day,state) VALUES (?,?,?,?,'active')",
                (rid, kid, ticket, day),
            )
        return Receipt(self, rid, kid, day)

    def allowed(self, c, kid, now):
        return bool(
            c.execute(
                "SELECT 1 FROM keys WHERE id=? AND revoked=0 AND expires>?", (kid, now)
            ).fetchone()
        )

    def recover(self):
        # A single worker owns this volume. Only its startup path may reconcile a crash.
        with self.db() as c:
            for r in list(c.execute("SELECT id FROM runs WHERE state='active'")):
                self._end(c, r[0], "technical", True)

    def _end(self, c, rid, reason, refund):
        c.execute(
            "UPDATE attempts SET state='released',bound=0 WHERE run=? AND state='held'", (rid,)
        )
        c.execute("UPDATE attempts SET state='uncertain' WHERE run=? AND state='sent'", (rid,))
        total = c.execute(
            "SELECT count(*) FROM attempts WHERE run=? AND state!='released'", (rid,)
        ).fetchone()[0]
        c.execute(
            "UPDATE runs SET state='closed',reason=?,charged=? WHERE id=? AND state='active'",
            (reason, int(not refund and total > 0), rid),
        )

    def daily_amount(self):
        with self.db() as c:
            return self.daily(c, int(self.clock()) // 86400)


class Receipt:
    def __init__(self, store, rid, kid, day):
        self.store, self.id, self.owner, self.day = store, rid, kid, day
        self.abort = False
        self.sent_b = set()
        self.prices = {}

    def check(self, c):
        if self.abort:
            raise Halt("cancelled")
        now = int(self.store.clock())
        if now // 86400 != self.day:
            raise Halt("midnight")
        if not self.store.allowed(c, self.owner, now):
            raise Halt("revoked")
        if not c.execute("SELECT 1 FROM runs WHERE id=? AND state='active'", (self.id,)).fetchone():
            raise Halt("closed")
        if c.execute("SELECT 1 FROM breakers").fetchone():
            raise Halt("budget")

    def reserve(self, entries):
        with self.store.db() as c:
            self.check(c)
            if self.store.daily(c, self.day) + sum(entries.values()) > self.store.budget:
                raise Halt("budget")
            c.executemany(
                "INSERT INTO attempts(run,slot,arm,state,reserved,bound) VALUES(?,?,?,'held',?,?)",
                [(self.id, i, arm, n, n) for (i, arm), n in entries.items()],
            )

    def start(self, k):
        with self.store.db() as c:
            self.check(c)
            if (
                c.execute(
                    "UPDATE attempts SET state='sent' WHERE run=? AND slot=? AND arm=? AND state='held'",
                    (self.id, *k),
                ).rowcount
                != 1
            ):
                raise Halt("duplicate")
        if k[1] == "B":
            self.sent_b.add(k[0])

    def finish(self, k, usage, cost, elapsed, error):
        price = self.prices[k]
        amount = cost if cost is not None else price.upper(usage) if usage else None
        with self.store.db() as c:
            if (
                c.execute(
                    """UPDATE attempts SET state=?,bound=coalesce(?,reserved),cost=?,prompt=?,completion=?,
                        cached=?,ms=?,error=? WHERE run=? AND slot=? AND arm=? AND state='sent'""",
                    (
                        "unknown" if cost is None else "priced",
                        amount,
                        cost,
                        usage.prompt if usage else None,
                        usage.completion if usage else None,
                        usage.cached if usage else None,
                        elapsed,
                        error,
                        self.id,
                        *k,
                    ),
                ).rowcount
                != 1
            ):
                raise Halt("duplicate")
            if usage and (
                usage.prompt > price.input_bound or usage.completion > price.output_limit
            ):
                c.execute("INSERT OR IGNORE INTO breakers VALUES ('exceeded')")

    def end(self, reason, refund):
        with self.store.db() as c:
            self.store._end(c, self.id, reason, refund)


def admin():
    import argparse
    import json
    import os

    parser = argparse.ArgumentParser(prog="reply-canary-admin")
    subs = parser.add_subparsers(dest="op", required=True)
    for name in ("create-key", "list-keys", "revoke-key", "extend-key", "spending"):
        sub = subs.add_parser(name)
        if name in ("extend-key", "revoke-key"):
            sub.add_argument("id")
        if name == "extend-key":
            sub.add_argument("--days", type=int, required=True)
    args = parser.parse_args()
    store = Store(os.getenv("DEMO_DATABASE", "private/demo.sqlite"))
    if args.op == "create-key":
        print(os.getenv("DEMO_ORIGIN", "") + "/#/?key=" + store.create())
    elif args.op == "list-keys":
        print(json.dumps(store.keys()))
    elif args.op == "spending":
        print(json.dumps({"held_and_known_nano_usd": store.daily_amount()}))
    else:
        try:
            store.change(args.id, getattr(args, "days", None))
        except (ValueError, Refused):
            raise SystemExit("Key unavailable or invalid duration") from None


if __name__ == "__main__":
    admin()
