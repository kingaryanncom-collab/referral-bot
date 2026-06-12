import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import settings
from db import Database
from handlers.start import router as start_router
from handlers.match import router as match_router
from handlers.profile import router as profile_router
from admin.panel import router as admin_router
from matchmaking import MatchmakingEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def main():
    bot = Bot(token=settings.BOT_TOKEN)
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)

    db = Database()
    await db.init()

    matchmaker = MatchmakingEngine(bot=bot, db=db)

    dp["db"] = db
    dp["matchmaker"] = matchmaker

    dp.include_router(start_router)
    dp.include_router(match_router)
    dp.include_router(profile_router)
    dp.include_router(admin_router)

    # Start background matchmaking loop
    asyncio.create_task(matchmaker.run_loop())

    logger.info("🤖 TABReferral Bot started!")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
