import sys
import asyncio
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# -*- coding: utf-8 -*-
"""main.py — FastAPI + HTML-интерфейс JobPilot"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from sqlmodel import select
from sqlalchemy.ext.asyncio import AsyncSession
from core.database import init_db, async_session_factory
from core.models import Resume, SearchProfile, Vacancy, VacancyScore, CoverLetter, Application, JobRun
from core.orchestrator import run_scan
from core.apply_bot import get_bot, shutdown_bot
from core.scheduler import setup_scheduler
from core.config import settings
import json


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    setup_scheduler()
    yield
    await shutdown_bot()


app = FastAPI(title="JobPilot", lifespan=lifespan)

NAV = '''<nav style="background:#2563eb;color:white;padding:12px 24px;display:flex;gap:20px;align-items:center">
<strong>🤖 JobPilot</strong>
<a href="/" style="color:white;text-decoration:none">Главная</a>
<a href="/vacancies" style="color:white;text-decoration:none">Вакансии</a>
<a href="/resumes" style="color:white;text-decoration:none">Резюме</a>
<a href="/profiles" style="color:white;text-decoration:none">Профили</a>
<a href="/runs" style="color:white;text-decoration:none">Запуски</a>
</nav>'''

STYLE = '''<style>
body{font-family:Arial,sans-serif;margin:0;background:#f5f5f5;color:#333}
.container{max-width:1200px;margin:24px auto;padding:0 16px}
table{width:100%;border-collapse:collapse;background:white;border-radius:8px;box-shadow:0 1px 3px rgba(0,0,0,.1)}
th{background:#f8fafc;padding:12px;text-align:left;font-size:12px;color:#666;text-transform:uppercase}
td{padding:12px;border-top:1px solid #f0f0f0;font-size:13px}
.btn{background:#2563eb;color:white;border:none;padding:10px 20px;border-radius:6px;cursor:pointer;font-size:14px;margin:4px}
.btn:hover{background:#1d4ed8}
.btn.green{background:#16a34a}.btn.green:hover{background:#15803d}
.badge{padding:2px 8px;border-radius:12px;font-size:11px;font-weight:600}
.badge.ok,.badge.sent{background:#dcfce7;color:#166534}
.badge.error{background:#fee2e2;color:#991b1b}
.badge.new{background:#dbeafe;color:#1e40af}
.badge.scored{background:#e0e7ff;color:#3730a3}
.badge.running,.badge.warn{background:#fef9c3;color:#92400e}
.card{background:white;border-radius:8px;padding:20px;box-shadow:0 1px 3px rgba(0,0,0,.1);margin-bottom:16px}
h2{color:#1e293b}
textarea{width:100%;height:180px;padding:10px;border:1px solid #ddd;border-radius:6px;font-size:14px;box-sizing:border-box}
.meta{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:12px 0}
.meta-item{background:#f8fafc;padding:10px;border-radius:6px;font-size:13px}
.meta-item span{display:block;font-size:11px;color:#666;text-transform:uppercase;margin-bottom:4px}
</style>'''


async def db_all(session: AsyncSession, stmt):
    result = await session.execute(stmt)
    return result.scalars().all()


async def db_first(session: AsyncSession, stmt):
    result = await session.execute(stmt)
    return result.scalars().first()


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    async with async_session_factory() as session:
        vacancies = await db_all(session, select(Vacancy))
        runs = await db_all(session, select(JobRun).order_by(JobRun.started_at.desc()).limit(5))
        new_count = sum(1 for v in vacancies if v.status == "new")
        applied_list = await db_all(session, select(Application))

        rows = "\n".join(
            f'<tr><td>{r.started_at.strftime("%d.%m %H:%M")}</td>'
            f'<td><span class="badge {r.status}">{r.status}</span></td>'
            f'<td>{r.found_count}</td><td>{r.scored_count}</td>'
            f'<td style="font-size:11px;color:#666">{(r.log_text or "")[:100]}</td></tr>'
            for r in runs
        ) or '<tr><td colspan="5" style="text-align:center;color:#999;padding:40px">Запусков ещё не было. Нажмите «Запустить сейчас»</td></tr>'

        html = f"""<!DOCTYPE html><html lang="ru"><head>
