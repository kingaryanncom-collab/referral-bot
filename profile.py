import logging
from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from config import settings
from db import Database

router = Router()
logger = logging.getLogger(__name__)


async def show_profile(message: Message, user_id: int, bot: Bot, db: Database):
    user = await db.get_user(user_id)
    if not user:
        await message.answer("کاربر یافت نشد. /start بزنید.")
        return

    level_info = settings.get_level(user["points"] or 0)
    level_num = level_info.get("level", 1)
    # Next level threshold
    next_lvl_pts = None
    if level_num < max(settings.LEVELS.keys()):
        next_lvl_pts = settings.LEVELS[level_num + 1]["min_points"]

    link_display = f"<code>{user['referral_link']}</code>" if user.get("referral_link") else "❌ ثبت نشده"
    in_queue = await db.is_in_queue(user_id)
    active_match = await db.get_active_match_for_user(user_id)

    progress = ""
    if next_lvl_pts is not None:
        needed = next_lvl_pts - (user["points"] or 0)
        progress = f"\n📈 تا سطح بعدی: <b>{needed} امتیاز</b>"

    status = ""
    if in_queue:
        status = "\n🔄 <b>در صف انتظار</b>"
    elif active_match:
        status = f"\n🎯 <b>در مچ فعال #{active_match['id']}</b>"

    text = (
        f"👤 <b>پروفایل شما</b>\n\n"
        f"📛 نام: <b>{user['full_name']}</b>\n"
        f"🆔 آیدی: <code>{user_id}</code>\n"
        f"🏅 سطح: {level_info['name']}\n"
        f"⭐ امتیاز: <b>{user['points'] or 0}</b>{progress}\n\n"
        f"📊 <b>آمار مچ:</b>\n"
        f"  • کل مچ‌ها: {user['total_matches'] or 0}\n"
        f"  • موفق: ✅ {user['success_matches'] or 0}\n"
        f"  • ناموفق: ❌ {user['fail_matches'] or 0}\n\n"
        f"🔗 لینک رفرال: {link_display}"
        f"{status}"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("profile"))
async def cmd_profile(message: Message, db: Database):
    await show_profile(message, message.from_user.id, message.bot, db)


@router.message(Command("leaderboard"))
async def cmd_leaderboard(message: Message, db: Database):
    rows = await db.get_leaderboard(10)
    if not rows:
        await message.answer("هنوز هیچ امتیازی ثبت نشده.")
        return

    text = "🏆 <b>برترین کاربران</b>\n\n"
    medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
    for i, row in enumerate(rows):
        name = row["full_name"] or row.get("username") or "کاربر"
        rate = 0
        if row["total_matches"]:
            rate = int(row["success_matches"] / row["total_matches"] * 100)
        text += f"{medals[i]} {i+1}. <b>{name}</b> — {row['points']} امتیاز | نرخ موفقیت {rate}%\n"

    await message.answer(text, parse_mode="HTML")
