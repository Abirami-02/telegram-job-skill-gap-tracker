import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app.bot import handlers
from app.services.rate_limit import RateLimiter
from tests.fakes import JOB, RESUME, USER, BotTest

QUESTION = "How should I position my project?"


class LimiterTest(unittest.TestCase):
    def test_window_slides_and_users_are_separate(self):
        now = [0.0]
        limiter = RateLimiter(2, 60, clock=lambda: now[0])
        self.assertEqual((limiter.acquire(1), limiter.acquire(1)), (0, 0))
        self.assertEqual(limiter.acquire(1), 60)
        self.assertEqual(limiter.acquire(2), 0)
        now[0] = 59.5
        self.assertEqual(limiter.acquire(1), 1)
        now[0] = 60
        self.assertEqual(limiter.acquire(1), 0)


class LimitedBotTest(BotTest):
    limit = 2

    def setUp(self):
        super().setUp()
        self.db.save_resume(USER, RESUME)
        self.db.save_job(USER, JOB)

    async def test_concurrent_questions_cannot_pass_the_limit(self):
        await asyncio.gather(*(self.send(QUESTION) for _ in range(10)))
        self.assertEqual(self.llm.create.await_count, 2)
        self.assertEqual(sum("Please wait 60" in r for r in self.replies), 8)

    async def test_basic_commands_are_never_limited(self):
        await self.send(QUESTION)
        await self.send(QUESTION)
        for handler in (handlers.help_command, handlers.status, handlers.cancel):
            for _ in range(5):
                self.assertNotIn("Too many", await self.send("", handler))

    async def test_cached_score_is_free(self):
        for _ in range(5):
            output = await self.send("/score", handlers.run_analysis)
            self.assertIn("JOB MATCH REPORT", output)
        self.assertEqual(self.llm.parse.await_count, 2)  # analyse + outreach
        self.assertNotIn("Too many", await self.send(QUESTION))

    async def test_profile_generation_is_limited(self):
        await self.send(QUESTION)
        await self.send(QUESTION)
        output = await self.send("/profile", handlers.profile_command)
        self.assertIn("then send /profile", output)
        self.assertEqual(self.llm.parse.await_count, 0)

    async def test_limited_job_is_kept_for_later(self):
        await self.send(QUESTION)
        await self.send(QUESTION)
        other = JOB.replace("Acme", "Globex")
        await self.send("/new", handlers.new_job)
        await self.send(other)
        output = await self.send("/done", handlers.done)
        self.assertIn("then send /score", output)
        self.assertEqual(self.db.get_active_job(USER)[1], other)
        self.now = 61
        self.assertIn("JOB MATCH REPORT",
                      await self.send("/score", handlers.run_analysis))

    async def test_link_counts_once_and_is_limited_before_ai(self):
        isolate = AsyncMock(return_value=JOB)
        with patch.object(handlers, "fetch_job_text",
                          AsyncMock(return_value=JOB)), \
                patch.object(handlers, "isolate_job", isolate):
            output = await self.send("https://example.com/job")
            self.assertIn("JOB MATCH REPORT", output)
            self.assertNotIn("Too many", await self.send(QUESTION))
            output = await self.send("https://example.com/job")
        self.assertIn("send the link again", output)
        isolate.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
