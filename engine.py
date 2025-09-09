from __future__ import annotations
import re
from pathlib import Path
from typing import Dict
from providers.gigachat_client import chat_completion, upload_file

# --- фильтр «не по теме» для бота ---
OFFTOPIC_TRIGGERS = [r"\b(налог|биткоин|крипт|брокер|юридич|челове|политик)\b"]

def detect_offtopic(text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in OFFTOPIC_TRIGGERS)

# --- немного эвристик для вида (только для контекста промпта) ---
SPECIES_HINTS = {
    r"\b(корова|нетель|тёлк|бык|телен)\w*": "КРС",
    r"\b(овца|ягн|коза|козл)\w*": "МРС",
    r"\b(свин|порося)\w*": "Свиньи",
    r"\b(кур|петух|бройлер|индюш|утк|гуся|птиц)\w*": "Птица",
    r"\b(лошад|жереб)\w*": "Лошади",
    r"\b(кот|кошка|собак|пёс)\w*": "Мелкие",
}
def _species_guess(text: str) -> str:
    t = text.lower()
    for pat, sp in SPECIES_HINTS.items():
        if re.search(pat, t):
            return sp
    return "Не указан"

# --- системные правила (жёстко «только ветеринария») ---
SYSTEM_RULES = (
    "Ты — ветеринарный инфо-ассистент для фермерских хозяйств. "
    "Отвечай ТОЛЬКО по ветеринарии животных. Не давай окончательных диагнозов и рецептурных дозировок. "
    "Дай краткий дифференциальный ряд (3–5 пунктов), безопасные первичные действия и список анализов/проб. "
    "При красных флагах — рекомендовать срочное очное обращение. Если вопрос не по теме — вежливо откажись."
)

def _latest_user_image_path(media_dir: str, user_id: int) -> str | None:
    imgs = sorted(Path(media_dir).glob(f"{user_id}_*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    return str(imgs[0]) if imgs else None

async def vet_engine_answer(user_id: int, text: str, media_dir: str) -> str:
    """Единственный путь: обращаемся к GigaChat. Без локальных/других моделей."""
    species = _species_guess(text)
    prompt = (
        f"Вид/группа: {species}. Текст пользователя:\n{text}\n\n"
        "Формат ответа: 1) Возможные направления (не диагноз); 2) Что проверить сейчас; "
        "3) Какие пробы/исследования обсудить; 4) Когда срочно очно осматривать. Кратко."
    )

    # Подготовим вложение (если фото есть)
    attachments = []
    img_path = _latest_user_image_path(media_dir, user_id)
    if img_path:
        try:
            file_id = upload_file(img_path)  # POST /files
            attachments = [file_id]
        except Exception:
            # если файл не загрузился — идём без фото
            attachments = []

    try:
        answer = chat_completion(prompt, attachments=attachments, system=SYSTEM_RULES)
        tag = "**Анализ (с фото):**" if attachments else "**Анализ:**"
        return f"{tag}\n{answer}"
    except Exception as e:
        # Если GigaChat недоступен/ошибка — вернём короткое безопасное сообщение
        return ("_Не удалось получить ответ от сервера. Проверьте доступ/токен. "
                "Повторите попытку позже._")
