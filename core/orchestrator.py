"""orchestrator.py — оркестратор: сканирование, сохранение, базовый скоринг"""
import json
from datetime import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from core.models import SearchProfile, Resume, Vacancy, VacancyScore, JobRun
from core.parser import collect_vacancies
from core.scorer import calculate_score
from core.config import settings
from core.notifier import send_telegram


async def run_scan(session: AsyncSession, profile_id: Optional[int] = None, trigger: str = "scheduled") -> JobRun:
    run = JobRun(trigger=trigger, profile_id=profile_id)
    session.add(run)
    await session.commit()
    await session.refresh(run)

    log_lines = []

    try:
        if profile_id:
            stmt = select(SearchProfile).where(
                SearchProfile.id == profile_id,
                SearchProfile.enabled == True
            )
        else:
            stmt = select(SearchProfile).where(SearchProfile.enabled == True)

        profiles = (await session.execute(stmt)).scalars().all()

        if not profiles:
            run.status = "warn"
            run.log_text = "Нет активных профилей поиска"
            run.finished_at = datetime.utcnow()
            await session.commit()
            return run

        known_ids = set(
            (await session.execute(select(Vacancy.external_id))).scalars().all()
        )
        all_resumes = (await session.execute(select(Resume))).scalars().all()

        log_lines.append(
            f"Профилей: {len(profiles)}, резюме: {len(all_resumes)}, известных вакансий: {len(known_ids)}"
        )

        parser_profiles = []
        for profile in profiles:
            try:
                keywords = json.loads(profile.keywords_include) if profile.keywords_include else []
            except Exception:
                keywords = []

            if not keywords:
                keywords = [profile.name]

            for keyword in keywords:
                parser_profiles.append({
                    "keyword": keyword,
                    "area": getattr(profile, "region_id", 1) or 1,
                    "profile_id": profile.id,
                    "profile_name": profile.name,
                })

        log_lines.append(f"Запросов к hh.ru: {len(parser_profiles)}")

        raw_vacancies = await collect_vacancies(
            parser_profiles,
            settings.chromium_profile_dir
        )

        new_vacancies = [
            rv for rv in raw_vacancies
            if rv.get("external_id") not in known_ids
        ]

        log_lines.append(
            f"Всего найдено: {len(raw_vacancies)}, новых: {len(new_vacancies)}"
        )

        keyword_to_profile = {}
        for profile in profiles:
            try:
                keywords = json.loads(profile.keywords_include) if profile.keywords_include else []
            except Exception:
                keywords = []

            for kw in (keywords if keywords else [profile.name]):
                keyword_to_profile[kw] = profile.id

        total_found = 0
        total_scored = 0

        for rv in new_vacancies:
            try:
                profile_id_for_vac = keyword_to_profile.get(
                    rv.get("keyword"),
                    profiles[0].id
                )

                vac = Vacancy(
                    external_id=rv["external_id"],
                    source_url=rv.get("url", f"https://hh.ru/vacancy/{rv['external_id']}"),
                    title=rv.get("title", ""),
                    company=rv.get("company", ""),
                    city=rv.get("city", ""),
                    salary_from=rv.get("salary_from"),
                    salary_to=rv.get("salary_to"),
                    currency=rv.get("currency", "RUR"),
                    experience=rv.get("experience", ""),
                    employment_type=rv.get("employment_type", ""),
                    remote_type=rv.get("remote_type", ""),
                    published_at=rv.get("published_at"),
                    description_raw=rv.get("description", ""),
                    description_clean=rv.get("description", ""),
                    skills_extracted="[]",
                    profile_id=profile_id_for_vac,
                    status="new",
                )

                session.add(vac)
                await session.commit()
                await session.refresh(vac)

                known_ids.add(rv["external_id"])
                total_found += 1
                log_lines.append(f"+ {vac.title} — {vac.company}")

                if all_resumes:
                    best_score = None

                    for resume in all_resumes:
                        try:
                            score_data = calculate_score(vac, resume)

                            score_obj = VacancyScore(
                                vacancy_id=vac.id,
                                resume_id=resume.id,
                                total_score=score_data["total_score"],
                                score_breakdown=score_data.get("score_breakdown", "{}"),
                                explanation=score_data.get("explanation", ""),
                                recommended_resume=resume.name,
                            )
                            session.add(score_obj)

                            if best_score is None or score_data["total_score"] > best_score:
                                best_score = score_data["total_score"]

                        except Exception as e:
                            log_lines.append(f"  Скоринг ошибка ({resume.name}): {str(e)[:120]}")

                    await session.commit()
                    vac.status = "scored"
                    await session.commit()
                    total_scored += 1

            except Exception as e:
                log_lines.append(f"Ошибка сохранения {rv.get('external_id')}: {str(e)[:200]}")
                try:
                    await session.rollback()
                except Exception:
                    pass

        run.found_count = total_found
        run.parsed_count = total_found
        run.scored_count = total_scored
        run.status = "ok"
        run.log_text = "\n".join(log_lines)
        run.finished_at = datetime.utcnow()
        await session.commit()

        if total_found > 0:
            try:
                await send_telegram(
                    f"Сканирование завершено\nНайдено: {total_found} | Оценено: {total_scored}"
                )
            except Exception:
                pass

    except Exception as e:
        import traceback
        run.status = "error"
        run.log_text = f"Критическая ошибка: {e}\n{traceback.format_exc()}"
        run.finished_at = datetime.utcnow()
        try:
            await session.commit()
        except Exception:
            pass

    return run