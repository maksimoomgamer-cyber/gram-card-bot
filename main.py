import asyncio
import logging
import os
import sqlite3
import uuid

from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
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
DEFAULT_OWNER_USERNAME = os.getenv("OWNER_USERNAME", "keotwint").lstrip("@")
DEFAULT_STARS_PRICE = int(os.getenv("STARS_PRICE", "25"))
DB_PATH = os.getenv("DB_PATH", "bot_data.sqlite3")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


def init_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    with conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                banned INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                buyer_id INTEGER NOT NULL,
                buyer_label TEXT NOT NULL,
                target_uname TEXT NOT NULL,
                price INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
            )
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES ('stars_price', ?)",
            (str(DEFAULT_STARS_PRICE),),
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES ('owner_username', ?)",
            (DEFAULT_OWNER_USERNAME,),
        )
    return conn


db = init_db()


def get_setting(key: str, fallback: str) -> str:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else fallback


def set_setting(key: str, value: str) -> None:
    with db:
        db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_stars_price() -> int:
    return int(get_setting("stars_price", str(DEFAULT_STARS_PRICE)))


def get_owner_username() -> str:
    return get_setting("owner_username", DEFAULT_OWNER_USERNAME).lstrip("@")


def upsert_user(user_id: int, username: str | None) -> None:
    with db:
        db.execute(
            """
            INSERT INTO users(user_id, username, banned) VALUES(?, ?, 0)
            ON CONFLICT(user_id) DO UPDATE SET username = excluded.username
            """,
            (user_id, username),
        )


def is_banned(user_id: int) -> bool:
    row = db.execute("SELECT banned FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return bool(row and row["banned"])


def set_banned(user_id: int, banned: int) -> None:
    with db:
        db.execute(
            """
            INSERT INTO users(user_id, username, banned) VALUES(?, NULL, ?)
            ON CONFLICT(user_id) DO UPDATE SET banned = excluded.banned
            """,
            (user_id, banned),
        )


def create_order(buyer_id: int, buyer_label: str, target_uname: str, price: int) -> str:
    order_id = uuid.uuid4().hex[:8]
    with db:
        db.execute(
            """
            INSERT INTO orders(order_id, buyer_id, buyer_label, target_uname, price, status)
            VALUES(?, ?, ?, ?, ?, 'pending')
            """,
            (order_id, buyer_id, buyer_label, target_uname, price),
        )
    return order_id


def set_order_status(order_id: str, status: str) -> sqlite3.Row | None:
    row = db.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if not row:
        return None
    with db:
        db.execute("UPDATE orders SET status = ? WHERE order_id = ?", (status, order_id))
    return row


class OrderState(StatesGroup):
    choosing_friend = State()
    entering_username = State()


def main_kb():
    price = get_stars_price()
    owner = get_owner_username()
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"⚡ Активировать себе ({price} ⭐️)", callback_data="buy_self")],
        [InlineKeyboardButton(text=f"🎁 Подарить другу ({price} ⭐️)", callback_data="buy_friend")],
        [
            InlineKeyboardButton(text="ℹ️ Как это работает?", callback_data="faq"),
            InlineKeyboardButton(text="🆘 Поддержка", url=f"https://t.me/{owner}"),
        ],
    ])


def friend_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="👤 Выбрать друга из контактов", request_users=KeyboardButtonRequestUsers(request_id=1, user_is_bot=False, max_quantity=1))],
        [KeyboardButton(text="⌨️ Ввести @username вручную")],
        [KeyboardButton(text="❌ Отмена")],
    ], resize_keyboard=True, one_time_keyboard=True)


def gift_pay_kb(target_uname: str):
    price = get_stars_price()
    owner = get_owner_username()
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎁 Открыть @{owner} и отправить подарок ({price} ⭐️)", url=f"https://t.me/{owner}")],
        [InlineKeyboardButton(text="✅ Я отправил подарок", callback_data=f"sent_gift:{target_uname}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")],
    ])


def admin_order_kb(order_id: str):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подарок пришёл, 0.1 GRAM скинул", callback_data=f"ok:{order_id}")],
        [InlineKeyboardButton(text="❌ Подарок не пришёл", callback_data=f"no:{order_id}")],
    ])


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


