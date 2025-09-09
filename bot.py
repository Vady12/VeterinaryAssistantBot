import asyncio
import os
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, ContentType
from dotenv import load_dotenv

from engine import vet_engine_answer, detect_offtopic

load_dotenv()
BOT_TOKEN = os.getenv("TG_TOKEN")
assert BOT_TOKEN, "Положите TG_TOKEN в .env"

MEDIA_DIR = Path("media")
MEDIA_DIR.mkdir(exist_ok=True)

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

# Базовые "красные флаги" по крупным видам (можно расширять в engine.py)
RED_FLAGS = [
    # общий
    r"\b(судорог|конвульс|коллапс|не дышит|удуш|посинел|кровотеч|шок)\b",
    # КРС/МРС
    r"\b(вздутие рубц|вздут живот|блохинг|пенообразн|задержка мочи|не мочитс|паралич|послеродов(ой|ый)\s+парез|сильная хромота)\b",
    # свиноводство
    r"\b(внезапн(ая|ый)\s+смерт|высокая лихорадка|синюшн(ые|ость)\s+уш|геморраг)\b",
    # птица
    r"\b(массовая гибел|высокая летальн|синюшн(ый|ая)\s+гребень|резкое падение яйценоск)\b",
]

VET_KEYWORDS = [
    "критерии", "диагноз", "вет", "животн", "коров", "телен", "овц", "коза",
    "свин", "птиц", "кур", "индюш", "утк", "кот", "собак", "лошад",
    "мастит", "хромота", "диарея", "респираторн", "аборт", "падёж",
    "удой", "привес", "яйценоск", "рацион", "микотокс", "клещ", "паразит"
]

DISCLAIMER = (
    "\n\n_Это справочная информация и не заменяет очный осмотр. "
    "Следуйте локальным ветеринарным регламентам и процедурам биобезопасности._"
)

def has_red_flags(text: str) -> Optional[str]:
    t = text.lower()
    for pattern in RED_FLAGS:
        if re.search(pattern, t):
            return pattern
    return None

def looks_vet_topic(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in VET_KEYWORDS)

@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(
        "Привет! Я вет-ассистент.\n\n"
        "Пришлите симптомы и (опционально) фото/видео.\n"
        "Полезно указать: вид/группа, возраст, длительность, температура, массовость, изменения рациона.\n"
        "Фото можете прислать отдельным сообщением — я свяжу его с последним кейсом."
    )

@dp.message(F.content_type == ContentType.PHOTO)
async def handle_photo(m: Message):
    # сохранить самое крупное фото
    ph = m.photo[-1]
    file = await bot.get_file(ph.file_id)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    fname = MEDIA_DIR / f"{m.from_user.id}_{ts}_{ph.file_unique_id}.jpg"
    await bot.download_file(file.file_path, destination=fname)
    await m.reply(
        "Фото получено. Я учту его при анализе ближайшего сообщения с симптомами.\n"
        "P.S. Для полноценного анализа опишите симптомы текстом."
    )

@dp.message(F.content_type == ContentType.TEXT)
async def handle_text(m: Message):
    text = (m.text or "").strip()
    if not text:
        return

    # Доменный фильтр: только ветеринария
    if detect_offtopic(text) or (not looks_vet_topic(text) and len(text) < 12):
        await m.reply("Отвечаю только на вопросы по ветеринарии животных. "
                      "Опишите, пожалуйста, симптомы у животного(ых).")
        return

    # Красные флаги → неотложка
    rf = has_red_flags(text)
    if rf:
        await m.reply(
            "Похоже на **неотложный случай**. Рекомендую **срочно** организовать очный осмотр/доставку в клинику.\n"
            "Причины: обнаружены признаки из списка «красных флагов» (угроза жизни/распространения).\n"
            "Пока ожидаете: изолируйте животное(ых), обеспечьте доступ к воде, соблюдайте биобезопасность."
            + DISCLAIMER,
            parse_mode="Markdown"
        )
        return

    # Основной ответ (шаблон + эвристики; при наличии локальной модели — engine вызовет её)
    answer = await vet_engine_answer(
        user_id=m.from_user.id,
        text=text,
        media_dir=str(MEDIA_DIR)
    )
    await m.reply(answer + DISCLAIMER, parse_mode="Markdown")

async def main():
    print("Bot is starting...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
