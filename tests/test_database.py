import io
import tempfile
import unittest
from pathlib import Path

import pymupdf
from docx import Document

from app.bot import handlers
from app.db.database import Database
from app.services.jd_fetcher import JobError, validate_job_text
from app.services.resume_parser import (
    ResumeError, extract_resume_text, validate_text,
)
from tests.fakes import JOB, RESUME, BotTest


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.db = Database(self.path)

    def test_resume_is_stored_replaced_and_persisted(self):
        self.db.save_resume(1, "first")
        self.db.save_profile(1, "first", "{}")
        self.db.save_resume(1, "second")
        self.assertIsNone(self.db.get_profile(1))  # old profile is dropped
        self.assertEqual(Database(self.path).get_resume(1)[0], "second")

    def test_newest_job_is_active(self):
        self.db.save_job(1, "old")
        self.db.save_job(1, "new")
        self.assertEqual(self.db.get_active_job(1)[1], "new")

    def test_users_cannot_see_each_other(self):
        for user in (1, 2):
            self.db.save_resume(user, f"resume {user}")
            self.db.save_job(user, f"job {user}")
            self.db.save_report(user, "same-key", f"report {user}")
        job_one = self.db.get_active_job(1)[0]
        self.db.add_exchange(1, job_one, "q", "a")
        self.assertEqual(self.db.get_resume(2)[0], "resume 2")
        self.assertEqual(self.db.get_active_job(2)[1], "job 2")
        self.assertEqual(self.db.get_report(2, "same-key")[0], "report 2")
        self.assertEqual(self.db.get_history(2, job_one), [])


class DeleteTest(BotTest):
    async def test_delete_needs_confirm_and_only_removes_the_caller(self):
        for user in (1, 2):
            self.db.save_resume(user, RESUME)
            self.db.save_job(user, JOB)
            self.db.save_report(user, "k", "r")
        job = self.db.get_active_job(1)[0]
        self.db.add_exchange(1, job, "q", "a")

        output = await self.send("/delete", handlers.delete_data)
        self.assertIn("/delete confirm", output)
        self.assertIsNotNone(self.db.get_resume(1))

        self.context.args = ["confirm"]
        self.context.user_data["pending_document"] = ("f", "cv.pdf")
        output = await self.send("/delete confirm", handlers.delete_data)
        self.assertIn("deleted", output)
        for result in (self.db.get_resume(1), self.db.get_active_job(1),
                       self.db.get_report(1, "k")):
            self.assertIsNone(result)
        self.assertEqual(self.db.get_history(1, job), [])
        self.assertEqual(self.context.user_data, {})
        self.assertIsNotNone(self.db.get_resume(2))


class ValidationTest(unittest.TestCase):
    def test_resume_and_job_lengths(self):
        for text in ("", "short", "x" * 30_001):
            with self.assertRaises(ResumeError):
                validate_text(text)
        for text in ("", "short", "x" * 20_001):
            with self.assertRaises(JobError):
                validate_job_text(text)
        self.assertEqual(validate_text(RESUME), RESUME)
        self.assertEqual(validate_job_text(JOB), JOB)

    def test_real_pdf_and_docx_are_read(self):
        pdf = pymupdf.open()
        pdf.new_page().insert_textbox((40, 40, 550, 700), RESUME)
        self.assertIn("sales dashboard",
                      extract_resume_text(pdf.tobytes(), "CV.PDF"))
        document, buffer = Document(), io.BytesIO()
        document.add_paragraph(RESUME)
        document.save(buffer)
        self.assertIn("sales dashboard",
                      extract_resume_text(buffer.getvalue(), "cv.docx"))

    def test_bad_files_give_safe_errors(self):
        for name in ("cv.pdf", "cv.docx", "cv.exe"):
            with self.assertRaises(ResumeError):
                extract_resume_text(b"not a document", name)


if __name__ == "__main__":
    unittest.main()
