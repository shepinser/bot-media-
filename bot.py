import logging
import sqlite3
import asyncio
from aiogram import Bot, Dispatcher, executor, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

TOKEN = ""
OWNER_ID = 1469419131

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TOKEN)
dp = Dispatcher(bot)

# ================== БАЗА ==================
conn = sqlite3.connect("bot.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS moderators (
    user_id INTEGER PRIMARY KEY,
    role TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    text TEXT,
    status TEXT
)
""")

conn.commit()

# добавляем owner
cursor.execute(
    "INSERT OR IGNORE INTO moderators (user_id, role) VALUES (?, ?)",
    (OWNER_ID, "owner")
)
conn.commit()

# ================== ФУНКЦИИ ==================
def is_owner(user_id):
    cursor.execute("SELECT role FROM moderators WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    return row and row[0] == "owner"

def is_moder(user_id):
    cursor.execute("SELECT * FROM moderators WHERE user_id=?", (user_id,))
    return cursor.fetchone() is not None

def save_user(user_id, username):
    cursor.execute(
        "INSERT OR REPLACE INTO users (user_id, username) VALUES (?, ?)",
        (user_id, username)
    )
    conn.commit()

lock = asyncio.Lock()  # для безопасной работы с SQLite в async

# ================== СТАРТ ==================
@dp.message_handler(commands=["start"])
async def start(message: types.Message):
    save_user(message.from_user.id, message.from_user.username)
    await message.answer(
        "👋 Привет!\n\n"
        "📩 Напиши сообщение — это будет заявка на медию."
    )

# ================== ЗАЯВКА ==================
@dp.message_handler(content_types=types.ContentTypes.TEXT)
async def application(message: types.Message):
    save_user(message.from_user.id, message.from_user.username)
    text = message.text

    async with lock:
        cursor.execute(
            "INSERT INTO applications (user_id, text, status) VALUES (?, ?, ?)",
            (message.from_user.id, text, "pending")
        )
        app_id = cursor.lastrowid
        conn.commit()

    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("✅ Принять", callback_data=f"accept_{app_id}"),
        InlineKeyboardButton("❌ Отклонить", callback_data=f"reject_{app_id}")
    )
    kb.add(
        InlineKeyboardButton("🛡 Выдать модера", callback_data=f"promote_{app_id}")
    )

    cursor.execute("SELECT user_id FROM moderators")
    moders = cursor.fetchall()

    sent = 0
    for moder in moders:
        try:
            await bot.send_message(
                moder[0],
                f"📩 Новая заявка #{app_id}\n\n{text}",
                reply_markup=kb
            )
            sent += 1
        except Exception as e:
            print(f"❌ Не удалось отправить модеру {moder[0]}:", e)

    await message.answer("✅ Заявка отправлена!")

# ================== CALLBACK ==================
@dp.callback_query_handler(lambda c: True)
async def callbacks(callback: types.CallbackQuery):
    if not is_moder(callback.from_user.id):
        return await callback.answer("❌ Нет доступа", show_alert=True)

    data = callback.data
    try:
        action, app_id = data.split("_", 1)
    except:
        return await callback.answer("❌ Некорректный callback", show_alert=True)

    async with lock:
        if action == "accept":
            cursor.execute("UPDATE applications SET status='accepted' WHERE id=?", (app_id,))
            await callback.message.edit_text(
                f"✅ Заявка принята\n👤 Модер: @{callback.from_user.username}"
            )

        elif action == "reject":
            cursor.execute("UPDATE applications SET status='rejected' WHERE id=?", (app_id,))
            await callback.message.edit_text(
                f"❌ Заявка отклонена\n👤 Модер: @{callback.from_user.username}"
            )

        elif action == "promote":
            cursor.execute("SELECT user_id FROM applications WHERE id=?", (app_id,))
            row = cursor.fetchone()
            if row:
                user_id = row[0]
                cursor.execute(
                    "INSERT OR IGNORE INTO moderators (user_id, role) VALUES (?, ?)",
                    (user_id, "moder")
                )
                await callback.message.edit_text(
                    f"🛡 Пользователь стал модератором\n👤 Выдал: @{callback.from_user.username}"
                )
        conn.commit()

    await callback.answer()

# ================== /addmoder ==================
@dp.message_handler(commands=["addmoder"])
async def add_moder(message: types.Message):
    if not is_owner(message.from_user.id):
        return await message.reply("❌ Нет доступа")

    # через reply
    if message.reply_to_message:
        user_id = message.reply_to_message.from_user.id
    else:
        args = message.get_args()
        if not args or not args.startswith("@"):
            return await message.reply("❌ Укажи @username или reply")

        username = args[1:]
        cursor.execute("SELECT user_id FROM users WHERE username=?", (username,))
        user = cursor.fetchone()
        if not user:
            return await message.reply("❌ Пользователь не найден\nПусть напишет боту /start")
        user_id = user[0]

    async with lock:
        cursor.execute("INSERT OR IGNORE INTO moderators (user_id, role) VALUES (?, ?)", (user_id, "moder"))
        conn.commit()

    await message.reply("✅ Модератор добавлен")

# ================== /delmoder ==================
@dp.message_handler(commands=["delmoder"])
async def del_moder(message: types.Message):
    if not is_owner(message.from_user.id):
        return await message.reply("❌ Нет доступа")
    if not message.reply_to_message:
        return await message.reply("❌ Используй reply")

    user_id = message.reply_to_message.from_user.id
    async with lock:
        cursor.execute("DELETE FROM moderators WHERE user_id=? AND role='moder'", (user_id,))
        conn.commit()

    await message.reply("❌ Модератор удалён")

# ================== ЗАПУСК ==================
if __name__ == "__main__":
    print("🚀 Бот стартует...")
    executor.start_polling(dp, skip_updates=True)