@dp.message(CommandStart())
async def cmd_start(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id):
        return
    upsert_user(m.from_user.id, m.from_user.username)
    await state.clear()
    price = get_stars_price()
    await m.answer(
        "<b>💎 GRAM CARD ACTIVATOR</b>\n\n"
        "Нужно активировать синюю карту <b>GRAM</b> в разделе <b>«Деньги»</b>?\n\n"
        "<blockquote>"
        "⚡ Моментальная активация переводом <b>0.1 GRAM</b>\n"
        "👤 Работает по <b>@username</b> (адрес кошелька не нужен)\n"
        f"🎁 Оплата подарком Telegram за <b>{price} ⭐️</b>"
        "</blockquote>\n\n"
        "Выбери, кому активируем карту 👇",
        reply_markup=main_kb(),
    )


@dp.message(Command("help"))
async def cmd_help(m: types.Message):
    if is_banned(m.from_user.id):
        return
    owner = get_owner_username()
    price = get_stars_price()
    text = (
        "<b>📖 Справка</b>\n\n"
        f"• Цена активации: <b>{price} ⭐️</b>\n"
        f"• Получатель подарка: <b>@{owner}</b>\n"
        "• Для активации у получателя должен быть задан <b>@username</b> (без пробелов, от 4 символов).\n"
        "• <code>/status</code> — статус последней заявки."
    )
    if is_admin(m.from_user.id):
        text += (
            "\n\n<b>Админ-команды:</b>\n"
            "<code>/test</code>, <code>/test_gift</code>, <code>/stats</code>, <code>/pending</code>,\n"
            "<code>/price 30</code>, <code>/gift_user @ник</code>, <code>/broadcast текст</code>,\n"
            "<code>/ban ID</code>, <code>/unban ID</code>"
        )
    await m.answer(text)


@dp.message(Command("status"))
async def cmd_status(m: types.Message):
    if is_banned(m.from_user.id):
        return
    row = db.execute(
        "SELECT * FROM orders WHERE buyer_id = ? ORDER BY rowid DESC LIMIT 1",
        (m.from_user.id,),
    ).fetchone()
    if not row:
        await m.answer("У тебя пока нет заявок.")
        return
    labels = {
        "pending": "🕒 На проверке у оператора",
        "approved": "✅ Активировано (0.1 GRAM отправлен)",
        "rejected": "❌ Отклонено (подарок не найден)",
    }
    await m.answer(
        f"<b>Заявка #{row['order_id']}</b>\n"
        f"Получатель: <b>@{row['target_uname']}</b>\n"
        f"Сумма: <b>{row['price']} ⭐️</b>\n"
        f"Статус: {labels.get(row['status'], row['status'])}"
    )


