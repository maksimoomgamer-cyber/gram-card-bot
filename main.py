import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardButtonRequestUsers,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "9032823193:AAFGUyAE0bfl6L0fAtcUe9mR3pAcKii7TS4").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "6048985258"))
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "keotwint").lstrip("@")
STARS_PRICE = int(os.getenv("STARS_PRICE", "25"))

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


class OrderState(StatesGroup):
    choosing_friend = State()
    entering_username = State()


def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"⚡ Активировать себе ({STARS_PRICE} ⭐️)", callback_data="buy_self")],
        [InlineKeyboardButton(text=f"🎁 Подарить другу ({STARS_PRICE} ⭐️)", callback_data="buy_friend")],
        [
            InlineKeyboardButton(text="ℹ️ Как это работает?", callback_data="faq"),
            InlineKeyboardButton(text="🆘 Поддержка", url=f"https://t.me/{OWNER_USERNAME}"),
        ],
    ])


def friend_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="👤 Выбрать друга из контактов", request_users=KeyboardButtonRequestUsers(request_id=1, user_is_bot=False, max_quantity=1))],
        [KeyboardButton(text="⌨️ Ввести @username вручную")],
        [KeyboardButton(text="❌ Отмена")],
    ], resize_keyboard=True, one_time_keyboard=True)


def gift_pay_kb(target_uname: str):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎁 Открыть @{OWNER_USERNAME} и отправить подарок ({STARS_PRICE} ⭐️)", url=f"https://t.me/{OWNER_USERNAME}")],
        [InlineKeyboardButton(text="✅ Я отправил подарок", callback_data=f"sent_gift:{target_uname}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")],
    ])


@dp.message(CommandStart())
async def cmd_start(m: types.Message, state: FSMContext):
    await state.clear()
    await m.answer(
        "<b>💎 GRAM CARD ACTIVATOR</b>\n\n"
        "Нужно активировать синюю карту <b>GRAM</b> в разделе <b>«Деньги»</b>?\n\n"
        "<blockquote>"
        "⚡ Моментальная активация переводом <b>0.1 GRAM</b>\n"
        "👤 Работает по <b>@username</b> (адрес кошелька не нужен)\n"
        f"🎁 Оплата подарком Telegram за <b>{STARS_PRICE} ⭐️</b>"
        "</blockquote>\n\n"
        "Выбери, кому активируем карту 👇",
        reply_markup=main_kb(),
    )


@dp.callback_query(F.data == "back_main")
async def back_main(c: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.edit_text("<b>💎 GRAM CARD ACTIVATOR — главное меню</b>", reply_markup=main_kb())


@dp.callback_query(F.data == "faq")
async def faq(c: types.CallbackQuery):
    await c.message.edit_text(
        "<b>📖 Как проходит активация карты GRAM:</b>\n\n"
        "1️⃣ Убедись, что у получателя в настройках Telegram установлен <b>@username</b>.\n"
        "2️⃣ Выбери <b>«Активировать себе»</b> или <b>«Подарить другу»</b>.\n"
        f"3️⃣ Перейди в профиль @{OWNER_USERNAME} и отправь любой подарок за <b>{STARS_PRICE} ⭐️</b> (например, 🌹 или 🎂).\n"
        "4️⃣ Нажми <b>«Я отправил подарок»</b> — оператор переведёт <b>0.1 GRAM</b> и карта активируется! 💳",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="« Назад", callback_data="back_main")]]),
    )


async def show_gift_instructions(message_or_call, target_uname: str, is_edit: bool = False):
    text = (
        f"<b>🎁 Оплата подарком ({STARS_PRICE} ⭐️)</b>\n\n"
        f"• Получатель активации: <b>@{target_uname}</b>\n"
        f"• Сумма к получению: <b>0.1 GRAM</b>\n\n"
        "<b>Как оплатить за 10 секунд:</b>\n"
        f"1️⃣ Нажми первую кнопку ниже, чтобы перейти к <b>@{OWNER_USERNAME}</b>.\n"
        f"2️⃣ Открой профиль -> нажми <b>«Отправить подарок»</b> и выбери любой подарок за <b>{STARS_PRICE} ⭐️</b>.\n"
        "3️⃣ Вернись сюда и нажми <b>«✅ Я отправил подарок»</b>."
    )
    if is_edit:
        await message_or_call.message.edit_text(text, reply_markup=gift_pay_kb(target_uname))
    else:
        await message_or_call.answer(text, reply_markup=gift_pay_kb(target_uname))


@dp.callback_query(F.data == "buy_self")
async def buy_self(c: types.CallbackQuery):
    uname = c.from_user.username
    if not uname:
        await c.answer("⚠️ Сначала установи @username в настройках Telegram!", show_alert=True)
        return
    await show_gift_instructions(c, uname, is_edit=True)


