"""scorer.py — скоринг соответствия вакансии (0–10)"""
import json, re
from typing import Dict, Tuple
from core.models import Vacancy, Resume
from core.config import settings

WEIGHTS = {
    "role": 2.0, "skills": 2.0, "experience": 1.5,
    "industry": 1.0, "salary": 1.0, "format": 1.0, "semantic": 1.5,
}


def _score_role(vacancy_title, resume_role, resume_keywords) -> Tuple[float, str]:
    vt = vacancy_title.lower()
    rt = resume_role.lower()
    if rt in vt or any(kw.lower() in vt for kw in resume_keywords[:5]):
        return 2.0, "Прямое совпадение роли"
    rt_words = set(rt.split())
    vt_words = set(re.sub(r"[^а-яёa-z\s]", " ", vt).split())
    overlap = len(rt_words & vt_words) / max(len(rt_words), 1)
    if overlap >= 0.5:
        return 1.5, f"Частичное совпадение роли ({int(overlap*100)}%)"
    if overlap >= 0.25:
        return 1.0, "Слабое совпадение роли"
    return 0.3, "Роль существенно отличается"


def _score_skills(vacancy_skills, vacancy_desc, resume_skills) -> Tuple[float, str]:
    if not resume_skills:
        return 1.0, "Навыки не заданы"
    rs_lower = [s.lower() for s in resume_skills]
    vd_lower = vacancy_desc.lower()
    matched = [rs for rs in rs_lower if rs in vd_lower or any(rs in vs.lower() for vs in vacancy_skills)]
    ratio = len(matched) / len(rs_lower)
    if ratio >= 0.7:
        return 2.0, f"Совпадение навыков: {len(matched)}/{len(rs_lower)}"
    if ratio >= 0.5:
        return 1.5, f"Хорошее совпадение: {len(matched)}/{len(rs_lower)}"
    if ratio >= 0.3:
        return 1.0, f"Частичное совпадение: {len(matched)}/{len(rs_lower)}"
    return 0.3, f"Слабое совпадение навыков: {len(matched)}/{len(rs_lower)}"


def _score_experience(vacancy_exp, resume_summary) -> Tuple[float, str]:
    ve = vacancy_exp.lower()
    rs = resume_summary.lower()
    if "без опыта" in ve or "нет опыта" in ve:
        return 1.5, "Без требований к опыту"
    if "от 1" in ve or "1–3" in ve or "1-3" in ve:
        return 1.5, "Требуется 1–3 года"
    if "от 3" in ve or "3–6" in ve or "3-6" in ve:
        years = re.findall(r"(\d+)\s*(?:лет|год)", rs)
        if years and max(int(y) for y in years) >= 3:
            return 1.5, "Опыт 3–6 лет — соответствует"
        return 0.8, "Требуется 3–6 лет — требует уточнения"
    if "от 6" in ve or "более 6" in ve:
        years = re.findall(r"(\d+)\s*(?:лет|год)", rs)
        if years and max(int(y) for y in years) >= 6:
            return 1.5, "Опыт 6+ лет — соответствует"
        return 0.4, "Требуется 6+ лет — риск"
    return 1.2, "Требования к опыту неопределённые"


def _score_salary(sal_from, sal_to, resume_summary) -> Tuple[float, str]:
    if not sal_from and not sal_to:
        return 0.5, "Зарплата не указана"
    nums = re.findall(r"(\d{2,3})\s*[кk]", resume_summary.lower())
    if not nums:
        nums = re.findall(r"(\d{4,6})", resume_summary)
    if not nums:
        mid = ((sal_from or 0) + (sal_to or 0)) / (2 if sal_from and sal_to else 1) or sal_from or sal_to or 0
        return (0.8 if mid >= 80000 else 0.6), f"Зарплата от {int(mid):,} ₽ (ожидания не заданы)"
    expected = max(int(n) * (1000 if int(n) < 999 else 1) for n in nums)
    mid = ((sal_from or 0) + (sal_to or 0)) / (2 if sal_from and sal_to else 1) or sal_from or sal_to or 0
    if mid >= expected * 0.85:
        return 1.0, f"Зарплата соответствует (~{int(mid):,} ₽)"
    if mid >= expected * 0.6:
        return 0.6, f"Зарплата ниже ожиданий ({int(mid):,} vs {expected:,} ₽)"
    return 0.2, "Зарплата существенно ниже ожиданий"


def _score_format(vacancy_remote, resume_summary) -> Tuple[float, str]:
    rs = resume_summary.lower()
    prefers_remote = "удалённ" in rs or "remote" in rs or "дистанци" in rs
    if vacancy_remote == "remote":
        return 1.0, "Удалённый формат"
    if vacancy_remote == "hybrid":
        return 0.7, "Гибридный формат"
    if prefers_remote and vacancy_remote == "office":
        return 0.0, "Офис — предпочтение удалённой работы"
    return 0.8, "Офисный формат"


