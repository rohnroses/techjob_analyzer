import asyncio
import json
import logging
from typing import AsyncIterator

from app.core.config import settings
from app.services.ai_prompts import SYSTEM_PROMPT
from app.services.skill_taxonomy import SKILL_CATEGORY_LABELS

from ._charts import build_chart_data
from ._client import client
from ._context import build_context, build_question_specific_context
from ._nlp import (
    _detect_answer_mode,
    _detect_category,
    _detect_chart_type,
    _detect_mentioned_skills,
    _is_hype_question,
    _is_related_question,
    _is_source_ambiguity_question,
    _is_speculative_question,
)
from ._prebuilt import (
    _build_hype_answer,
    _build_related_answer,
    _build_salary_gap_answer,
    _build_salary_histogram_answer,
    _build_source_answer,
    _build_speculative_answer,
    _build_structured_region_salary_answer,
    _build_top_median_salary_answer,
    _build_undervalued_answer,
)
from ._utils import _chunk_text, _postprocess_stream_chunk, _source_description

logger = logging.getLogger(__name__)

_CHART_SENTINEL = "\x00CHART\x00"

_MODE_HINTS = {
    "demand": "Сделай краткий обзор спроса и закончи практическим выводом.",
    "salary": "Сделай акцент на зарплатах, размере выборки и относительной разнице между лидерами.",
    "trend": "Сделай акцент на динамике по времени и объясни направление изменения.",
    "comparison": "Сделай сравнение по нескольким метрикам и выведи итог, кто сильнее по данным.",
    "hype": "Оцени признаки хайпа или перегрева осторожно: опирайся на спрос, динамику и размер выборки. Не делай категоричных выводов вроде 'пузыря точно нет' или 'пузырь точно есть'.",
    "category": "Сделай структурированный ответ по категориям, не смешивай язык, фреймворк и роль.",
    "region": "Сделай акцент на регионах, разнице между городами и распределении спроса.",
    "company": "Сделай акцент на работодателях, количестве вакансий и где есть зарплатные данные.",
    "experience": "Сделай акцент на распределении по уровню опыта и на том, какой уровень преобладает.",
    "employment": "Сделай акцент на формате занятости и на том, какой формат преобладает.",
}


async def _stream_prebuilt_text(text: str) -> AsyncIterator[str]:
    for chunk in _chunk_text(text, chunk_size=64):
        yield chunk
        await asyncio.sleep(0.08)


async def _stream_llm_text(prompt: str) -> AsyncIterator[str]:
    stream = await client.chat.completions.create(
        model=settings.GROQ_CHAT_MODEL,
        max_tokens=1024,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        stream=True,
    )
    async for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield _postprocess_stream_chunk(delta)


async def stream_answer(question: str, db, source: str = "all") -> AsyncIterator[str]:
    async def _emit_prebuilt(answer: str):
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"{_CHART_SENTINEL}{json.dumps(chart, ensure_ascii=False)}"

    if _is_hype_question(question):
        answer = await _build_hype_answer(db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    if _is_related_question(question):
        answer = await _build_related_answer(question, db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    if _is_source_ambiguity_question(question):
        answer = await _build_source_answer(question, db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    q_lower = question.lower()

    if _detect_chart_type(question) == "salary_histogram":
        answer = await _build_salary_histogram_answer(db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    if any(word in q_lower for word in ["разрыв", "gap", "отрыв", "между средней и медианной", "между средн", "между медиан"]):
        answer = await _build_salary_gap_answer(db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    if "медиан" in q_lower and any(word in q_lower for word in ["зарплат", "salary", "оплач"]):
        answer = await _build_top_median_salary_answer(db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    structured_region_salary = await _build_structured_region_salary_answer(question, db, source)
    if structured_region_salary is not None:
        async for chunk in _emit_prebuilt(structured_region_salary):
            yield chunk
        return

    if "недооцен" in q_lower:
        answer = await _build_undervalued_answer(db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    if _is_speculative_question(question):
        answer = await _build_speculative_answer(question, db, source)
        async for chunk in _emit_prebuilt(answer):
            yield chunk
        return

    context = await build_context(db, source)
    question_context = await build_question_specific_context(question, db, source)
    answer_mode = _detect_answer_mode(question)
    category = _detect_category(question)
    chart_type = _detect_chart_type(question)
    mentioned_skills = _detect_mentioned_skills(question)

    source_hint = f"Источник анализа: {_source_description(source)}."
    mentioned_skills_hint = (
        f"Упомянутые навыки: {', '.join(mentioned_skills)}."
        if mentioned_skills
        else "Упомянутые навыки: нет."
    )
    focus = (
        f"Категория фокуса: {SKILL_CATEGORY_LABELS[category]} ({category})."
        if category else
        "Категория фокуса: общая."
    )
    mode_hint = _MODE_HINTS.get(answer_mode, _MODE_HINTS["demand"])

    prompt = (
        f"{context}\n\n"
        f"{question_context}\n\n"
        f"{source_hint}\n"
        f"{mentioned_skills_hint}\n"
        f"Режим ответа: {answer_mode}.\n"
        f"{focus}\n"
        f"Тип графика: {chart_type}.\n"
        f"Инструкция: {mode_hint}\n"
        "Если вопрос про пузырь, перегрев, хайп, недооценённость или переоценённость, "
        "не подменяй его обычным рейтингом навыков. Сначала оцени размер сегмента, затем динамику, "
        "затем ограничение выборки, и только потом дай осторожный вывод.\n"
        "Сделай ответ компактным и user-friendly. Между разделами оставляй пустую строку. "
        "Используй короткие списки с маркером '•'. Не пиши всё одним полотном.\n\n"
        f"Вопрос: {question}"
    )

    async for chunk in _stream_llm_text(prompt):
        yield chunk

    chart = await build_chart_data(question, db, source)
    yield f"{_CHART_SENTINEL}{json.dumps(chart, ensure_ascii=False)}"
