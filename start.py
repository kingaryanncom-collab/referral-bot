import logging
from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import settings
from db import Database

router = Router()
logger = logging.getLogger(__name__)


class SetLinkState(StatesGroup):
    waiting_for_link = State()


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎯 شروع مچ", callback_data="go_match")],
        [
            InlineKeyboardButton(text="👤 پروفایل", callback_data="go_profile"),
            InlineKeyboardButton(text="🏆 لیدربرد", callback_data="go_leaderboard"),
        ],
        [InlineKeyboardButton(text="🔗 ثبت لینک رفرال", callback_data="set_link")],
    ])


@router.message(CommandStart())
async def cmd_start(message: Message, db: Database):
    user = message.from_user
    await db.upsert_user(user.id, user.username, user.full_name)

    db_user = await db.get_user(user.id)
    has_link = bool(db_user and db_user.get("referral_link"))

    welcome = (
        f"👋 سلام <b>{user.full_name}</b>!\n\n"
        "🤖 به <b>TABReferral Bot</b> خوش آمدید!\n\n"
        "این ربات شما را با کاربران دیگر به‌صورت رندوم مچ می‌کند تا لینک‌های رفرال خود را تبادل کنید.\n\n"
        f"{'✅ لینک رفرال شما ثبت شده است.' if has_link else '⚠️ برای شروع ابتدا لینک رفرال خود را ثبت کنید.'}"
    )
    await message.answer(welcome, parse_mode="HTML", reply_markup=main_menu_kb())


@router.callback_query(F.data == "go_match")
async def cb_go_match(cb: CallbackQuery):
    await cb.message.answer("/match را بزنید یا دستور زیر را ارسال کنید:")
    await cb.answer()


@router.callback_query(F.data == "go_profile")
async def cb_go_profile(cb: CallbackQuery):
    from handlers.profile import show_profile
    await show_profile(cb.message, cb.from_user.id, cb.message.bot, cb.message.bot.get("db"))
    await cb.answer()


@router.callback_query(F.data == "go_leaderboard")
async def cb_go_leaderboard(cb: CallbackQuery, db: Database):
    rows = await db.get_leaderboard(10)
    if not rows:
        await cb.message.answer("هنوز کسی امتیاز ندارد.")
        await cb.answer()
        return

    text = "🏆 <b>لیدربرد برتر</b>\n\n"
    medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
    for i, row in enumerate(rows):
        name = row["full_name"] or row["username"] or "کاربر"
        text += f"{medals[i]} {i+1}. <b>{name}</b> — {row['points']} امتیاز\n"

    await cb.message.answer(text, parse_mode="HTML")
    await cb.answer()


@router.callback_query(F.data == "set_link")
async def cb_set_link(cb: CallbackQuery, state: FSMContext):
    await cb.message.answer(
        "🔗 لطفاً لینک رفرال خود را ارسال کنید:\n"
        "(مثال: https://example.com/ref?id=12345)"
    )
    await state.set_state(SetLinkState.waiting_for_link)
    await cb.answer()


@router.message(Command("setlink"))
async def cmd_setlink(message: Message, state: FSMContext):
    await message.answer("🔗 لطفاً لینک رفرال خود را ارسال کنید:")
    await state.set_state(SetLinkState.waiting_for_link)


@router.message(SetLinkState.waiting_for_link)
async def process_link(message: Message, state: FSMContext, db: Database):
    link = message.text.strip()

    if not link.startswith("http"):
        await message.answer("❌ لینک نامعتبر است. لطفاً یک URL معتبر ارسال کنید (شروع با http/https).")
        return

    if len(link) > 500:
        await message.answer("❌ لینک خیلی طولانی است.")
        return

    await db.set_referral_link(message.from_user.id, link)
    await state.clear()
    await message.answer(
        f"✅ لینک رفرال شما ذخیره شد:\n<code>{link}</code>\n\n"
        "حالا می‌توانید وارد صف مچ شوید. /match",
        parse_mode="HTML",
        reply_markup=main_menu_kb()
    )
