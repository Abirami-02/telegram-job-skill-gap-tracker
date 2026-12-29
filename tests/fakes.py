"""Fake Telegram and AI objects, so tests never touch the network."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.bot import handlers
from app.db.database import Database
from app.schemas import (
    JobAnalysis, JobSection, Outreach, Requirement, ResumeProfile,
)
from app.services.rate_limit import RateLimiter

USER = 1
EMAIL = "jane.doe@example.com"
PHONE = "+91 98765 43210"
RESUME = (
    f"Jane Doe | {EMAIL} | {PHONE}\n"
    "Projects: a sales dashboard built with SQL for monthly reporting, 2019 - 2023.\n"
    "Education: BSc Computer Science. Skills: SQL, Python, Tableau."
)
JOB = (
    "Data Analyst at Acme. Responsibilities: write SQL queries for weekly "
    "reporting and build dashboards for the sales and operations teams. "
    "Requirements: strong SQL, Tableau, clear communication of findings, and "
    "care for data quality across every report the team publishes."
)


def reply_with(content):
    message = SimpleNamespace(content=content, parsed=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeLLM:
    """Records every request that would have left the machine."""

    def __init__(self):
        self.parse = AsyncMock(side_effect=self._parse)
        self.create = AsyncMock(return_value=reply_with("ANSWER"))
        completions = SimpleNamespace(parse=self.parse, create=self.create)
        self.chat = SimpleNamespace(completions=completions)

    def with_options(self, **options):
        return self

    async def _parse(self, **request):
        schema = request["response_format"]
        if schema is ResumeProfile:
            result = ResumeProfile(
                skills=["SQL"], projects=[], experience=[], education=[])
        elif schema is JobAnalysis:
            result = JobAnalysis(requirements=[Requirement(
                name="SQL", category="tool", jd_quote="strong SQL",
                status="demonstrated", resume_quote="SQL", keywords=["SQL"])])
        elif schema is Outreach:
            result = Outreach(
                role="Data Analyst", company="Acme", job_id=None, project=None)
        else:
            result = JobSection(found=True, start_line=0, end_line=0)
        return reply_with(result)

    @property
    def calls(self):
        return self.parse.await_count + self.create.await_count

    def sent(self):
        requests = self.parse.await_args_list + self.create.await_args_list
        return json.dumps([c.kwargs["messages"] for c in requests])


class BotTest(unittest.IsolatedAsyncioTestCase):
    limit = 100

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "test.db")
        self.llm = FakeLLM()
        self.now = 0.0
        self.replies = []
        self.context = SimpleNamespace(
            user_data={}, args=[], bot=SimpleNamespace(get_file=AsyncMock()),
            bot_data={
                "db": self.db, "llm": self.llm, "model": "test-model",
                "limiter": RateLimiter(self.limit, 60, clock=lambda: self.now),
            },
        )

    async def send(self, text="", handler=handlers.handle_text,
                   user=USER, document=None):
        async def reply(message):
            self.replies.append(message)

        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=user),
            effective_message=SimpleNamespace(
                text=text, reply_text=reply, document=document),
        )
        start = len(self.replies)
        await handler(update, self.context)
        return "\n".join(self.replies[start:])
