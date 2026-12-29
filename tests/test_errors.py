import sqlite3
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from openai import APIConnectionError
from telegram import Update
from telegram.error import NetworkError

from app import main
from app.bot import handlers
from app.services.jd_fetcher import JobError
from tests.fakes import EMAIL, JOB, RESUME, USER, BotTest

DOWN = APIConnectionError(request=httpx.Request("POST", "https://example.com"))
QUESTION = "How should I position my project?"


class AIFailureTest(BotTest):
    def setUp(self):
        super().setUp()
        self.db.save_resume(USER, RESUME)
        self.db.save_job(USER, JOB)
        self.llm.parse.side_effect = DOWN
        self.llm.create.side_effect = DOWN

    async def check(self, expected, *args):
        with self.assertLogs("app.bot.handlers", "WARNING") as logs:
            output = await self.send(*args)
        self.assertIn(expected, output)
        logged = "\n".join(logs.output)
        self.assertIn("APIConnectionError", logged)
        for private in (EMAIL, "sales dashboard", "Acme", QUESTION):
            self.assertNotIn(private, logged)
        return output

    async def test_analysis(self):
        output = await self.check("Analysis failed", "/score",
                                  handlers.run_analysis)
        self.assertNotIn("JOB MATCH REPORT", output)

    async def test_question_is_not_saved(self):
        await self.check("couldn't answer", QUESTION)
        job = self.db.get_active_job(USER)[0]
        self.assertEqual(self.db.get_history(USER, job), [])

    async def test_profile_keeps_the_resume(self):
        output = await self.check("try /profile", "/profile",
                                  handlers.profile_command)
        self.assertNotIn("Profile ready", output)
        self.assertIsNotNone(self.db.get_resume(USER))

    async def test_link_cleanup(self):
        with patch.object(handlers, "fetch_job_text",
                          AsyncMock(return_value=JOB)):
            await self.check("paste the text", "https://example.com/job")

    async def test_fetch_failure_keeps_paste_fallback(self):
        with patch.object(handlers, "fetch_job_text",
                          AsyncMock(side_effect=JobError("No."))):
            output = await self.send("https://example.com/job")
        self.assertIn("paste the text instead", output)


class ErrorHandlerTest(unittest.IsolatedAsyncioTestCase):
    async def run_handler(self, error, reply=None):
        update = MagicMock(spec=Update)
        update.effective_message = MagicMock(reply_text=reply or AsyncMock())
        context = MagicMock()
        try:
            raise error
        except Exception as caught:
            context.error = caught
        with self.assertLogs("app.main", "WARNING") as logs:
            await main.on_error(update, context)
        return "\n".join(logs.output), update.effective_message.reply_text

    async def test_database_error(self):
        log, reply = await self.run_handler(
            sqlite3.OperationalError("database is locked"))
        self.assertIn("database is locked", log)
        self.assertIn("local database", reply.await_args.args[0])

    async def test_messages_that_may_hold_user_text_are_not_logged(self):
        log, reply = await self.run_handler(ValueError(f"bad input: {EMAIL}"))
        self.assertNotIn(EMAIL, log)
        self.assertIn("ValueError", log)
        self.assertIn("test_errors.py", log)
        self.assertIn("Something went wrong", reply.await_args.args[0])

    async def test_failed_error_reply_is_logged(self):
        log, _ = await self.run_handler(
            ValueError(), AsyncMock(side_effect=NetworkError("offline")))
        self.assertIn("Could not report", log)


if __name__ == "__main__":
    unittest.main()
