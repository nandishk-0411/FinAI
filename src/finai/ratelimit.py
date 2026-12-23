"""Shared rate limiting backed by the application database (ADR: no extra paid service).

Counters live in `rate_limits`, so every serverless instance sees the same numbers. Each hit is one
atomic upsert (`INSERT .. ON CONFLICT DO UPDATE .. RETURNING`), so concurrent instances can never
both take the last slot. The decision uses a sliding-window estimate (this window plus the unexpired
share of the previous one), so a burst across a window boundary gets no fresh budget. Keys are
HMACs of the identifier, so no raw IP address or email is stored.

Failure policy: if the shared counter is unavailable, the limiter does not fail open to unlimited
and does not take the site down. It falls back to a per-instance in-memory limit with the same
numbers (weaker, because instances count separately) and logs the failure without its detail.
"""

import hashlib
import hmac
import logging
import math
import random
import time
from typing import NamedTuple

from finai.auth.security import Throttle

log = logging.getLogger("finai.ratelimit")

# bucket -> (hits allowed, window seconds). Sign-in budgets are per client address; the refresh
# budget is separate and larger so many people behind one office address are not locked out.
LIMITS: dict[str, tuple[int, int]] = {
    "ceiling": (600, 60),  # every limited call, per address: the abuse backstop
    "signin": (60, 60),  # register, sign-in, OTP, Google start and callback, per address
    "refresh_ip": (120, 60),  # session refresh, per address
    "refresh_session": (
        20,
        60,
    ),  # session refresh, per refresh cookie (fairness, not a bypass guard)
    "user_write": (30, 60),  # uploads, analysis, chat posts, per signed-in user
    "user_ai": (10, 60),  # questions and reports a model may write, per signed-in user
    "user_originals": (60, 60),  # original-document views, per signed-in user
}
CLEANUP_CHANCE = 0.02


class Verdict(NamedTuple):
    allowed: bool
    retry_after: int  # seconds until the window ends
    hits: int


class SharedLimiter:
    def __init__(self, db, secret: str):
        self.db, self._secret = db, secret.encode()
        self._local: dict[tuple[str, int, int], Throttle] = {}

    def _key(self, ident: str) -> str:
        return hmac.new(self._secret, ident.encode(), hashlib.sha256).hexdigest()[:32]

    def hit(self, bucket: str, ident: str, limit: int, window_s: int) -> Verdict:
        key = self._key(ident)
        try:
            cur, prev, elapsed = self._shared_hit(bucket, key, window_s)
        except Exception as e:  # never log the message: it can carry connection details
            log.error(
                "shared rate limit unavailable (%s); using the per-instance limit", type(e).__name__
            )
            return self._local_hit(bucket, key, limit, window_s)
        if random.random() < CLEANUP_CHANCE:
            self.cleanup()
        # Sliding-window estimate: this window plus the unexpired share of the previous one, so a
        # burst straddling a window boundary cannot get a fresh budget.
        effective = cur + prev * max(0.0, 1.0 - elapsed / window_s)
        retry = max(1, math.ceil(window_s - elapsed))
        return Verdict(effective <= limit, retry, math.ceil(effective))

    def _shared_hit(self, bucket: str, key: str, window_s: int) -> tuple[int, int, float]:
        """One atomic upsert for the current window, then a read of the previous window's total
        (a closed window no longer changes). Returns (hits now, hits before, seconds into window).
        """
        if self.db.is_pg:
            rows = self.db.run(
                "WITH t AS (SELECT extract(epoch FROM now())::float8 AS now) "
                "INSERT INTO rate_limits(bucket,key,window_start,hits,expires_at) "
                "SELECT ?, ?, floor(t.now / ?)::bigint * ?::bigint, 1, "
                "floor(t.now / ?)::bigint * ?::bigint + ?::bigint * 2 FROM t "
                "ON CONFLICT (bucket,key,window_start) DO UPDATE SET hits = rate_limits.hits + 1 "
                "RETURNING hits, window_start, extract(epoch FROM now())::float8 AS now",
                (bucket, key, window_s, window_s, window_s, window_s, window_s),
            )
        else:
            now = time.time()
            start = int(now // window_s * window_s)
            rows = self.db.run(
                "INSERT INTO rate_limits(bucket,key,window_start,hits,expires_at) "
                "VALUES(?,?,?,1,?) "
                "ON CONFLICT(bucket,key,window_start) DO UPDATE SET hits = hits + 1 "
                "RETURNING hits, window_start, ? AS now",
                (bucket, key, start, start + window_s * 2, now),
            )
        cur, start, now_s = (
            int(rows[0]["hits"]),
            int(rows[0]["window_start"]),
            float(rows[0]["now"]),
        )
        prev_rows = self.db.run(
            "SELECT hits FROM rate_limits WHERE bucket=? AND key=? AND window_start=?",
            (bucket, key, start - window_s),
        )
        return cur, int(prev_rows[0]["hits"]) if prev_rows else 0, now_s - start

    def _local_hit(self, bucket: str, key: str, limit: int, window_s: int) -> Verdict:
        t = self._local.setdefault((bucket, limit, window_s), Throttle(limit, window_s))
        blocked = t.blocked(key)
        if not blocked:
            t.hit(key)
        return Verdict(not blocked, window_s if blocked else 1, limit if blocked else 0)

    def cleanup(self) -> int:
        """Delete expired counters. Called opportunistically; also safe to run from pg_cron."""
        try:
            if self.db.is_pg:
                rows = self.db.run(
                    "WITH d AS (DELETE FROM rate_limits "
                    "WHERE expires_at < extract(epoch FROM now())::bigint RETURNING 1) "
                    "SELECT count(*) AS n FROM d"
                )
                return int(rows[0]["n"])
            self.db.run("DELETE FROM rate_limits WHERE expires_at < ?", (int(time.time()),))
        except Exception as e:
            log.error("rate limit cleanup failed (%s)", type(e).__name__)
        return 0
