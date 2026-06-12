import aiosqlite
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from config import settings

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, db_path: str = None):
        self.db_path = db_path or settings.DB_PATH

    async def init(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript("""
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS users (
                    user_id     INTEGER PRIMARY KEY,
                    username    TEXT,
                    full_name   TEXT,
                    referral_link TEXT,
                    points      INTEGER DEFAULT 0,
                    total_matches INTEGER DEFAULT 0,
                    success_matches INTEGER DEFAULT 0,
                    fail_matches INTEGER DEFAULT 0,
                    is_blocked  INTEGER DEFAULT 0,
                    joined_at   TEXT,
                    last_match_request TEXT,
                    daily_matches INTEGER DEFAULT 0,
                    daily_reset TEXT,
                    first_match_done INTEGER DEFAULT 0,
                    channel_verified INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS queue (
                    user_id     INTEGER PRIMARY KEY,
                    entered_at  TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(user_id)
                );

                CREATE TABLE IF NOT EXISTS matches (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    user1_id    INTEGER NOT NULL,
                    user2_id    INTEGER NOT NULL,
                    user1_link  TEXT,
                    user2_link  TEXT,
                    user1_confirmed INTEGER DEFAULT 0,
                    user2_confirmed INTEGER DEFAULT 0,
                    user1_reported  INTEGER DEFAULT 0,
                    user2_reported  INTEGER DEFAULT 0,
                    status      TEXT DEFAULT 'pending',
                    created_at  TEXT NOT NULL,
                    completed_at TEXT,
                    FOREIGN KEY(user1_id) REFERENCES users(user_id),
                    FOREIGN KEY(user2_id) REFERENCES users(user_id)
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    reporter_id INTEGER NOT NULL,
                    reported_id INTEGER NOT NULL,
                    match_id    INTEGER,
                    reason      TEXT,
                    created_at  TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_matches_users ON matches(user1_id, user2_id);
                CREATE INDEX IF NOT EXISTS idx_matches_status ON matches(status);
            """)
            await db.commit()
        logger.info("✅ Database initialized")

    # ─── USER ───────────────────────────────────────────────────────────────

    async def get_user(self, user_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def upsert_user(self, user_id: int, username: str, full_name: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO users (user_id, username, full_name, joined_at, daily_reset)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    full_name = excluded.full_name
            """, (user_id, username, full_name, _now(), _now()))
            await db.commit()

    async def set_referral_link(self, user_id: int, link: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET referral_link = ? WHERE user_id = ?", (link, user_id)
            )
            await db.commit()

    async def block_user(self, user_id: int, blocked: bool = True):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET is_blocked = ? WHERE user_id = ?", (int(blocked), user_id)
            )
            await db.commit()

    async def add_points(self, user_id: int, points: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET points = points + ? WHERE user_id = ?", (points, user_id)
            )
            await db.commit()

    async def increment_match_stat(self, user_id: int, success: bool):
        col = "success_matches" if success else "fail_matches"
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE users SET total_matches = total_matches + 1, {col} = {col} + 1 WHERE user_id = ?",
                (user_id,)
            )
            await db.commit()

    async def mark_first_match_done(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET first_match_done = 1 WHERE user_id = ?", (user_id,)
            )
            await db.commit()

    async def set_channel_verified(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET channel_verified = 1 WHERE user_id = ?", (user_id,)
            )
            await db.commit()

    async def can_request_match(self, user_id: int) -> tuple[bool, str]:
        user = await self.get_user(user_id)
        if not user:
            return False, "ابتدا /start بزنید."
        if user["is_blocked"]:
            return False, "⛔ حساب شما مسدود شده است."
        if not user["referral_link"]:
            return False, "⚠️ ابتدا لینک رفرال خود را ثبت کنید."

        # Rate limit
        if user["last_match_request"]:
            last = datetime.fromisoformat(user["last_match_request"])
            elapsed = (datetime.utcnow() - last).total_seconds()
            if elapsed < settings.MIN_REQUEST_INTERVAL:
                wait = int(settings.MIN_REQUEST_INTERVAL - elapsed)
                return False, f"⏳ لطفاً {wait} ثانیه صبر کنید."

        # Daily limit
        daily_reset = datetime.fromisoformat(user["daily_reset"]) if user["daily_reset"] else datetime.utcnow()
        if (datetime.utcnow() - daily_reset).total_seconds() > 86400:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE users SET daily_matches = 0, daily_reset = ? WHERE user_id = ?",
                    (_now(), user_id)
                )
                await db.commit()
        elif user["daily_matches"] >= settings.MAX_DAILY_MATCHES:
            return False, f"🚫 به سقف روزانه {settings.MAX_DAILY_MATCHES} مچ رسیده‌اید."

        return True, ""

    async def update_last_request(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET last_match_request = ?, daily_matches = daily_matches + 1 WHERE user_id = ?",
                (_now(), user_id)
            )
            await db.commit()

    async def get_leaderboard(self, limit: int = 10) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT user_id, full_name, username, points, total_matches, success_matches
                FROM users WHERE is_blocked = 0
                ORDER BY points DESC LIMIT ?
            """, (limit,)) as cur:
                rows = await cur.fetchall()
                return [dict(r) for r in rows]

    async def get_all_users(self) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM users") as cur:
                return [dict(r) for r in await cur.fetchall()]

    # ─── QUEUE ──────────────────────────────────────────────────────────────

    async def add_to_queue(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO queue (user_id, entered_at) VALUES (?, ?)",
                (user_id, _now())
            )
            await db.commit()

    async def remove_from_queue(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM queue WHERE user_id = ?", (user_id,))
            await db.commit()

    async def is_in_queue(self, user_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT 1 FROM queue WHERE user_id = ?", (user_id,)) as cur:
                return await cur.fetchone() is not None

    async def get_queue(self) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT q.user_id, q.entered_at, u.referral_link, u.full_name
                FROM queue q JOIN users u ON q.user_id = u.user_id
                ORDER BY q.entered_at ASC
            """) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def cleanup_expired_queue(self, timeout_sec: int):
        cutoff = (datetime.utcnow() - timedelta(seconds=timeout_sec)).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT user_id FROM queue WHERE entered_at < ?", (cutoff,)
            ) as cur:
                expired = [r[0] for r in await cur.fetchall()]
            await db.execute("DELETE FROM queue WHERE entered_at < ?", (cutoff,))
            await db.commit()
        return expired

    # ─── MATCHES ────────────────────────────────────────────────────────────

    async def create_match(self, user1_id: int, user2_id: int,
                           user1_link: str, user2_link: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("""
                INSERT INTO matches (user1_id, user2_id, user1_link, user2_link, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (user1_id, user2_id, user1_link, user2_link, _now()))
            await db.commit()
            return cur.lastrowid

    async def get_match(self, match_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM matches WHERE id = ?", (match_id,)) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def get_active_match_for_user(self, user_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM matches
                WHERE (user1_id = ? OR user2_id = ?) AND status = 'pending'
                ORDER BY created_at DESC LIMIT 1
            """, (user_id, user_id)) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def confirm_match(self, match_id: int, user_id: int) -> Dict:
        match = await self.get_match(match_id)
        if not match:
            return match

        field = "user1_confirmed" if match["user1_id"] == user_id else "user2_confirmed"
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE matches SET {field} = 1 WHERE id = ?", (match_id,)
            )
            await db.commit()

        return await self.get_match(match_id)

    async def report_match(self, match_id: int, user_id: int, reason: str = ""):
        match = await self.get_match(match_id)
        if not match:
            return

        reporter_field = "user1_reported" if match["user1_id"] == user_id else "user2_reported"
        reported_id = match["user2_id"] if match["user1_id"] == user_id else match["user1_id"]

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE matches SET {reporter_field} = 1 WHERE id = ?", (match_id,)
            )
            await db.execute("""
                INSERT INTO reports (reporter_id, reported_id, match_id, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, reported_id, match_id, reason, _now()))
            await db.commit()

    async def finalize_match(self, match_id: int, status: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE matches SET status = ?, completed_at = ? WHERE id = ?",
                (status, _now(), match_id)
            )
            await db.commit()

    async def expire_match(self, match_id: int):
        await self.finalize_match(match_id, "expired")

    async def had_previous_match(self, user1_id: int, user2_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("""
                SELECT 1 FROM matches
                WHERE (user1_id = ? AND user2_id = ?) OR (user1_id = ? AND user2_id = ?)
                LIMIT 1
            """, (user1_id, user2_id, user2_id, user1_id)) as cur:
                return await cur.fetchone() is not None

    async def get_admin_stats(self) -> Dict:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM users") as cur:
                total_users = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM users WHERE is_blocked = 1") as cur:
                blocked = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM matches") as cur:
                total_matches = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM matches WHERE status = 'completed'") as cur:
                success = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM queue") as cur:
                in_queue = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM reports") as cur:
                reports = (await cur.fetchone())[0]
        return {
            "total_users": total_users,
            "blocked": blocked,
            "total_matches": total_matches,
            "success_matches": success,
            "in_queue": in_queue,
            "reports": reports,
        }


def _now() -> str:
    return datetime.utcnow().isoformat()
