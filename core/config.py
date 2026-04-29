from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List


class Settings(BaseSettings):
    openai_api_key: str = Field(default="", env="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", env="OPENAI_MODEL")
    database_url: str = Field(default="sqlite+aiosqlite:///./jobpilot.db", env="DATABASE_URL")
    telegram_bot_token: str = Field(default="", env="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", env="TELEGRAM_CHAT_ID")
    chromium_profile_dir: str = Field(default="./browser_profile", env="CHROMIUM_PROFILE_DIR")
    browser_headful: bool = Field(default=True, env="BROWSER_HEADFUL")
    max_applies_per_day: int = Field(default=15, env="MAX_APPLIES_PER_DAY")
    apply_delay_seconds: int = Field(default=45, env="APPLY_DELAY_SECONDS")
    request_delay_seconds: float = Field(default=3.0, env="REQUEST_DELAY_SECONDS")
    schedule_times: str = Field(default="09:00,13:00,17:00,21:00", env="SCHEDULE_TIMES")
    min_score_to_show: float = Field(default=4.0, env="MIN_SCORE_TO_SHOW")
    min_score_to_autoletter: float = Field(default=6.0, env="MIN_SCORE_TO_AUTOLETTER")
    host: str = Field(default="127.0.0.1", env="HOST")
    port: int = Field(default=8000, env="PORT")
    secret_key: str = Field(default="change-me", env="SECRET_KEY")

    @property
    def schedule_list(self) -> List[str]:
        return [t.strip() for t in self.schedule_times.split(",")]

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.startswith("sk-"))

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