<meta charset="UTF-8"><title>JobPilot</title>{STYLE}</head>
<body>{NAV}<div class="container">
<h2>📊 Дашборд</h2>
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:24px">
<div class="card"><div style="font-size:12px;color:#666;text-transform:uppercase">Вакансий</div><div style="font-size:32px;font-weight:700;color:#2563eb">{len(vacancies)}</div></div>
<div class="card"><div style="font-size:12px;color:#666;text-transform:uppercase">Новых</div><div style="font-size:32px;font-weight:700;color:#16a34a">{new_count}</div></div>
<div class="card"><div style="font-size:12px;color:#666;text-transform:uppercase">Откликов</div><div style="font-size:32px;font-weight:700;color:#7c3aed">{len(applied_list)}</div></div>
<div class="card"><div style="font-size:12px;color:#666;text-transform:uppercase">Запусков</div><div style="font-size:32px;font-weight:700;color:#0369a1">{len(runs)}</div></div>
</div>
<div style="margin-bottom:20px">
<button class="btn" onclick="runScan()">▶ Запустить сейчас</button>
<button class="btn" style="background:#6b7280" onclick="window.location='/api/open_login'">🔑 Войти на hh.ru</button>
</div>
<h3>Последние запуски</h3>
<table><tr><th>Время</th><th>Статус</th><th>Найдено</th><th>Оценено</th><th>Лог</th></tr>
{rows}</table>
</div>
<script>
async function runScan(){{
  const btn=document.querySelector('.btn');
  btn.disabled=true;btn.textContent='⏳ Сканирую...';
  const r=await fetch('/api/scan',{{method:'POST'}});
  const d=await r.json();
  alert('Готово! Найдено: '+(d.found_count||0)+', оценено: '+(d.scored_count||0));
  location.reload();
}}
</script></body></html>"""
    return HTMLResponse(html)


@app.get("/vacancies", response_class=HTMLResponse)
async def vacancies_page():
    async with async_session_factory() as session:
        vacs = await db_all(session, select(Vacancy).order_by(Vacancy.first_seen_at.desc()).limit(200))
        scores_all = await db_all(session, select(VacancyScore))
        scores = {}
        for s in scores_all:
            if s.vacancy_id not in scores or s.total_score > scores[s.vacancy_id].total_score:
                scores[s.vacancy_id] = s

        rows = ""
        for v in vacs:
            sc = scores.get(v.id)
            score_str = f'<b style="color:{"#16a34a" if (sc and sc.total_score >= 7) else "#2563eb"}">{sc.total_score if sc else "—"}</b>'
            sal = (f"{v.salary_from:,}–{v.salary_to:,} ₽" if v.salary_from and v.salary_to
                   else (f"от {v.salary_from:,} ₽" if v.salary_from else "не указана"))
            rows += (f'<tr><td><a href="/vacancy/{v.id}" style="color:#2563eb;text-decoration:none">{v.title}</a></td>'
                     f'<td>{v.company}</td><td>{sal}</td><td>{v.remote_type}</td>'
                     f'<td>{score_str}</td>'
                     f'<td><span style="background:#e0f2fe;padding:2px 8px;border-radius:12px;font-size:11px">{v.status}</span></td></tr>')
        if not rows:
            rows = '<tr><td colspan="6" style="text-align:center;color:#999;padding:40px">Вакансий пока нет. Запустите сканирование на главной странице</td></tr>'

        html = f"""<!DOCTYPE html><html lang="ru"><head>
<meta charset="UTF-8"><title>Вакансии</title>{STYLE}</head>
<body>{NAV}<div class="container">
<h2>💼 Вакансии ({len(vacs)})</h2>
<table><tr><th>Название</th><th>Компания</th><th>Зарплата</th><th>Формат</th><th>Балл</th><th>Статус</th></tr>
{rows}</table></div></body></html>"""
    return HTMLResponse(html)


@app.get("/vacancy/{vacancy_id}", response_class=HTMLResponse)
async def vacancy_detail(vacancy_id: int):
    async with async_session_factory() as session:
        vac = await session.get(Vacancy, vacancy_id)
        if not vac:
            raise HTTPException(404, "Вакансия не найдена")
        scores = await db_all(session, select(VacancyScore).where(VacancyScore.vacancy_id == vacancy_id))
        letter = await db_first(session, select(CoverLetter).where(CoverLetter.vacancy_id == vacancy_id).order_by(CoverLetter.version.desc()))

        sal = (f"{vac.salary_from:,}–{vac.salary_to:,} ₽" if vac.salary_from and vac.salary_to
               else (f"от {vac.salary_from:,} ₽" if vac.salary_from else "не указана"))
        letter_val = letter.text if letter else ""

        score_cards = "".join(
            f'<div style="background:#f8fafc;padding:12px;border-radius:6px;margin:4px 0">'
            f'<b>{s.recommended_resume}</b>: {s.total_score}/10 — {s.explanation}</div>'
            for s in sorted(scores, key=lambda x: -x.total_score)
        ) or "<p style='color:#999'>Оценка ещё не выполнена</p>"

        html = f"""<!DOCTYPE html><html lang="ru"><head>
