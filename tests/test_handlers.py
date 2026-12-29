import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.bot import handlers
from app.db.database import Database
from app.schemas import Requirement, ResumeProfile
from app.services.jd_fetcher import MAX_JD_CHARS, JobError
from app.services.rate_limit import RateLimiter
from app.services.resume_parser import MAX_CHARS

USER = 1
URL = "https://example.com/job"
RESUME_PARTS = [
    "Test Person. Projects: a sales dashboard built with SQL for monthly reporting.",
    "Education: BSc Computer Science. Skills: SQL, Python, Tableau.",
]
JOB_PARTS = [
    "Data Analyst at Acme. Responsibilities: write SQL queries for weekly "
    "reporting and build dashboards for the sales and operations teams.",
    "Requirements: strong SQL, Tableau, clear communication of findings, and "
    "care for data quality across every report the team publishes.",
]
JOB = "\n".join(JOB_PARTS)
ITEMS = [Requirement(
    name="SQL", category="tool", jd_quote="strong SQL",
    status="demonstrated", resume_quote="SQL", keywords=["SQL"],
)]


class HandlerTest(unittest.IsolatedAsyncioTestCase):
    """Telegram and the AI are replaced by fakes. The database is temporary."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "test.db")
        self.replies = []
        self.context = SimpleNamespace(
            user_data={}, args=[],
            bot_data={
                "db": self.db, "llm": None, "model": "test-model",
                "limiter": RateLimiter(100, 60),
            },
        )
        self.analyze = self.fake("analyze", return_value=ITEMS)
        self.outreach = self.fake("write_outreach", return_value="OUTREACH")
        self.isolate = self.fake("isolate_job", return_value=JOB)
        self.fake("build_profile", return_value=ResumeProfile(
            skills=["SQL"], projects=[], experience=[], education=[]))

    def fake(self, name, **options):
        patcher = patch.object(handlers, name, new=AsyncMock(**options))
        self.addCleanup(patcher.stop)
        return patcher.start()

    async def send(self, text, handler=handlers.handle_text):
        async def reply(message):
            self.replies.append(message)

        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=USER),
            effective_message=SimpleNamespace(text=text, reply_text=reply),
        )
        self.replies.clear()
        await handler(update, self.context)
        return "\n".join(self.replies)

    def assert_report_sent_once(self, output):
        self.assertEqual(output.count("JOB MATCH REPORT"), 1)
        self.assertEqual(output.count("OUTREACH"), 1)
        self.assertNotIn("too little", output)
        self.analyze.assert_awaited_once()

    async def test_resume_paste_then_done(self):
        await self.send("/resume", handlers.resume_command)
        for part in RESUME_PARTS:
            await self.send(part)
        output = await self.send("/done", handlers.done)
        self.assertIn("Resume saved", output)
        self.assertEqual(self.db.get_resume(USER)[0], "\n".join(RESUME_PARTS))

    async def test_job_paste_then_done(self):
        self.db.save_resume(USER, "\n".join(RESUME_PARTS))
        await self.send("/new", handlers.new_job)
        for part in JOB_PARTS:
            await self.send(part)
        output = await self.send("/done", handlers.done)
        self.assert_report_sent_once(output)
        self.assertEqual(self.db.get_active_job(USER)[1], JOB)

    async def test_blocked_url_shows_paste_fallback(self):
        # Uses the real fetcher, so the real security check runs.
        for url in ("http://127.0.0.1", "http://localhost:8000", "http://10.0.0.1"):
            output = await self.send(url)
            self.assertIn("paste the text instead", output, url)
            self.assertNotIn("JobError", output)
        self.isolate.assert_not_awaited()
        self.assertIsNone(self.db.get_active_job(USER))

    async def test_failed_url_shows_paste_fallback(self):
        fetch = self.fake(
            "fetch_job_text", side_effect=JobError("I couldn't open that link."))
        output = await self.send(URL)
        self.assertIn("paste the text instead", output)
        self.assertEqual(len(self.replies), 2)
        fetch.assert_awaited_once_with(URL)

    async def test_successful_url_is_processed_once(self):
        self.db.save_resume(USER, "\n".join(RESUME_PARTS))
        fetch = self.fake("fetch_job_text", return_value=JOB)
        output = await self.send(URL)
        self.assert_report_sent_once(output)
        fetch.assert_awaited_once_with(URL)
        self.isolate.assert_awaited_once()

    async def test_long_link_after_new_is_fetched_not_saved(self):
        self.db.save_resume(USER, "\n".join(RESUME_PARTS))
        fetch = self.fake("fetch_job_text", return_value=JOB)
        long_url = URL + "?trackingId=" + "x" * 600
        await self.send("/new", handlers.new_job)
        output = await self.send(long_url)
        self.assert_report_sent_once(output)
        fetch.assert_awaited_once_with(long_url)
        self.assertEqual(self.db.get_active_job(USER)[1], JOB)

    async def test_link_after_new_leaves_paste_mode(self):
        self.db.save_resume(USER, "\n".join(RESUME_PARTS))
        self.fake("fetch_job_text", return_value=JOB)
        answer = self.fake("answer", return_value="ANSWER")
        await self.send("/new", handlers.new_job)
        await self.send(URL)
        output = await self.send("How should I position my project?")
        self.assertEqual(output, "ANSWER")
        answer.assert_awaited_once()

    async def test_link_inside_a_paste_is_kept_as_text(self):
        fetch = self.fake("fetch_job_text", return_value=JOB)
        await self.send("/new", handlers.new_job)
        await self.send(JOB)
        await self.send(f"Apply here: {URL}")
        fetch.assert_not_awaited()
        self.assertEqual(len(self.context.user_data["paste"]), 2)

        await self.send("/resume", handlers.resume_command)
        await self.send(f"Portfolio: {URL}")
        fetch.assert_not_awaited()
        self.assertEqual(self.context.user_data["paste"], [f"Portfolio: {URL}"])

    async def test_length_limits_still_apply(self):
        await self.send("/resume", handlers.resume_command)
        await self.send("a" * (MAX_CHARS + 1))
        self.assertIn("too long", await self.send("/done", handlers.done))
        self.assertIsNone(self.db.get_resume(USER))

        await self.send("/new", handlers.new_job)
        await self.send("a" * (MAX_JD_CHARS + 1))
        self.assertIn("too long", await self.send("/done", handlers.done))
        self.assertIsNone(self.db.get_active_job(USER))


if __name__ == "__main__":
    unittest.main()
