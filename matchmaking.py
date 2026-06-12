import asyncio
import logging
import random
from datetime import datetime
from typing import Dict

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from config import settings
from db import Database

logger = logging.getLogger(__name__)


class MatchmakingEngine:
    def __init__(self, bot: Bot, db: Database):
        self.bot = bot
        self.db = db
        self._active_timeouts: Dict[int, asyncio.Task] = {}  # match_id -> timeout task

    async def run_loop(self):
        """Background loop: every 5s check queue and expire old entries."""
        logger.info("🔄 Matchmaking loop started")
        while True:
            try:
                await self._process_queue()
                await self._cleanup_expired_queue()
            except Exception as e:
                logger.error(f"Matchmaking loop error: {e}", exc_info=True)
            await asyncio.sleep(5)

    async def _process_queue(self):
        queue = await self.db.get_queue()
        if len(queue) < 2:
            return

        random.shuffle(queue)
        used = set()

        for i, u1 in enumerate(queue):
            if u1["user_id"] in used:
                continue
            for j, u2 in enumerate(queue):
                if i == j or u2["user_id"] in used:
                    continue
                if u1["user_id"] == u2["user_id"]:
                    continue

                # Skip if they matched before (optional: disable for large user base)
                had_before = await self.db.had_previous_match(u1["user_id"], u2["user_id"])
                if had_before:
                    continue

                await self._create_match(u1, u2)
                used.add(u1["user_id"])
                used.add(u2["user_id"])
                break

    async def _create_match(self, u1: dict, u2: dict):
        match_id = await self.db.create_match(
            u1["user_id"], u2["user_id"],
            u1["referral_link"], u2["referral_link"]
        )

        await self.db.remove_from_queue(u1["user_id"])
        await self.db.remove_from_queue(u2["user_id"])
        await self.db.update_last_request(u1["user_id"])
        await self.db.update_last_request(u2["user_id"])

        await self._notify_match(u1, u2, match_id)

        # Set timeout
        task = asyncio.create_task(self._match_timeout(match_id, u1["user_id"], u2["user_id"]))
        self._active_timeouts[match_id] = task

        logger.info(f"✅ Match #{match_id}: {u1['user_id']} ↔ {u2['user_id']}")

    async def _notify_match(self, u1: dict, u2: dict, match_id: int):
        for user, opponent in [(u1, u2), (u2, u1)]:
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="✅ انجام شد", callback_data=f"confirm:{match_id}"),
                    InlineKeyboardButton(text="❌ انجام نشد", callback_data=f"report:{match_id}"),
                ],
            ])
            text = (
                f"🎉 <b>مچ پیدا شد!</b> — شماره <code>#{match_id}</code>\n\n"
                f"👤 طرف مقابل: <b>{opponent['full_name']}</b>\n"
                f"🔗 لینک رفرال طرف مقابل:\n"
                f"<code>{opponent['referral_link']}</code>\n\n"
                f"📌 لطفاً لینک بالا را باز کنید، ثبت‌نام کنید و سپس دکمه <b>«انجام شد»</b> را بزنید.\n"
                f"⏳ مهلت: <b>{settings.MATCH_TIMEOUT_SECONDS // 60} دقیقه</b>"
            )
            try:
                await self.bot.send_message(user["user_id"], text, parse_mode="HTML", reply_markup=kb)
            except (TelegramForbiddenError, TelegramBadRequest) as e:
                logger.warning(f"Cannot notify {user['user_id']}: {e}")

    async def _match_timeout(self, match_id: int, user1_id: int, user2_id: int):
        await asyncio.sleep(settings.MATCH_TIMEOUT_SECONDS)
        match = await self.db.get_match(match_id)
        if not match or match["status"] != "pending":
            return

        await self.db.expire_match(match_id)
        msg = (
            f"⌛ مچ <code>#{match_id}</code> منقضی شد.\n"
            "هیچ‌کدام از طرفین تایید نکردند."
        )
        for uid in (user1_id, user2_id):
            try:
                await self.bot.send_message(uid, msg, parse_mode="HTML")
            except Exception:
                pass
        logger.info(f"⌛ Match #{match_id} expired")

    async def handle_confirm(self, match_id: int, user_id: int) -> str:
        match = await self.db.get_match(match_id)
        if not match:
            return "❌ مچ یافت نشد."
        if match["status"] != "pending":
            return "ℹ️ این مچ قبلاً پردازش شده است."

        updated = await self.db.confirm_match(match_id, user_id)
        both_confirmed = updated["user1_confirmed"] and updated["user2_confirmed"]

        if both_confirmed:
            if match_id in self._active_timeouts:
                self._active_timeouts[match_id].cancel()
                del self._active_timeouts[match_id]

            await self.db.finalize_match(match_id, "completed")
            await self.db.increment_match_stat(match["user1_id"], True)
            await self.db.increment_match_stat(match["user2_id"], True)
            await self.db.add_points(match["user1_id"], settings.POINTS_PER_MATCH)
            await self.db.add_points(match["user2_id"], settings.POINTS_PER_MATCH)

            # Mark first match done for both
            u1 = await self.db.get_user(match["user1_id"])
            u2 = await self.db.get_user(match["user2_id"])
            if not u1.get("first_match_done"):
                await self.db.mark_first_match_done(match["user1_id"])
            if not u2.get("first_match_done"):
                await self.db.mark_first_match_done(match["user2_id"])

            for uid in (match["user1_id"], match["user2_id"]):
                try:
                    await self.bot.send_message(
                        uid,
                        f"🎊 <b>هر دو تایید کردید!</b>\n"
                        f"🏆 <b>+{settings.POINTS_PER_MATCH} امتیاز</b> به حساب شما افزوده شد.\n\n"
                        f"برای مچ جدید /match را بزنید.",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass

            logger.info(f"✅ Match #{match_id} completed")
            return "✅ تبادل شما تایید شد!"
        else:
            # Notify the other side
            other_id = match["user2_id"] if match["user1_id"] == user_id else match["user1_id"]
            try:
                await self.bot.send_message(
                    other_id,
                    f"👍 طرف مقابل تبادل مچ <code>#{match_id}</code> را تایید کرد.\n"
                    "شما هم دکمه «انجام شد» را بزنید.",
                    parse_mode="HTML"
                )
            except Exception:
                pass
            return "✅ تایید شما ثبت شد. منتظر تایید طرف مقابل..."

    async def handle_report(self, match_id: int, user_id: int) -> str:
        match = await self.db.get_match(match_id)
        if not match:
            return "❌ مچ یافت نشد."
        if match["status"] != "pending":
            return "ℹ️ این مچ قبلاً پردازش شده است."

        await self.db.report_match(match_id, user_id)
        await self.db.increment_match_stat(user_id, False)

        updated = await self.db.get_match(match_id)
        both_reported = updated["user1_reported"] and updated["user2_reported"]

        if both_reported:
            await self.db.finalize_match(match_id, "failed")
            if match_id in self._active_timeouts:
                self._active_timeouts[match_id].cancel()
                del self._active_timeouts[match_id]

        other_id = match["user2_id"] if match["user1_id"] == user_id else match["user1_id"]
        try:
            await self.bot.send_message(
                other_id,
                f"⚠️ طرف مقابل مشکل در مچ <code>#{match_id}</code> گزارش داد.\n"
                "اگر شما هم مشکل دارید، «انجام نشد» را بزنید.",
                parse_mode="HTML"
            )
        except Exception:
            pass

        return "📝 گزارش شما ثبت شد. ممنون از صداقت‌تان."

    async def _cleanup_expired_queue(self):
        expired = await self.db.cleanup_expired_queue(settings.QUEUE_TIMEOUT_SECONDS)
        for uid in expired:
            try:
                await self.bot.send_message(
                    uid,
                    "⌛ درخواست مچ شما منقضی شد (به دلیل انتظار طولانی).\n"
                    "برای تلاش مجدد /match را بزنید."
                )
            except Exception:
                pass
