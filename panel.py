import logging
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import settings
from db import Database

router = Router()
logger = logging.getLogger(__name__)


def is_admin(user_id: int) -> bool:
    return user_id in settings.ADMIN_IDS


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📊 آمار", callback_data="admin_stats"),
            InlineKeyboardButton(text="👥 کاربران", callback_data="admin_users"),
        ],
        [
            InlineKeyboardButton(text="📢 پیام همگانی", callback_data="admin_broadcast"),
            InlineKeyboardButton(text="🚫 بلاک کاربر", callback_data="admin_block"),
        ],
        [InlineKeyboardButton(text="✅ آنبلاک کاربر", callback_data="admin_unblock")],
    ])


class BroadcastState(StatesGroup):
    waiting_message = State()


class BlockState(StatesGroup):
    waiting_user_id = State()
    block_action = State()  # "block" or "unblock"


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ دسترسی ندارید.")
        return
    await message.answer("🛠 <b>پنل ادمین</b>", parse_mode="HTML", reply_markup=admin_kb())


@router.callback_query(F.data == "admin_stats")
async def cb_stats(cb: CallbackQuery, db: Database):
    if not is_admin(cb.from_user.id):
        await cb.answer("⛔", show_alert=True)
        return

    stats = await db.get_admin_stats()
    text = (
        "📊 <b>آمار ربات</b>\n\n"
        f"👥 کل کاربران: <b>{stats['total_users']}</b>\n"
        f"🚫 مسدود شده: <b>{stats['blocked']}</b>\n"
        f"🎯 کل مچ‌ها: <b>{stats['total_matches']}</b>\n"
        f"✅ مچ موفق: <b>{stats['success_matches']}</b>\n"
        f"⏳ در صف: <b>{stats['in_queue']}</b>\n"
        f"🚨 گزارش‌ها: <b>{stats['reports']}</b>"
    )
    await cb.message.answer(text, parse_mode="HTML")
    await cb.answer()


@router.callback_query(F.data == "admin_users")
async def cb_users(cb: CallbackQuery, db: Database):
    if not is_admin(cb.from_user.id):
        await cb.answer("⛔", show_alert=True)
        return

    users = await db.get_all_users()
    if not users:
        await cb.message.answer("هیچ کاربری ثبت نشده.")
        await cb.answer()
        return

    lines = []
    for u in users[:30]:
        blocked = "🚫" if u["is_blocked"] else "✅"
        name = u["full_name"] or u["username"] or str(u["user_id"])
        lines.append(f"{blocked} <code>{u['user_id']}</code> — {name} | {u['points']} pts")

    text = "👥 <b>کاربران (حداکثر ۳۰)</b>\n\n" + "\n".join(lines)
    await cb.message.answer(text, parse_mode="HTML")
    await cb.answer()


@router.callback_query(F.data == "admin_broadcast")
async def cb_broadcast_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("⛔", show_alert=True)
        return
    await cb.message.answer("📢 پیام خود را بنویسید (به همه ارسال می‌شود):")
    await state.set_state(BroadcastState.waiting_message)
    await cb.answer()


@router.message(BroadcastState.waiting_message)
async def process_broadcast(message: Message, state: FSMContext, db: Database):
    if not is_admin(message.from_user.id):
        return
    users = await db.get_all_users()
    sent, failed = 0, 0
    for user in users:
        if user["is_blocked"]:
            continue
        try:
            await message.bot.send_message(user["user_id"], message.text)
            sent += 1
        except Exception:
            failed += 1

    await state.clear()
    await message.answer(f"📢 ارسال شد:\n✅ موفق: {sent}\n❌ ناموفق: {failed}")


@router.callback_query(F.data.in_({"admin_block", "admin_unblock"}))
async def cb_block_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("⛔", show_alert=True)
        return
    action = "block" if cb.data == "admin_block" else "unblock"
    await state.update_data(action=action)
    label = "مسدود کنید" if action == "block" else "آنبلاک کنید"
    await cb.message.answer(f"🆔 آیدی کاربری که می‌خواهید {label} را ارسال کنید:")
    await state.set_state(BlockState.waiting_user_id)
    await cb.answer()


@router.message(BlockState.waiting_user_id)
async def process_block(message: Message, state: FSMContext, db: Database):
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    action = data.get("action", "block")

    try:
        target_id = int(message.text.strip())
    except ValueError:
        await message.answer("❌ آیدی نامعتبر است.")
        await state.clear()
        return

    user = await db.get_user(target_id)
    if not user:
        await message.answer("❌ کاربر یافت نشد.")
        await state.clear()
        return

    await db.block_user(target_id, action == "block")
    label = "مسدود" if action == "block" else "آزاد"
    await message.answer(f"✅ کاربر <code>{target_id}</code> {label} شد.", parse_mode="HTML")

    try:
        msg = "⛔ حساب شما توسط ادمین مسدود شد." if action == "block" else "✅ حساب شما آزاد شد."
        await message.bot.send_message(target_id, msg)
    except Exception:
        pass

    await state.clear()
