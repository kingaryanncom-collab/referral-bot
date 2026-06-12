import os
from dataclasses import dataclass


@dataclass
class Settings:
    BOT_TOKEN: str = os.getenv("BOT_TOKEN", "8634763371:AAGl3wtFehPe1HWtOWCNsENI7SwuPrDoOHY")
    ADMIN_IDS: list = None
    DB_PATH: str = os.getenv("DB_PATH", "bot.db")

    # Channel for mandatory subscription (enforced after first match)
    CHANNEL_ID: str = "@Referral_channel7"
    CHANNEL_LINK: str = "https://t.me/Referral_channel7"

    # Matchmaking settings
    MATCH_TIMEOUT_SECONDS: int = 300       # 5 min to confirm match
    QUEUE_TIMEOUT_SECONDS: int = 600       # 10 min max wait in queue
    MIN_REQUEST_INTERVAL: int = 30         # seconds between match requests
    MAX_DAILY_MATCHES: int = 20            # anti-spam limit

    # Points system
    POINTS_PER_MATCH: int = 10
    POINTS_BONUS_QUICK: int = 5           # bonus if confirmed within 60s

    # Levels
    LEVELS: dict = None

    def __post_init__(self):
        if self.ADMIN_IDS is None:
            raw = os.getenv("ADMIN_IDS", "")
            self.ADMIN_IDS = [int(x) for x in raw.split(",") if x.strip().isdigit()]

        if self.LEVELS is None:
            self.LEVELS = {
                1: {"name": "🥉 مبتدی", "min_points": 0},
                2: {"name": "🥈 متوسط", "min_points": 50},
                3: {"name": "🥇 پیشرفته", "min_points": 150},
                4: {"name": "💎 حرفه‌ای", "min_points": 350},
                5: {"name": "👑 افسانه‌ای", "min_points": 700},
            }

    def get_level(self, points: int) -> dict:
        current = self.LEVELS[1]
        for lvl in sorted(self.LEVELS.keys(), reverse=True):
            if points >= self.LEVELS[lvl]["min_points"]:
                current = self.LEVELS[lvl]
                current["level"] = lvl
                break
        return current


settings = Settings()
