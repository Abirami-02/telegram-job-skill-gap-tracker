import re

from pydantic import BaseModel, field_validator
from typing import Literal

class Project(BaseModel):
    name: str
    technologies: list[str]
    description: str


class Experience(BaseModel):
    title: str
    organization: str | None
    duration: str | None
    highlights: list[str]


class Education(BaseModel):
    degree: str
    institution: str | None
    year: str | None


class ResumeProfile(BaseModel):
    skills: list[str]
    projects: list[Project]
    experience: list[Experience]
    education: list[Education]

class JobSection(BaseModel):
    found: bool
    start_line: int
    end_line: int

class Requirement(BaseModel):
    name: str
    category: Literal["required", "preferred", "tool", "work", "project"]
    jd_quote: str
    status: Literal["demonstrated", "partial", "not_mentioned"]
    resume_quote: str | None
    keywords: list[str]


class JobAnalysis(BaseModel):
    requirements: list[Requirement]

class Outreach(BaseModel):
    role: str
    company: str | None
    job_id: str | None
    project: str | None