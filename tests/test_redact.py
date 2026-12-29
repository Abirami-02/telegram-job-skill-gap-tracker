import time
import unittest

from app.bot import handlers
from app.services.redact import redact
from tests.fakes import EMAIL, JOB, PHONE, RESUME, USER, BotTest


class RedactTest(unittest.TestCase):
    def test_phone_formats(self):
        for number in (
            "+91 98765 43210", "+91-9876543210", "9876543210", "098765-43210",
            "(+91) 98765 43210", "(555) 123-4567", "555.123.4567",
            "+1 (555) 123 - 4567", "+44 20 7946 0958", "+65 9123 4567",
        ):
            self.assertEqual(redact(f"Phone: {number}."), "Phone: [PHONE].", number)
        self.assertEqual(redact("9876543210Email"), "[PHONE]Email")
        self.assertNotRegex(redact("9876543210 / 9123456780"), r"\d")

    def test_emails(self):
        for address in (EMAIL, "a_b+jobs@mail.co.in", "O'Neil@uni.ac.uk"):
            self.assertEqual(redact(f"<{address}>"), "<[EMAIL]>", address)

    def test_ordinary_resume_numbers_are_kept(self):
        text = (
            "2019 - 2023, 01.2019 - 03.2021, 12-05-2019 - 15-06-2020, "
            "Jan 2020 to Dec 2022, 2018-2019 2020-2021, GPA 8.75/10, "
            "served 1,000,000 users, cut costs 35%, Python 3.12, PIN 600001"
        )
        self.assertEqual(redact(text), text)

    def test_long_input_is_fast(self):
        start = time.perf_counter()
        for text in ("a" * 30_000, "1" * 30_000 + "a", "1 " * 15_000, "a." * 15_000):
            redact(text)
        self.assertLess(time.perf_counter() - start, 2)


class NothingLeaksTest(BotTest):
    def assert_clean(self):
        sent = self.llm.sent()
        for secret in (EMAIL, "98765", "43210"):
            self.assertNotIn(secret, sent)

    async def test_every_ai_call_is_redacted_and_the_original_is_kept(self):
        await self.send("/resume", handlers.resume_command)
        await self.send(RESUME)
        await self.send("/done", handlers.done)      # profile
        await self.send("/new", handlers.new_job)
        await self.send(JOB)
        await self.send("/done", handlers.done)      # analysis and outreach
        await self.send(f"Should I list {EMAIL} and {PHONE} at the top?")
        await self.send("What should I improve?")    # includes history
        self.assertEqual(self.llm.calls, 5)
        self.assert_clean()
        self.assertIn("[EMAIL]", self.llm.sent())
        self.assertIn("[PHONE]", self.llm.sent())
        self.assertEqual(self.db.get_resume(USER)[0], RESUME)

    async def test_old_history_and_reports_are_cleaned(self):
        self.db.save_resume(USER, RESUME)
        self.db.save_job(USER, JOB)
        job_id = self.db.get_active_job(USER)[0]
        self.db.add_exchange(USER, job_id, "contact?", f"Use {EMAIL} or {PHONE}")
        await self.send("What should I improve?")
        self.assert_clean()

    async def test_job_text_is_not_redacted(self):
        self.db.save_resume(USER, RESUME)
        self.db.save_job(USER, JOB + " Contact hr@acme.example")
        await self.send("/score", handlers.run_analysis)
        self.assertIn("hr@acme.example", self.llm.sent())
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