def _score_semantic(vacancy_text, resume_text) -> Tuple[float, str]:
    if not vacancy_text or not resume_text:
        return 0.8, "Семантический анализ пропущен"
    def tokenize(t):
        return set(w for w in re.sub(r"[^а-яёa-z0-9\s]", " ", t.lower()).split() if len(w) > 3)
    vt = tokenize(vacancy_text[:3000])
    rt = tokenize(resume_text[:3000])
    if not vt or not rt:
        return 0.8, "Недостаточно текста"
    jaccard = len(vt & rt) / len(vt | rt)
    if jaccard >= 0.25:
        return 1.5, f"Высокое сходство ({int(jaccard*100)}%)"
    if jaccard >= 0.12:
        return 1.1, f"Среднее сходство ({int(jaccard*100)}%)"
    return 0.6, f"Слабое сходство ({int(jaccard*100)}%)"


def _check_stop_words(vacancy_title, vacancy_desc, stop_words) -> Tuple[float, str]:
    combined = (vacancy_title + " " + vacancy_desc).lower()
    hit = [sw for sw in stop_words if sw.lower() in combined]
    if hit:
        return -min(len(hit) * 1.0, 2.0), f"Стоп-слова: {', '.join(hit)}"
    return 0.0, ""


def calculate_score(vacancy: Vacancy, resume: Resume) -> Dict:
    rs_skills = resume.skills_list()
    rs_summary = resume.full_text or resume.summary
    resume_keywords = [resume.target_role] + rs_skills[:10]
    v_skills = vacancy.skills_list()
    v_desc = vacancy.description_clean

    r_role, note_role = _score_role(vacancy.title, resume.target_role, resume_keywords)
    r_skills, note_skills = _score_skills(v_skills, v_desc, rs_skills)
    r_exp, note_exp = _score_experience(vacancy.experience, rs_summary)
    r_sal, note_sal = _score_salary(vacancy.salary_from or 0, vacancy.salary_to or 0, rs_summary)
    r_fmt, note_fmt = _score_format(vacancy.remote_type, rs_summary)
    r_sem, note_sem = _score_semantic(v_desc, rs_summary)
    r_pen, note_pen = _check_stop_words(vacancy.title, v_desc, json.loads(resume.stop_words))

    r_ind, note_ind = 0.7, "Индустрия — нейтрально"
    for pi in json.loads(resume.priority_industries):
        if pi.lower() in v_desc.lower():
            r_ind, note_ind = 1.0, f"Приоритетная индустрия: {pi}"
            break

    breakdown = {
        "role":       {"value": round(r_role, 2),   "max": WEIGHTS["role"],       "note": note_role},
        "skills":     {"value": round(r_skills, 2), "max": WEIGHTS["skills"],     "note": note_skills},
        "experience": {"value": round(r_exp, 2),    "max": WEIGHTS["experience"], "note": note_exp},
        "industry":   {"value": round(r_ind, 2),    "max": WEIGHTS["industry"],   "note": note_ind},
        "salary":     {"value": round(r_sal, 2),    "max": WEIGHTS["salary"],     "note": note_sal},
        "format":     {"value": round(r_fmt, 2),    "max": WEIGHTS["format"],     "note": note_fmt},
        "semantic":   {"value": round(r_sem, 2),    "max": WEIGHTS["semantic"],   "note": note_sem},
        "penalty":    {"value": round(r_pen, 2),    "max": 0,                     "note": note_pen},
    }

    raw = sum([r_role, r_skills, r_exp, r_ind, r_sal, r_fmt, r_sem]) + r_pen
    total = round(max(0.0, min(10.0, raw)), 1)

    positives = [v["note"] for k, v in breakdown.items() if k != "penalty" and v["value"] >= v["max"] * 0.75]
    negatives = [v["note"] for k, v in breakdown.items() if k != "penalty" and v["value"] < v["max"] * 0.4]
    if note_pen:
        negatives.append(note_pen)

    parts = []
    if positives:
        parts.append("✅ " + " · ".join(positives[:3]))
    if negatives:
        parts.append("⚠️ " + " · ".join(negatives[:2]))
    explanation = " | ".join(parts) or "Стандартная оценка"

    return {
        "total_score": total,
        "score_breakdown": json.dumps(breakdown, ensure_ascii=False),
        "explanation": explanation,
        "recommended_resume": resume.name,
    }


async def enrich_score_with_llm(vacancy_title, vacancy_desc, resume_summary, base_score, base_explanation) -> str:
    if not settings.ai_enabled:
        return base_explanation
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        prompt = (
            f"Ты карьерный консультант. Вакансия: {vacancy_title}\n"
            f"Описание (600 симв): {vacancy_desc[:600]}\n"
            f"Резюме (500 симв): {resume_summary[:500]}\n"
            f"Оценка: {base_score}/10. Предварительно: {base_explanation}\n"
            f"Напиши 1-2 предложения: что совпадает, что риск. Русский язык, без вводных."
        )
        resp = await client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200, temperature=0.3,
        )
        return resp.choices[0].message.content.strip()
    except Exception:
        return base_explanation