<meta charset="UTF-8"><title>{vac.title}</title>{STYLE}</head>
<body>{NAV}<div class="container">
<div class="card">
<h2 style="margin:0 0 8px">{vac.title}</h2>
<div style="color:#666;font-size:14px">{vac.company} · <a href="{vac.source_url}" target="_blank" style="color:#2563eb">открыть на hh.ru</a></div>
<div class="meta">
<div class="meta-item"><span>Зарплата</span>{sal}</div>
<div class="meta-item"><span>Формат</span>{vac.remote_type}</div>
<div class="meta-item"><span>Опыт</span>{vac.experience or "не указан"}</div>
</div></div>
<div class="card"><h3>Оценки по резюме</h3>{score_cards}</div>
<div class="card">
<h3>Сопроводительное письмо</h3>
<textarea id="letter">{letter_val}</textarea>
<div style="margin-top:12px">
<button class="btn" onclick="genLetter({vacancy_id})">✨ Сгенерировать письмо</button>
<button class="btn green" onclick="applyNow({vacancy_id})">🚀 Откликнуться</button>
<button class="btn" style="background:#6b7280" onclick="saveLetter({vacancy_id})">💾 Сохранить</button>
</div>
<div id="result" style="margin-top:12px;font-size:14px;padding:8px;border-radius:4px"></div>
</div>
<div class="card"><h3>Описание вакансии</h3>
<div style="font-size:13px;line-height:1.6;white-space:pre-wrap;max-height:400px;overflow-y:auto">{vac.description_clean[:3000]}</div>
</div></div>
<script>
async function genLetter(id){{
  document.getElementById('result').style.background='#fef3c7';
  document.getElementById('result').innerHTML='⏳ Генерирую письмо...';
  const r=await fetch('/api/generate_letter',{{method:'POST',headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{vacancy_id:id}})}});
  const d=await r.json();
  document.getElementById('letter').value=d.text||'';
  document.getElementById('result').style.background='#dcfce7';
  document.getElementById('result').innerHTML='✅ Письмо сгенерировано';
}}
async function applyNow(id){{
  if(!confirm('Отправить отклик на hh.ru?')) return;
  document.getElementById('result').style.background='#fef3c7';
  document.getElementById('result').innerHTML='⏳ Отправляю отклик...';
  const letter=document.getElementById('letter').value;
  const r=await fetch('/api/apply',{{method:'POST',headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{vacancy_id:id,letter_text:letter}})}});
  const d=await r.json();
  document.getElementById('result').style.background=d.status==='sent'?'#dcfce7':'#fee2e2';
  document.getElementById('result').innerHTML=d.status==='sent'?'✅ Отклик отправлен!':'❌ '+d.message;
}}
async function saveLetter(id){{
  const text=document.getElementById('letter').value;
  await fetch('/api/save_letter',{{method:'POST',headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{vacancy_id:id,text:text}})}});
  document.getElementById('result').style.background='#e0f2fe';
  document.getElementById('result').innerHTML='💾 Сохранено';
}}
</script></body></html>"""
    return HTMLResponse(html)


@app.get("/resumes", response_class=HTMLResponse)
async def resumes_page():
    async with async_session_factory() as session:
        resumes = await db_all(session, select(Resume))
        rows = "\n".join(
            f'<tr><td>{r.name}</td><td>{r.target_role}</td>'
            f'<td>{"✅ ПО УМОЛЧАНИЮ" if r.is_default else ""}</td>'
            f'<td style="font-size:12px;color:#666">{r.summary[:120]}...</td></tr>'
            for r in resumes
        ) or '<tr><td colspan="4" style="text-align:center;color:#999;padding:40px">Резюме не загружены. Запустите <b>python seed_data.py</b></td></tr>'

        html = f"""<!DOCTYPE html><html lang="ru"><head>