@dp.callback_query(F.data == "buy_friend")
async def buy_friend(c: types.CallbackQuery, state: FSMContext):
    await state.set_state(OrderState.choosing_friend)
    await c.message.delete()
    await c.message.answer(
        "<b>🎁 Активация карты другу</b>\n\n"
        "Выбери друга из списка контактов или введи его <b>@username</b> вручную 👇",
        reply_markup=friend_kb(),
    )


@dp.message(F.text == "❌ Отмена")
async def cancel_btn(m: types.Message, state: FSMContext):
    await state.clear()
    await m.answer("Действие отменено.", reply_markup=ReplyKeyboardRemove())
    await cmd_start(m, state)


@dp.message(OrderState.choosing_friend, F.users_shared)
async def friend_shared(m: types.Message, state: FSMContext):
    u = next(iter(m.users_shared.users))
    if not u.username:
        await m.answer(
            "⚠️ У выбранного пользователя не установлен <b>@username</b> — без него отправить 0.1 GRAM не получится.\n"
            "Попроси друга поставить юзернейм или выбери другого:",
            reply_markup=friend_kb(),
        )
        return
    await state.clear()
    await m.answer(f"👤 Получатель выбран: <b>@{u.username}</b>", reply_markup=ReplyKeyboardRemove())
    await show_gift_instructions(m, u.username, is_edit=False)


@dp.message(OrderState.choosing_friend, F.text == "⌨️ Ввести @username вручную")
async def ask_manual_uname(m: types.Message, state: FSMContext):
    await state.set_state(OrderState.entering_username)
    await m.answer("Введи <b>@username</b> получателя (например, <code>@durov</code>):", reply_markup=ReplyKeyboardRemove())


@dp.message(OrderState.entering_username)
async def proc_manual_uname(m: types.Message, state: FSMContext):
    uname = m.text.strip().lstrip("@")
    if len(uname) < 4 or " " in uname:
        await m.answer("⚠️ Некорректный юзернейм. Введи правильный <b>@username</b> (минимум 4 символа, без пробелов):")
        return
    await state.clear()
    await show_gift_instructions(m, uname, is_edit=False)


@dp.callback_query(F.data.startswith("sent_gift:"))
async def user_sent_gift(c: types.CallbackQuery):
    target_uname = c.data.partition(":")[2]
    buyer_id = c.from_user.id
    buyer_uname = f"@{c.from_user.username}" if c.from_user.username else f"{c.from_user.first_name} (ID {buyer_id})"

    await c.message.edit_text(
        "🕒 <b>Заявка отправлена оператору!</b>\n\n"
        f"Проверяем поступление подарка за <b>{STARS_PRICE} ⭐️</b> от {buyer_uname} и отправляем <b>0.1 GRAM</b> на <b>@{target_uname}</b>.\n"
        "Обычно это занимает 1–5 минут — бот сразу пришлёт тебе уведомление!"
    )

    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подарок пришёл, 0.1 GRAM скинул", callback_data=f"ok:{buyer_id}")],
        [InlineKeyboardButton(text="❌ Подарок не пришёл", callback_data=f"no:{buyer_id}")],
    ])
    await bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"🔔 <b>НОВАЯ ЗАЯВКА (ОПЛАТА ПОДАРКОМ {STARS_PRICE} ⭐️)</b>\n\n"
            f"🎁 Кто должен был кинуть подарок: {buyer_uname}\n"
            f"👉 Кому скинуть 0.1 GRAM: @{target_uname} (<code>@{target_uname}</code>)\n\n"
            "<i>Проверь входящий подарок в профиле, закинь 0.1 GRAM в Настройки -> Деньги -> Отправить и нажми кнопку ниже 👇</i>"
        ),
        reply_markup=admin_kb,
    )


@dp.callback_query(F.data.startswith("ok:"))
async def cb_ok(c: types.CallbackQuery):
    uid = int(c.data.partition(":")[2])
    await c.message.edit_text(c.message.text + "\n\n✅ <b>ВЫПОЛНЕНО! Покупатель уведомлён.</b>")
    try:
        await bot.send_message(
            uid,
            "🎉 <b>Карта активирована!</b>\nПеревод <b>0.1 GRAM</b> отправлен. Зайди в <b>Настройки -> Деньги</b> и проверь карту 💳",
        )
    except Exception:
        pass
    await c.answer("Уведомление отправлено!")


@dp.callback_query(F.data.startswith("no:"))
async def cb_no(c: types.CallbackQuery):
    uid = int(c.data.partition(":")[2])
    await c.message.edit_text(c.message.text + "\n\n❌ <b>ОТКЛОНЕНО (подарок не найден).</b>")
    try:
        await bot.send_message(
            uid,
            f"❌ <b>Подарок за {STARS_PRICE} ⭐️ не поступил на @{OWNER_USERNAME}.</b>\nПроверь отправку и оформи заявку заново.",
            reply_markup=main_kb(),
        )
    except Exception:
        pass
    await c.answer("Отклонено")


async def main():
    print("🚀 Бот активации карт (оплата подарком 25 ⭐️) успешно запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
