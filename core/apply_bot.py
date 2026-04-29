"""
apply_bot.py — браузерная автоматизация откликов через Playwright
Использует persistent browser profile — пароль НЕ хранится
ИСПРАВЛЕНО: launch_persistent_context вместо new_context(user_data_dir=...)
"""
import asyncio, re, time
from typing import Optional, Tuple
from pathlib import Path
from core.config import settings

RESULT_SENT = "sent"
RESULT_TEST_REQUIRED = "test_required"
RESULT_COVER_REQUIRED = "cover_letter_required"
RESULT_EXTRA_STEPS = "extra_steps"
RESULT_NO_BUTTON = "no_apply_button"
RESULT_CAPTCHA = "captcha_required"
RESULT_NOT_AUTHORIZED = "not_authorized"
RESULT_UNKNOWN = "unknown"
RESULT_ERROR = "error"


class HHApplyBot:
    def __init__(self):
        self._playwright = None
        self._context = None
        self._page = None
        self.profile_dir = Path(settings.chromium_profile_dir).resolve()
        self.profile_dir.mkdir(parents=True, exist_ok=True)

    async def start(self):
        from playwright.async_api import async_playwright
        self._playwright = await async_playwright().start()
        # ИСПРАВЛЕНИЕ: launch_persistent_context сохраняет сессию hh.ru
        self._context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_dir),
            headless=not settings.browser_headful,
            args=["--no-first-run", "--disable-blink-features=AutomationControlled"],
            viewport={"width": 1366, "height": 768},
            locale="ru-RU",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        self._page = await self._context.new_page()

    async def stop(self):
        if self._context:
            await self._context.close()
        if self._playwright:
            await self._playwright.stop()

    async def check_auth(self) -> bool:
        if not self._page:
            return False
        try:
            await self._page.goto("https://hh.ru/", wait_until="domcontentloaded", timeout=15000)
            login_btn = self._page.locator('a[data-qa="login"]')
            return await login_btn.count() == 0
        except Exception:
            return False

    async def open_login_page(self):
        await self._page.goto("https://hh.ru/account/login", wait_until="domcontentloaded")

    async def wait_for_login(self, timeout_sec: int = 120) -> bool:
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if await self.check_auth():
                return True
            await asyncio.sleep(2)
        return False

    async def apply_to_vacancy(
        self,
        vacancy_url: str,
        letter_text: str,
        resume_name: Optional[str] = None,
    ) -> Tuple[str, str]:
        if not self._page:
            return RESULT_ERROR, "Браузер не запущен"
        if not await self.check_auth():
            return RESULT_NOT_AUTHORIZED, "Не авторизован на hh.ru — войдите вручную"
        try:
            await self._page.goto(vacancy_url, wait_until="domcontentloaded", timeout=30000)
            await self._page.wait_for_timeout(1500)
            if await self._is_captcha():
                return RESULT_CAPTCHA, "hh.ru показал CAPTCHA — решите вручную"

            apply_btn = self._page.locator('[data-qa="vacancy-response-button-top"]').first
            if await apply_btn.count() == 0:
                apply_btn = self._page.locator('button:has-text("Откликнуться")').first
            if await apply_btn.count() == 0:
                already = self._page.locator('[data-qa="vacancy-response-status"]')
                if await already.count() > 0:
                    return RESULT_NO_BUTTON, "Уже откликались на эту вакансию"
                return RESULT_NO_BUTTON, "Кнопка отклика не найдена"

            original_url = self._page.url
            await apply_btn.scroll_into_view_if_needed()
            await apply_btn.click()
            await self._page.wait_for_timeout(2000)
            return await self._handle_post_click(original_url, letter_text, resume_name)
        except Exception as e:
            return RESULT_ERROR, f"Ошибка браузера: {str(e)[:200]}"

    async def _handle_post_click(self, original_url, letter_text, resume_name) -> Tuple[str, str]:
        modal_v2 = self._page.locator('[role="dialog"]').first
        if await modal_v2.count() > 0:
            return await self._fill_modal_and_submit(letter_text, resume_name)
        if self._page.url != original_url:
            return await self._handle_redirect(original_url)
        await self._page.wait_for_timeout(1000)
        if await self._check_success_snackbar():
            return RESULT_SENT, "Отклик отправлен успешно"
        if await modal_v2.count() > 0:
            return await self._fill_modal_and_submit(letter_text, resume_name)
        return RESULT_UNKNOWN, "Неизвестное состояние после клика"

    async def _fill_modal_and_submit(self, letter_text, resume_name) -> Tuple[str, str]:
        if resume_name:
            resume_select = self._page.locator('[data-qa="resume-select"]').first
            if await resume_select.count() > 0:
                try:
                    await resume_select.select_option(label=resume_name)
                except Exception:
                    pass
        letter_input = self._page.locator('[data-qa="vacancy-response-popup-form-letter-input"]').first
        if await letter_input.count() == 0:
            letter_input = self._page.locator('textarea[name="letter"]').first
        if await letter_input.count() == 0:
            letter_input = self._page.locator("textarea").first
        if await letter_input.count() > 0 and letter_text:
            await letter_input.click()
            await letter_input.fill("")
            await letter_input.type(letter_text, delay=15)
        await self._page.wait_for_timeout(500)
        submit_btn = self._page.locator('[data-qa="vacancy-response-letter-submit"]').first
        if await submit_btn.count() == 0:
            submit_btn = self._page.locator('button[type="submit"]:has-text("Откликнуться")').first
        if await submit_btn.count() == 0:
            submit_btn = self._page.locator('button:has-text("Отправить отклик")').first
        if await submit_btn.count() == 0:
            return RESULT_UNKNOWN, "Кнопка отправки в модале не найдена"
        await submit_btn.click()
        await self._page.wait_for_timeout(2000)
        if await self._check_success_snackbar():
            return RESULT_SENT, "Отклик отправлен успешно"
        modal = self._page.locator('[role="dialog"]').first
        if await modal.count() == 0:
            return RESULT_SENT, "Отклик предположительно отправлен"
        return RESULT_UNKNOWN, "Модал не закрылся — статус неизвестен"

    async def _handle_redirect(self, fallback_url) -> Tuple[str, str]:
        current_url = self._page.url
        test_el = self._page.locator('[data-qa="title-container"]').first
        if await test_el.count() > 0:
            await self._safe_go_back(fallback_url)
            return RESULT_TEST_REQUIRED, "Требуется тест работодателя — откройте вручную"
        if "cover" in current_url or "letter" in current_url:
            await self._safe_go_back(fallback_url)
            return RESULT_COVER_REQUIRED, "Требуется обязательное сопроводительное письмо"
        await self._safe_go_back(fallback_url)
        return RESULT_EXTRA_STEPS, f"Доп.шаги: {current_url}"

    async def _safe_go_back(self, fallback_url):
        try:
            await self._page.go_back(wait_until="domcontentloaded", timeout=10000)
        except Exception:
            await self._page.goto(fallback_url, wait_until="domcontentloaded", timeout=15000)

    async def _check_success_snackbar(self) -> bool:
        for sel in [
            '#dialog-description:has-text("Отклик отправлен")',
            '[data-qa="notification"]:has-text("Отклик")',
            'div:has-text("Отклик отправлен")',
        ]:
            try:
                if await self._page.locator(sel).first.count() > 0:
                    return True
            except Exception:
                continue
        return False

    async def _is_captcha(self) -> bool:
        for sel in ['[data-qa="captcha"]', ".captcha", 'div:has-text("Подтвердите, что вы не робот")']:
            try:
                if await self._page.locator(sel).first.count() > 0:
                    return True
            except Exception:
                continue
        return False

    async def get_resume_names(self) -> list:
        if not self._page:
            return []
        try:
            await self._page.goto("https://hh.ru/applicant/resumes", wait_until="domcontentloaded", timeout=15000)
            els = await self._page.query_selector_all('[data-qa="resume-title"]')
            return [await el.inner_text() for el in els]
        except Exception:
            return []


_bot_instance: Optional[HHApplyBot] = None


async def get_bot() -> HHApplyBot:
    global _bot_instance
    if _bot_instance is None:
        _bot_instance = HHApplyBot()
        await _bot_instance.start()
    return _bot_instance


async def shutdown_bot():
    global _bot_instance
    if _bot_instance:
        await _bot_instance.stop()
    _bot_instance = None