<meta charset="UTF-8"><title>Резюме</title>{STYLE}</head>
<body>{NAV}<div class="container">
<h2>📄 Резюме ({len(resumes)})</h2>
<table><tr><th>Название</th><th>Целевая роль</th><th>По умолчанию</th><th>Описание</th></tr>
{rows}</table></div></body></html>"""
    return HTMLResponse(html)


@app.get("/profiles", response_class=HTMLResponse)
async def profiles_page():
    async with async_session_factory() as session:
        profiles = await db_all(session, select(SearchProfile))
        rows = "\n".join(
            f'<tr><td>{p.name}</td>'
            f'<td style="font-size:12px">{", ".join(json.loads(p.keywords_include))}</td>'
            f'<td>{"✅ Вкл" if p.enabled else "⛔ Выкл"}</td>'
            f'<td>{p.remote_mode or "любой"}</td></tr>'
            for p in profiles
        ) or '<tr><td colspan="4" style="text-align:center;color:#999;padding:40px">Профилей нет. Запустите <b>python seed_data.py</b></td></tr>'

        html = f"""<!DOCTYPE html><html lang="ru"><head>
<meta charset="UTF-8"><title>Профили</title>{STYLE}</head>
<body>{NAV}<div class="container">
<h2>🎯 Профили поиска ({len(profiles)})</h2>
<table><tr><th>Название</th><th>Ключевые слова</th><th>Статус</th><th>Формат</th></tr>
{rows}</table></div></body></html>"""
    return HTMLResponse(html)


@app.get("/runs", response_class=HTMLResponse)
async def runs_page():
    async with async_session_factory() as session:
        runs = await db_all(session, select(JobRun).order_by(JobRun.started_at.desc()).limit(50))
        rows = "\n".join(
            f'<tr><td>{r.started_at.strftime("%d.%m.%Y %H:%M")}</td>'
            f'<td><span class="badge {r.status}">{r.status}</span></td>'
            f'<td>{r.found_count}</td><td>{r.scored_count}</td>'
            f'<td style="font-size:11px;color:#666;max-width:400px">{(r.log_text or "")[:200]}</td></tr>'
            for r in runs
        ) or '<tr><td colspan="5" style="text-align:center;color:#999">Запусков пока не было</td></tr>'

        html = f"""<!DOCTYPE html><html lang="ru"><head>
