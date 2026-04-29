"""models.py — ORM-модели"""
from datetime import datetime
from typing import Optional, List
from sqlmodel import SQLModel, Field
import json


class SearchProfile(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    keywords_include: str
    keywords_exclude: str = Field(default="[]")
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    experience_levels: str = Field(default="[]")
    employment_types: str = Field(default="[]")
    remote_mode: Optional[str] = None
    region_id: int = Field(default=1)
    enabled: bool = Field(default=True)
    search_in_title_only: bool = Field(default=True)
    only_with_salary: bool = Field(default=False)
    days_period: int = Field(default=3)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    def kw_include_list(self) -> List[str]:
        return json.loads(self.keywords_include)

    def kw_exclude_list(self) -> List[str]:
        return json.loads(self.keywords_exclude)


class Resume(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    target_role: str
    summary: str = Field(default="")
    skills: str = Field(default="[]")
    achievements: str = Field(default="[]")
    stop_words: str = Field(default="[]")
    priority_industries: str = Field(default="[]")
    full_text: str = Field(default="")
    is_default: bool = Field(default=False)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    def skills_list(self) -> List[str]:
        return json.loads(self.skills)

    def achievements_list(self) -> List[str]:
        return json.loads(self.achievements)


class Vacancy(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    external_id: str = Field(index=True, unique=True)
    source_url: str
    title: str
    company: str = Field(default="")
    city: str = Field(default="")
    salary_from: Optional[int] = None
    salary_to: Optional[int] = None
    currency: str = Field(default="RUR")
    experience: str = Field(default="")
    employment_type: str = Field(default="")
    remote_type: str = Field(default="")
    published_at: Optional[datetime] = None
    description_raw: str = Field(default="")
    description_clean: str = Field(default="")
    skills_extracted: str = Field(default="[]")
    status: str = Field(default="new")
    profile_id: Optional[int] = Field(default=None, foreign_key="searchprofile.id")
    first_seen_at: datetime = Field(default_factory=datetime.utcnow)
    last_seen_at: datetime = Field(default_factory=datetime.utcnow)

    def skills_list(self) -> List[str]:
        return json.loads(self.skills_extracted)


class VacancyScore(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vacancy_id: int = Field(foreign_key="vacancy.id", index=True)
    resume_id: int = Field(foreign_key="resume.id")
    total_score: float = Field(default=0.0)
    score_breakdown: str = Field(default="{}")
    explanation: str = Field(default="")
    recommended_resume: str = Field(default="")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class CoverLetter(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vacancy_id: int = Field(foreign_key="vacancy.id", index=True)
    resume_id: int = Field(foreign_key="resume.id")
    version: int = Field(default=1)
    tone: str = Field(default="standard")
    text: str = Field(default="")
    generated_by: str = Field(default="ai")
    user_edited: bool = Field(default=False)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Application(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vacancy_id: int = Field(foreign_key="vacancy.id", index=True)
    resume_id: int = Field(foreign_key="resume.id")
    cover_letter_id: Optional[int] = Field(default=None, foreign_key="coverletter.id")
    status: str = Field(default="pending")
    error_message: str = Field(default="")
    applied_at: Optional[datetime] = None
    playwright_result: str = Field(default="")


class JobRun(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    profile_id: Optional[int] = Field(default=None)
    trigger: str = Field(default="scheduled")
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None
    status: str = Field(default="running")
    found_count: int = Field(default=0)
    parsed_count: int = Field(default=0)
    scored_count: int = Field(default=0)
    applied_count: int = Field(default=0)
    log_text: str = Field(default="")
