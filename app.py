import os, re, asyncio, requests
from datetime import datetime, timedelta
import pdfplumber
from aiogram import Bot, Dispatcher
from aiogram.types import Message
from aiogram.filters import Command
from flask import Flask
from threading import Thread

# Токен будет браться из настроек хостинга (Environment Variables)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
PDF_URL = "https://college-dimtex-r73.gosweb.gosuslugi.ru/netcat_files/22/4/S_izmeneniya.pdf"
PDF_FILE = "schedule.pdf"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- Парсинг ---
def download_pdf():
    try:
        response = requests.get(PDF_URL, timeout=10)
        response.raise_for_status()
        with open(PDF_FILE, 'wb') as f:
            f.write(response.content)
        return True
    except Exception as e:
        print(f"Ошибка скачивания: {e}")
        return False

def extract_m11():
    if not os.path.exists(PDF_FILE):
        return "Файл не найден!"
    text = ""
    with pdfplumber.open(PDF_FILE) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    lines = text.split('\n')
    start_idx = -1
    for i, line in enumerate(lines):
        if "Группа" in line and ("М-11" in line or "M-11" in line):
            start_idx = i
            break
    if start_idx == -1:
        return "Группу М-11 не нашел в PDF."
    schedule = []
    for line in lines[start_idx + 1:]:
        if "Группа" in line:
            break
        if "№ пары" in line or "Предмет" in line:
            continue
        parts = re.split(r'\s+\d{1,2}\s+', line)
        clean_line = parts[0].strip()
        if len(clean_line) > 3 and not clean_line.isdigit():
            schedule.append(clean_line)
    if not schedule:
        return "Группа найдена, но пары не распознались."
    
    tomorrow = datetime.now() + timedelta(days=1)
    date_str = tomorrow.strftime("%d.%m.%Y")
    return f"📅 <b>Расписание для М-11 на завтра ({date_str})</b>\n\n" + "\n".join(schedule)

# --- Бот ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer("Привет! Пиши /today для расписания.")

@dp.message(Command("today"))
async def cmd_today(message: Message):
    await message.answer("⏳ Скачиваю свежий PDF...")
    if not download_pdf():
        await message.answer("❌ Не удалось скачать файл.")
        return
    await message.answer("⏳ Читаю PDF...")
    try:
        result = extract_m11()
        await message.answer(result, parse_mode="HTML")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

# --- Веб-сервер для хостинга ---
app = Flask(__name__)

@app.route('/')
def home():
    return "Bot is running!"

def run_flask():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

# --- Запуск ---
  if __name__ == "__main__":
    t = Thread(target=run_flask)
    t.start()
    print("Bot started...")
    asyncio.run(dp.start_polling(bot))