@dp.message(Command("test"))
async def cmd_test(m: types.Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    await state.clear()
    await m.answer(
        f"✅ <b>Тест прошёл</b>\n"
        f"Админ: <code>{ADMIN_ID}</code>\n"
        f"Цена: <b>{get_stars_price()} ⭐️</b>\n"
        f"Получатель подарка: <b>@{get_owner_username()}</b>"
    )


@dp.message(Command("test_gift"))
async def cmd_test_gift(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    target = m.from_user.username or "test_user"
    buyer_label = f"@{m.from_user.username}" if m.from_user.username else f"ID {m.from_user.id}"
    order_id = create_order(m.from_user.id, buyer_label, target, get_stars_price())
    await m.answer(
        f"🧪 <b>ТЕСТ ЗАЯВКИ #{order_id} ({get_stars_price()} ⭐️)</b>\n\n"
        f"🎁 Отправитель: {buyer_label}\n"
        f"👉 Кому скинуть 0.1 GRAM: <code>@{target}</code>",
        reply_markup=admin_order_kb(order_id),
    )


@dp.message(Command("stats"))
async def cmd_stats(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    total = db.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    pending = db.execute("SELECT COUNT(*) AS c FROM orders WHERE status = 'pending'").fetchone()["c"]
    approved = db.execute("SELECT COUNT(*) AS c FROM orders WHERE status = 'approved'").fetchone()["c"]
    rejected = db.execute("SELECT COUNT(*) AS c FROM orders WHERE status = 'rejected'").fetchone()["c"]
    users_cnt = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    banned_cnt = db.execute("SELECT COUNT(*) AS c FROM users WHERE banned = 1").fetchone()["c"]
    await m.answer(
        "<b>📊 Статистика бота</b>\n\n"
        f"• Пользователей: <b>{users_cnt}</b> (в бане: <b>{banned_cnt}</b>)\n"
        f"• Всего заявок: <b>{total}</b>\n"
        f"• В ожидании: <b>{pending}</b>\n"
        f"• Принято: <b>{approved}</b>\n"
        f"• Отклонено: <b>{rejected}</b>"
    )


@dp.message(Command("pending"))
async def cmd_pending(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    rows = db.execute(
        "SELECT * FROM orders WHERE status = 'pending' ORDER BY rowid DESC LIMIT 15"
    ).fetchall()
    if not rows:
        await m.answer("Активных заявок в ожидании нет.")
        return
    for r in rows:
        await m.answer(
            f"🕒 <b>Заявка #{r['order_id']}</b> ({r['price']} ⭐️)\n"
            f"От: {r['buyer_label']} (<code>{r['buyer_id']}</code>)\n"
            f"Кому: <code>@{r['target_uname']}</code>",
            reply_markup=admin_order_kb(r["order_id"]),
        )


@dp.message(Command("price"))
async def cmd_price(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit() or int(parts[1].strip()) <= 0:
        await m.answer("Использование: <code>/price 30</code>")
        return
    new_price = int(parts[1].strip())
    set_setting("stars_price", str(new_price))
    await m.answer(f"✅ Новая цена подарка: <b>{new_price} ⭐️</b>")


@dp.message(Command("gift_user"))
async def cmd_gift_user(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await m.answer("Использование: <code>/gift_user @ник</code>")
        return
    uname = parts[1].strip().lstrip("@")
    if len(uname) < 4 or " " in uname:
        await m.answer("⚠️ Некорректный юзернейм.")
        return
    set_setting("owner_username", uname)
    await m.answer(f"✅ Получатель подарков обновлён: <b>@{uname}</b>")


@dp.message(Command("broadcast"))
async def cmd_broadcast(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await m.answer("Использование: <code>/broadcast текст сообщения</code>")
        return
    text = parts[1].strip()
    rows = db.execute("SELECT user_id FROM users WHERE banned = 0").fetchall()
    sent = 0
    failed = 0
    for r in rows:
        try:
            await bot.send_message(r["user_id"], f"📢 <b>Объявление</b>\n\n{text}")
            sent += 1
        except Exception:
            failed += 1
    await m.answer(f"Рассылка завершена: доставлено <b>{sent}</b>, ошибок <b>{failed}</b>.")


@dp.message(Command("ban"))
async def cmd_ban(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await m.answer("Использование: <code>/ban 123456789</code>")
        return
    uid = int(parts[1].strip())
    set_banned(uid, 1)
    await m.answer(f"🚫 Пользователь <code>{uid}</code> заблокирован.")


@dp.message(Command("unban"))
async def cmd_unban(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await m.answer("Использование: <code>/unban 123456789</code>")
        return
    uid = int(parts[1].strip())
    set_banned(uid, 0)
    await m.answer(f"✅ Пользователь <code>{uid}</code> разблокирован.")


@dp.callback_query(F.data == "back_main")
async def back_main(c: types.CallbackQuery, state: FSMContext):
    if is_banned(c.from_user.id):
        await c.answer()
        return
    await state.clear()
    await c.message.edit_text("<b>💎 GRAM CARD ACTIVATOR — главное меню</b>", reply_markup=main_kb())


@dp.callback_query(F.data == "faq")
async def faq(c: types.CallbackQuery):
    if is_banned(c.from_user.id):
        await c.answer()
        return
    price = get_stars_price()
    owner = get_owner_username()
    await c.message.edit_text(
        "<b>📖 Как проходит активация карты GRAM:</b>\n\n"
        "1️⃣ Убедись, что у получателя в настройках Telegram установлен <b>@username</b>.\n"
        "2️⃣ Выбери <b>«Активировать себе»</b> или <b>«Подарить другу»</b>.\n"
        f"3️⃣ Перейди в профиль @{owner} и отправь любой подарок за <b>{price} ⭐️</b> (например, 🌹 или 🎂).\n"
        "4️⃣ Нажми <b>«Я отправил подарок»</b> — оператор переведёт <b>0.1 GRAM</b> и карта активируется! 💳",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="« Назад", callback_data="back_main")]]),
    )


async def show_gift_instructions(message_or_call, target_uname: str, is_edit: bool = False):
    price = get_stars_price()
    owner = get_owner_username()
    text = (
        f"<b>🎁 Оплата подарком ({price} ⭐️)</b>\n\n"
        f"• Получатель активации: <b>@{target_uname}</b>\n"
        f"• Сумма к получению: <b>0.1 GRAM</b>\n\n"
        "<b>Как оплатить за 10 секунд:</b>\n"
        f"1️⃣ Нажми первую кнопку ниже, чтобы перейти к <b>@{owner}</b>.\n"
        f"2️⃣ Открой профиль -> нажми <b>«Отправить подарок»</b> и выбери любой подарок за <b>{price} ⭐️</b>.\n"
        "3️⃣ Вернись сюда и нажми <b>«✅ Я отправил подарок»</b>."
    )
    if is_edit:
        await message_or_call.message.edit_text(text, reply_markup=gift_pay_kb(target_uname))
    else:
        await message_or_call.answer(text, reply_markup=gift_pay_kb(target_uname))


@dp.callback_query(F.data == "buy_self")
async def buy_self(c: types.CallbackQuery):
    if is_banned(c.from_user.id):
        await c.answer()
        return
    uname = c.from_user.username
    if not uname:
        await c.answer("⚠️ Сначала установи @username в настройках Telegram!", show_alert=True)
        return
    await show_gift_instructions(c, uname, is_edit=True)


@dp.callback_query(F.data == "buy_friend")
async def buy_friend(c: types.CallbackQuery, state: FSMContext):
    if is_banned(c.from_user.id):
        await c.answer()
        return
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
    if is_banned(c.from_user.id):
        await c.answer()
        return
    target_uname = c.data.partition(":")[2]
    buyer_id = c.from_user.id
    buyer_uname = f"@{c.from_user.username}" if c.from_user.username else f"{c.from_user.first_name} (ID {buyer_id})"
    upsert_user(buyer_id, c.from_user.username)

    price = get_stars_price()
    order_id = create_order(buyer_id, buyer_uname, target_uname, price)

    await c.message.edit_text(
        f"🕒 <b>Заявка #{order_id} отправлена оператору!</b>\n\n"
        f"Проверяем поступление подарка за <b>{price} ⭐️</b> от {buyer_uname} и отправляем <b>0.1 GRAM</b> на <b>@{target_uname}</b>.\n"
        "Обычно это занимает 1–5 минут — бот сразу пришлёт тебе уведомление!"
    )

    await bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"🔔 <b>НОВАЯ ЗАЯВКА #{order_id} (ОПЛАТА ПОДАРКОМ {price} ⭐️)</b>\n\n"
            f"🎁 Кто должен был кинуть подарок: {buyer_uname} (<code>{buyer_id}</code>)\n"
            f"👉 Кому скинуть 0.1 GRAM: <code>@{target_uname}</code>\n\n"
            "<i>Проверь входящий подарок в профиле, закинь 0.1 GRAM в Настройки -> Деньги -> Отправить и нажми кнопку ниже 👇</i>"
        ),
        reply_markup=admin_order_kb(order_id),
    )


@dp.callback_query(F.data.startswith("ok:"))
async def cb_ok(c: types.CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    order_id = c.data.partition(":")[2]
    row = set_order_status(order_id, "approved")
    if not row:
        await c.answer("Заявка не найдена", show_alert=True)
        return
    await c.message.edit_text(c.message.text + f"\n\n✅ <b>ВЫПОЛНЕНО (#{order_id}). Покупатель уведомлён.</b>")
    try:
        await bot.send_message(
            row["buyer_id"],
            "🎉 <b>Карта активирована!</b>\nПеревод <b>0.1 GRAM</b> отправлен. Зайди в <b>Настройки -> Деньги</b> и проверь карту 💳",
        )
    except Exception:
        pass
    await c.answer("Уведомление отправлено!")


@dp.callback_query(F.data.startswith("no:"))
async def cb_no(c: types.CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    order_id = c.data.partition(":")[2]
    row = set_order_status(order_id, "rejected")
    if not row:
        await c.answer("Заявка не найдена", show_alert=True)
        return
    price = row["price"]
    owner = get_owner_username()
    await c.message.edit_text(c.message.text + f"\n\n❌ <b>ОТКЛОНЕНО (#{order_id}, подарок не найден).</b>")
    try:
        await bot.send_message(
            row["buyer_id"],
            f"❌ <b>Подарок за {price} ⭐️ не поступил на @{owner}.</b>\nПроверь отправку и оформи заявку заново.",
            reply_markup=main_kb(),
        )
    except Exception:
        pass
    await c.answer("Отклонено")


async def main():
    print("🚀 Бот активации карт успешно запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
