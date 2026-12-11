import os, re, asyncio, requests, time
from datetime import datetime, timedelta
import pdfplumber
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.filters import Command
from flask import Flask
from threading import Thread
import aiosqlite

BOT_TOKEN = os.environ.get("BOT_TOKEN")
PDF_URL = "https://college-dimtex-r73.gosweb.gosuslugi.ru/netcat_files/22/4/S_izmeneniya.pdf"
PDF_FILE = "schedule.pdf"
DB_FILE = "users.db"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- База данных ---
async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, group_name TEXT)")
        await db.commit()

async def set_user_group(user_id, group_name):
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("INSERT OR REPLACE INTO users (user_id, group_name) VALUES (?, ?)", (user_id, group_name))
        await db.commit()

async def get_user_group(user_id):
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT group_name FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else None

# --- Парсинг ---
def download_pdf():
    # Делаем 3 попытки скачать файл с паузой в 2 секунды
    for attempt in range(3):
        try:
            response = requests.get(PDF_URL, timeout=15)
            response.raise_for_status()
            with open(PDF_FILE, 'wb') as f:
                f.write(response.content)
            return True
        except Exception as e:
            print(f"Попытка {attempt + 1} не удалась: {e}")
            if attempt < 2:
                time.sleep(2)
    return False

def parse_all_groups():
    if not os.path.exists(PDF_FILE):
        return {}
    
    text = ""
    with pdfplumber.open(PDF_FILE) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
                
    lines = text.split('\n')
    groups = {}
    current_group = None
    schedule = []
    group_pattern = re.compile(r"Группа\s*([А-ЯA-Z]{1,3}[-\s]?\d{2})")

    for line in lines:
        match = group_pattern.search(line)
        if match:
            if current_group and current_group not in groups:
                groups[current_group] = schedule
            
            current_group = match.group(1).replace(" ", "-")
            # Если группа уже есть в словаре, мы к ней дописываем (чтобы не перезаписать)
            if current_group in groups:
                schedule = groups[current_group]
            else:
                schedule = []
                
            line = line[match.end():].strip()
            if not line:
                continue

        if not current_group:
            continue
            
        if "№ пары" in line or "Предмет" in line or "Преподаватель" in line or "Группа" in line:
            continue
            
        parts = re.split(r'\s+\d{1,2}\s+', line)
        clean_line = parts[0].strip()
        
        if len(clean_line) > 3 and not clean_line.isdigit():
            schedule.append(clean_line)

    if current_group and current_group not in groups:
        groups[current_group] = schedule
        
    return groups

def get_group_keyboard():
    if not download_pdf():
        return None
    
    groups_dict = parse_all_groups()
    if not groups_dict:
        return None
        
    buttons = []
    row = []
    for g in sorted(groups_dict.keys()):
        row.append(InlineKeyboardButton(text=g, callback_data=f"setgrp_{g}"))
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# --- Хэндлеры ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer("Привет! Я бот расписания. Напиши /today, чтобы получить расписание.")
    user_group = await get_user_group(message.from_user.id)
    if not user_group:
        await message.answer("Ты еще не выбрал группу! Напиши /setgroup")
    else:
        await message.answer(f"Твоя группа: <b>{user_group}</b>", parse_mode="HTML")

@dp.message(Command("setgroup"))
async def cmd_setgroup(message: Message):
    await message.answer("⏳ Скачиваю PDF и ищу все группы...")
    keyboard = get_group_keyboard()
    if not keyboard:
        await message.answer("❌ Не удалось скачать файл с сайта колледжа или найти группы. Попробуй позже.")
        return
    await message.answer("Выбери свою группу:", reply_markup=keyboard)

@dp.callback_query(F.data.startswith("setgrp_"))
async def on_group_selected(call: CallbackQuery):
    group_name = call.data.split("_")[1]
    await set_user_group(call.from_user.id, group_name)
    await call.message.edit_text(f"✅ Отлично! Твоя группа сохранена: <b>{group_name}</b>\nТеперь пиши /today", parse_mode="HTML")
    await call.answer()

@dp.message(Command("today"))
async def cmd_today(message: Message):
    user_group = await get_user_group(message.from_user.id)
    if not user_group:
        await message.answer("Сначала выбери группу! Напиши /setgroup")
        return
        
    await message.answer("⏳ Скачиваю свежий PDF...")
    if not download_pdf():
        await message.answer("❌ Не удалось скачать файл с сайта колледжа. Сайт может лежать. Попробуй позже.")
        return
        
    groups_dict = parse_all_groups()
    if user_group not in groups_dict:
        await message.answer(f"❌ В свежем PDF не нашлось группы {user_group}.")
        return
        
    schedule = groups_dict[user_group]
    if not schedule:
        await message.answer(f"Для группы {user_group} пар нет (или я их не разобрал).")
        return
        
    tomorrow = datetime.now() + timedelta(days=1)
    date_str = tomorrow.strftime("%d.%m.%Y")
    result = f"📅 <b>Расписание для {user_group} на завтра ({date_str})</b>\n\n" + "\n".join(schedule)
    
    change_btn = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Сменить группу", callback_data="change_group")]
    ])
    
    await message.answer(result, parse_mode="HTML", reply_markup=change_btn)

@dp.callback_query(F.data == "change_group")
async def on_change_group(call: CallbackQuery):
    await call.message.edit_text("⏳ Скачиваю PDF и ищу все группы...")
    keyboard = get_group_keyboard()
    if not keyboard:
        await call.message.edit_text("❌ Не удалось скачать файл с сайта колледжа. Попробуй позже.")
        return
    await call.message.edit_text("Выбери свою группу:", reply_markup=keyboard)
    await call.answer()

# --- Веб-сервер ---
app = Flask(__name__)

@app.route('/')
def home():
    return "Bot is running!"

def run_flask():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

async def main():
    await init_db()
    t = Thread(target=run_flask)
    t.start()
    print("Bot started...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
