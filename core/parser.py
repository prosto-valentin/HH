# core/parser.py
# -*- coding: utf-8 -*-
import asyncio
import re
import logging

logger = logging.getLogger(__name__)


def parse_salary(salary_text: str):
    if not salary_text:
        return None, None, "RUR"
    cleaned = salary_text.replace("\u00a0", " ").replace("\xa0", " ")
    numbers = re.findall(r"[\d]+(?:\s[\d]+)*", cleaned)
    numbers = [int(n.replace(" ", "")) for n in numbers if n.strip()]
    salary_from = salary_to = None
    if "от" in cleaned and "до" in cleaned and len(numbers) >= 2:
        salary_from, salary_to = numbers[0], numbers[1]
    elif "от" in cleaned and numbers:
        salary_from = numbers[0]
    elif "до" in cleaned and numbers:
        salary_to = numbers[0]
    elif len(numbers) == 2:
        salary_from, salary_to = numbers[0], numbers[1]
    elif len(numbers) == 1:
        salary_from = numbers[0]
    currency = "RUR"
    if "$" in salary_text:
        currency = "USD"
    elif "EUR" in salary_text or "€" in salary_text:
        currency = "EUR"
    return salary_from, salary_to, currency


def parse_experience(exp_text: str) -> str:
    if not exp_text:
        return "noExperience"
    if "Без опыта" in exp_text or "без опыта" in exp_text:
        return "noExperience"
    if "1" in exp_text and "3" in exp_text:
        return "between1And3"
    if "3" in exp_text and "6" in exp_text:
        return "between3And6"
    if "6" in exp_text:
        return "moreThan6"
    return "noExperience"


async def fetch_vacancy_details(context, vacancy_url: str) -> dict:
    page = None
    try:
        page = await context.new_page()
        await page.goto(vacancy_url, wait_until="domcontentloaded", timeout=20000)
        await asyncio.sleep(1.5)

        data = await page.evaluate("""() => {
            const qs = (sel) => {
                const el = document.querySelector(sel);
                return el ? el.innerText.trim() : "";
            };

            const title = qs("[data-qa='vacancy-title']") || qs("h1") || "";
            const company = qs("[data-qa='vacancy-company-name']") || "";
            const salary = qs("[data-qa='vacancy-salary']") || "";
            const experience = qs("[data-qa='vacancy-experience']") || "";
            const employment = qs("[data-qa='vacancy-view-employment-mode']") ||
                               qs("[data-qa='vacancy-view-employment-and-schedule']") || "";
            const city = qs("[data-qa='vacancy-view-location']") ||
                         qs("[data-qa='vacancy-view-raw-address']") || "";
            const description = qs("[data-qa='vacancy-description']") || "";

            return { title, company, salary, experience, employment, city, description };
        }""")

        salary_from, salary_to, currency = parse_salary(data.get("salary", ""))
        experience = parse_experience(data.get("experience", ""))

        employment_text = data.get("employment", "").lower()
        if "удалённо" in employment_text or "удаленно" in employment_text or "дистанционно" in employment_text:
            remote_type = "remote"
        elif "гибрид" in employment_text:
            remote_type = "hybrid"
        else:
            remote_type = "office"

        return {
            "external_id": vacancy_url.split("/vacancy/")[1].split("?")[0],
            "title": data.get("title", "").strip(),
            "company": data.get("company", "").strip(),
            "url": vacancy_url,
            "salary_from": salary_from,
            "salary_to": salary_to,
            "currency": currency,
            "experience": experience,
            "remote_type": remote_type,
            "city": data.get("city", "").strip(),
            "description": data.get("description", "").strip(),
        }
    except Exception as e:
        logger.warning(f"Ошибка при парсинге {vacancy_url}: {e}")
        return {}
    finally:
        if page:
            try:
                await page.close()
            except Exception:
                pass


async def collect_vacancies(profiles: list, browser_profile_path: str) -> list:
    from playwright.async_api import async_playwright

    results = []
    seen_ids = set()

    async with async_playwright() as p:
        try:
            context = await p.chromium.launch_persistent_context(
                user_data_dir=browser_profile_path,
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--disable-extensions",
                ],
                locale="ru-RU",
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
            )
        except Exception as e:
            logger.error(f"Не удалось запустить браузер: {e}")
            return results

        await context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )

        search_page = await context.new_page()

        for profile in profiles:
            keyword = profile.get("keyword", "маркетолог")
            area = profile.get("area", 1)
            logger.info(f"[parser] Ищем: {keyword}, регион: {area}")

            try:
                search_url = (
                    f"https://hh.ru/search/vacancy"
                    f"?text={keyword}&area={area}&items_on_page=20"
                )
                await search_page.goto(search_url, wait_until="domcontentloaded", timeout=25000)
                await asyncio.sleep(3)

                try:
                    await search_page.wait_for_selector(
                        "[data-qa='serp-item'], [data-qa='vacancy-serp__vacancy']",
                        timeout=8000
                    )
                except Exception:
                    logger.warning(f"[parser] Карточки не появились для '{keyword}'")

                vacancy_urls = await search_page.evaluate("""() => {
                    const links = Array.from(document.querySelectorAll(
                        "[data-qa='serp-item'] a[href*='/vacancy/'], " +
                        "[data-qa='vacancy-serp__vacancy'] a[href*='/vacancy/']"
                    ));
                    if (links.length === 0) {
                        return Array.from(document.querySelectorAll("a[href*='/vacancy/']"))
                            .map(a => a.href);
                    }
                    return links.map(a => a.href);
                }""")

                unique_urls = []
                for href in vacancy_urls:
                    if "adsrv.hh.ru" in href:
                        continue
                    m = re.search(r"/vacancy/(\d+)", href)
                    if m:
                        vid = m.group(1)
                        if vid not in seen_ids:
                            seen_ids.add(vid)
                            unique_urls.append(f"https://hh.ru/vacancy/{vid}")

                logger.info(f"[parser] '{keyword}': найдено уникальных URL: {len(unique_urls)}")

                for url in unique_urls[:15]:
                    await asyncio.sleep(1.5)
                    vacancy = await fetch_vacancy_details(context, url)
                    vacancy["keyword"] = keyword
                    if vacancy.get("title"):
                        results.append(vacancy)
                        logger.info(f"[parser]   OK: {vacancy['title']} — {vacancy['company']}")
                    else:
                        logger.warning(f"[parser]   Пропущено (нет заголовка): {url}")

            except Exception as e:
                logger.error(f"[parser] Ошибка поиска '{keyword}': {e}")

            await asyncio.sleep(2)

        try:
            await search_page.close()
        except Exception:
            pass
        await context.close()

    logger.info(f"[parser] Итого собрано: {len(results)}")
    return results