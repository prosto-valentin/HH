"""letter_generator.py — генерация сопроводительных писем"""
import json, re
from typing import Optional
from core.models import Vacancy, Resume
from core.config import settings

TEMPLATES = {
    "standard": """Добрый день!\n\nМеня заинтересовала ваша вакансия {vacancy_title}.\n\n{skills_paragraph}\n\n{achievement_paragraph}\n\n{format_note}Буду рад обсудить детали.\n\nС уважением""",
    "short": """Добрый день!\n\nОткликаюсь на вакансию {vacancy_title}. {skills_paragraph}\n{achievement_paragraph}\nГотов к диалогу.""",
    "achievement": """Добрый день!\n\nВаша вакансия {vacancy_title} полностью соответствует моему опыту.\n\nКлючевые результаты:\n{achievements_list}\n\n{skills_paragraph}\n\nГотов обсудить детали.""",
}


def _build_skills_paragraph(vacancy: Vacancy, resume: Resume) -> str:
    rs_skills = resume.skills_list()
    vs_skills = vacancy.skills_list()
    v_desc = vacancy.description_clean.lower()
    relevant = [s for s in rs_skills if s.lower() in v_desc or any(s.lower() in vs.lower() for vs in vs_skills)][:5]
    if not relevant and rs_skills:
        relevant = rs_skills[:4]
    return f"Из вашего стека я работаю с: {', '.join(relevant)}." if relevant else "Мои ключевые навыки релевантны вашим требованиям."


def _build_achievement_paragraph(resume: Resume, vacancy: Vacancy) -> str:
    achievements = resume.achievements_list()
    if not achievements:
        return ""
    return f"В предыдущих проектах: {achievements[0]}"


def _build_achievements_list(resume: Resume) -> str:
    achievements = resume.achievements_list()
    if not achievements:
        return "— опыт соответствует требованиям вакансии"
    return "\n".join(f"— {a}" for a in achievements[:3])


def _format_note(vacancy: Vacancy) -> str:
    return "Работаю удалённо, готов к полной занятости. " if vacancy.remote_type == "remote" else ""


def generate_template_letter(vacancy: Vacancy, resume: Resume, tone: str = "standard") -> str:
    template = TEMPLATES.get(tone, TEMPLATES["standard"])
    text = template.format(
        vacancy_title=vacancy.title,
        skills_paragraph=_build_skills_paragraph(vacancy, resume),
        achievement_paragraph=_build_achievement_paragraph(resume, vacancy),
        achievements_list=_build_achievements_list(resume),
        format_note=_format_note(vacancy),
    ).strip()
    return re.sub(r"\n{3,}", "\n\n", text)


async def generate_ai_letter(vacancy: Vacancy, resume: Resume, tone: str = "standard", score_explanation: str = "") -> str:
    if not settings.ai_enabled:
        return generate_template_letter(vacancy, resume, tone)
    tone_instructions = {
        "standard": "Деловое письмо, 3-4 абзаца, 600-900 символов.",
        "short": "Краткое, 2-3 предложения, до 300 символов.",
        "achievement": "Акцент на 2-3 достижениях с цифрами, 4-5 абзацев.",
    }
    prompt = f"""Ты — карьерный консультант. Напиши сопроводительное письмо на русском языке.

ВАКАНСИЯ: {vacancy.title}
Компания: {vacancy.company} | Формат: {vacancy.remote_type}
Описание (800 симв): {vacancy.description_clean[:800]}
Навыки: {", ".join(vacancy.skills_list()[:10])}

РЕЗЮМЕ:
Роль: {resume.target_role}
Навыки: {", ".join(resume.skills_list()[:12])}
Достижения: {chr(10).join(resume.achievements_list()[:3])}
О себе: {resume.summary[:400]}

ТРЕБОВАНИЯ:
- {tone_instructions.get(tone, tone_instructions["standard"])}
- Только факты из резюме — ничего не выдумывай
- Подчеркни 2-3 наиболее релевантных навыка
- Деловой живой язык, без канцелярита
- Начни с приветствия, заканчивай готовностью обсудить
- Не пиши "Меня зовут X" и "идеально подхожу"

Только текст письма."""
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        resp = await client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=600, temperature=0.7,
        )
        return resp.choices[0].message.content.strip()
    except Exception:
        return generate_template_letter(vacancy, resume, tone)


async def generate_letter(vacancy: Vacancy, resume: Resume, tone: str = "standard", score_explanation: str = "") -> str:
    if settings.ai_enabled:
        return await generate_ai_letter(vacancy, resume, tone, score_explanation)
    return generate_template_letter(vacancy, resume, tone)
