import logging
from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import settings
from db import Database
from matchmaking import MatchmakingEngine

router = Router()
logger = logging.getLogger(__name__)


async def check_channel_membership(bot: Bot, user_id: int) -> bool:
    """Check if user is member of required channel."""
    try:
        member = await bot.get_chat_member(settings.CHANNEL_ID, user_id)
        return member.status not in ("left", "kicked", "banned")
    except Exception as e:
        logger.warning(f"Channel check failed for {user_id}: {e}")
        return False


def channel_check_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 عضویت در کانال", url=settings.CHANNEL_LINK)],
        [InlineKeyboardButton(text="✅ تایید عضویت", callback_data="verify_channel")],
    ])


@router.message(Command("match"))
async def cmd_match(message: Message, db: Database, matchmaker: MatchmakingEngine):
    user_id = message.from_user.id
    user = await db.get_user(user_id)

    if not user:
        await message.answer("ابتدا /start بزنید.")
        return

    # Check if already in an active match
    active = await db.get_active_match_for_user(user_id)
    if active:
        await message.answer(
            f"⚠️ شما در حال حاضر در مچ <code>#{active['id']}</code> هستید.\n"
            "لطفاً ابتدا آن را تایید یا گزارش کنید.",
            parse_mode="HTML"
        )
        return

    # Check if already in queue
    if await db.is_in_queue(user_id):
        await message.answer(
            "⏳ شما قبلاً در صف هستید.\n"
            "برای لغو: /cancel"
        )
        return

    # Check channel membership (only after first match done)
    if user.get("first_match_done") and not user.get("channel_verified"):
        is_member = await check_channel_membership(message.bot, user_id)
        if is_member:
            await db.set_channel_verified(user_id)
        else:
            await message.answer(
                "📢 <b>عضویت اجباری</b>\n\n"
                "برای ادامه استفاده از ربات، ابتدا در کانال ما عضو شوید:",
                parse_mode="HTML",
                reply_markup=channel_check_kb()
            )
            return

    # Validate can request
    can, reason = await db.can_request_match(user_id)
    if not can:
        await message.answer(f"⛔ {reason}")
        return

    await db.add_to_queue(user_id)
    await message.answer(
        "🔄 <b>وارد صف شدید!</b>\n\n"
        "در حال پیدا کردن طرف مقابل...\n"
        f"⏳ حداکثر زمان انتظار: {settings.QUEUE_TIMEOUT_SECONDS // 60} دقیقه\n\n"
        "برای لغو: /cancel",
        parse_mode="HTML"
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, db: Database):
    user_id = message.from_user.id

    if await db.is_in_queue(user_id):
        await db.remove_from_queue(user_id)
        await message.answer("✅ از صف خارج شدید.")
    else:
        await message.answer("شما در صف نیستید.")


@router.callback_query(F.data == "verify_channel")
async def cb_verify_channel(cb: CallbackQuery, db: Database):
    user_id = cb.from_user.id
    is_member = await check_channel_membership(cb.bot, user_id)

    if is_member:
        await db.set_channel_verified(user_id)
        await cb.message.edit_text(
            "✅ عضویت تایید شد! حالا می‌توانید از /match استفاده کنید."
        )
    else:
        await cb.answer("❌ هنوز عضو کانال نشده‌اید!", show_alert=True)


@router.callback_query(F.data.startswith("confirm:"))
async def cb_confirm(cb: CallbackQuery, db: Database, matchmaker: MatchmakingEngine):
    match_id = int(cb.data.split(":")[1])
    user_id = cb.from_user.id

    match = await db.get_match(match_id)
    if not match:
        await cb.answer("❌ مچ یافت نشد.", show_alert=True)
        return

    if user_id not in (match["user1_id"], match["user2_id"]):
        await cb.answer("⛔ شما عضو این مچ نیستید.", show_alert=True)
        return

    result = await matchmaker.handle_confirm(match_id, user_id)
    await cb.answer(result, show_alert=True)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


@router.callback_query(F.data.startswith("report:"))
async def cb_report(cb: CallbackQuery, db: Database, matchmaker: MatchmakingEngine):
    match_id = int(cb.data.split(":")[1])
    user_id = cb.from_user.id

    match = await db.get_match(match_id)
    if not match:
        await cb.answer("❌ مچ یافت نشد.", show_alert=True)
        return

    if user_id not in (match["user1_id"], match["user2_id"]):
        await cb.answer("⛔ شما عضو این مچ نیستید.", show_alert=True)
        return

    result = await matchmaker.handle_report(match_id, user_id)
    await cb.answer(result, show_alert=True)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