<meta charset="UTF-8"><title>Запуски</title>{STYLE}</head>
<body>{NAV}<div class="container">
<h2>📋 История запусков</h2>
<table><tr><th>Время</th><th>Статус</th><th>Найдено</th><th>Оценено</th><th>Лог</th></tr>
{rows}</table></div></body></html>"""
    return HTMLResponse(html)


# ─── API ─────────────────────────────────────────────────────────────

@app.post("/api/scan")
async def api_scan():
    async with async_session_factory() as session:
        run = await run_scan(session, trigger="manual")
        return {"status": run.status, "found_count": run.found_count, "scored_count": run.scored_count, "log": run.log_text}


@app.post("/api/generate_letter")
async def api_generate_letter(data: dict):
    from core.letter_generator import generate_letter
    vacancy_id = data.get("vacancy_id")
    async with async_session_factory() as session:
        vac = await session.get(Vacancy, vacancy_id)
        if not vac:
            raise HTTPException(404, "Вакансия не найдена")
        scores = await db_all(session, select(VacancyScore).where(VacancyScore.vacancy_id == vacancy_id).order_by(VacancyScore.total_score.desc()))
        resume_id = scores[0].resume_id if scores else None
        if resume_id:
            resume = await session.get(Resume, resume_id)
        else:
            resume = await db_first(session, select(Resume).where(Resume.is_default == True))
            if not resume:
                resume = await db_first(session, select(Resume))
        if not resume:
            raise HTTPException(400, "Нет резюме. Запустите python seed_data.py")
        text = await generate_letter(vac, resume)
        existing = await db_first(session, select(CoverLetter).where(CoverLetter.vacancy_id == vacancy_id).order_by(CoverLetter.version.desc()))
        version = (existing.version + 1) if existing else 1
        letter = CoverLetter(vacancy_id=vac.id, resume_id=resume.id, text=text, version=version,
                             generated_by="ai" if settings.ai_enabled else "template")
        session.add(letter)
        await session.commit()
        return {"text": text, "resume": resume.name}


@app.post("/api/apply")
async def api_apply(data: dict):
    import datetime
    vacancy_id = data.get("vacancy_id")
    letter_text = data.get("letter_text", "")
    async with async_session_factory() as session:
        vac = await session.get(Vacancy, vacancy_id)
        if not vac:
            raise HTTPException(404, "Вакансия не найдена")
        try:
            bot = await get_bot()
            result, message = await bot.apply_to_vacancy(vac.source_url, letter_text)
            app_record = Application(
                vacancy_id=vac.id, resume_id=1,
                status=result, error_message=message,
                applied_at=datetime.datetime.utcnow(),
                playwright_result=result,
            )
            session.add(app_record)
            if result == "sent":
                vac.status = "applied"
            await session.commit()
            return {"status": result, "message": message}
        except Exception as e:
            return {"status": "error", "message": str(e)}


@app.post("/api/save_letter")
async def api_save_letter(data: dict):
    vacancy_id = data.get("vacancy_id")
    text = data.get("text", "")
    async with async_session_factory() as session:
        existing = await db_first(session, select(CoverLetter).where(CoverLetter.vacancy_id == vacancy_id).order_by(CoverLetter.version.desc()))
        if existing:
            existing.text = text
            existing.user_edited = True
            await session.commit()
        else:
            letter = CoverLetter(vacancy_id=vacancy_id, resume_id=1, text=text, user_edited=True)
            session.add(letter)
            await session.commit()
    return {"ok": True}


@app.get("/api/open_login")
async def api_open_login():
    try:
        bot = await get_bot()
        await bot.open_login_page()
        return HTMLResponse("<html><body style='font-family:Arial;padding:40px'><h2>🔑 Браузер открыт</h2><p>Войдите на hh.ru и вернитесь сюда.</p><a href='/'>← На главную</a></body></html>")
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/resumes")
async def create_resume(data: dict):
    async with async_session_factory() as session:
        resume = Resume(
            name=data["name"], target_role=data["target_role"],
            summary=data.get("summary", ""),
            skills=json.dumps(data.get("skills", []), ensure_ascii=False),
            achievements=json.dumps(data.get("achievements", []), ensure_ascii=False),
            stop_words=json.dumps(data.get("stop_words", []), ensure_ascii=False),
            priority_industries=json.dumps(data.get("priority_industries", []), ensure_ascii=False),
            full_text=data.get("full_text", ""),
            is_default=data.get("is_default", False),
        )
        session.add(resume)
        await session.commit()
        await session.refresh(resume)
        return {"id": resume.id, "name": resume.name}


@app.get("/api/resumes")
async def list_resumes():
    async with async_session_factory() as session:
        resumes = await db_all(session, select(Resume))
        return [{"id": r.id, "name": r.name, "target_role": r.target_role} for r in resumes]


@app.post("/api/profiles")
async def create_profile(data: dict):
    async with async_session_factory() as session:
        profile = SearchProfile(
            name=data["name"],
            keywords_include=json.dumps(data.get("keywords_include", []), ensure_ascii=False),
            keywords_exclude=json.dumps(data.get("keywords_exclude", []), ensure_ascii=False),
            salary_min=data.get("salary_min"),
            salary_max=data.get("salary_max"),
            experience_levels=json.dumps(data.get("experience_levels", []), ensure_ascii=False),
            employment_types=json.dumps(data.get("employment_types", []), ensure_ascii=False),
            remote_mode=data.get("remote_mode"),
            region_id=data.get("region_id", 113),
            enabled=data.get("enabled", True),
            search_in_title_only=data.get("search_in_title_only", True),
            only_with_salary=data.get("only_with_salary", False),
            days_period=data.get("days_period", 3),
        )
        session.add(profile)
        await session.commit()
        await session.refresh(profile)
        return {"id": profile.id, "name": profile.name}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=False)
