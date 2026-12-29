import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram.error import NetworkError

from app.bot import handlers
from app.services.resume_parser import ResumeError
from tests.fakes import RESUME, USER, BotTest


def doc(name="cv.pdf", size=100, file_id="f1"):
    return SimpleNamespace(file_id=file_id, file_name=name, file_size=size)


class DocumentTest(BotTest):
    def setUp(self):
        super().setUp()
        download = AsyncMock(return_value=bytearray(b"data"))
        self.context.bot.get_file.return_value = SimpleNamespace(
            download_as_bytearray=download)
        patcher = patch.object(
            handlers, "extract_resume_text", return_value=RESUME)
        self.extract = patcher.start()
        self.addCleanup(patcher.stop)

    async def upload(self, document=None):
        return await self.send(
            handler=handlers.handle_document, document=document or doc())

    async def confirm(self):
        return await self.send("/confirm", handlers.confirm)

    def assert_untouched(self):
        self.assertIsNone(self.db.get_resume(USER))
        self.assertEqual(self.llm.calls, 0)

    async def test_nothing_happens_before_confirm(self):
        self.assertIn("/confirm", await self.upload())
        self.context.bot.get_file.assert_not_awaited()
        self.assert_untouched()

    async def test_confirm_saves_and_builds_profile_once(self):
        await self.upload()
        self.assertIn("Profile ready", await self.confirm())
        self.assertEqual(self.db.get_resume(USER)[0], RESUME)
        self.assertIn("No file is waiting", await self.confirm())
        self.assertEqual(self.llm.calls, 1)

    async def test_newest_file_is_the_one_confirmed(self):
        await self.upload(doc(file_id="old"))
        await self.upload(doc(file_id="new"))
        await self.confirm()
        self.context.bot.get_file.assert_awaited_once_with("new")

    async def test_cancel_new_and_resume_discard_the_file(self):
        for handler in (handlers.cancel, handlers.new_job,
                        handlers.resume_command):
            await self.upload()
            await self.send("", handler)
            self.assertIn("No file is waiting", await self.confirm())
        self.assert_untouched()

    async def test_bad_type_or_size_drops_the_older_file(self):
        for bad in (doc("photo.png"), doc(size=6_000_000), doc(size=None)):
            await self.upload()
            await self.upload(bad)
            self.assertIn("No file is waiting", await self.confirm())
        self.assert_untouched()

    async def test_done_after_upload_points_to_confirm(self):
        await self.upload()
        self.assertIn("/confirm", await self.send("/done", handlers.done))

    async def test_download_failure_can_be_retried(self):
        await self.upload()
        good = self.context.bot.get_file.return_value
        self.context.bot.get_file.side_effect = [NetworkError("offline"), good]
        with self.assertLogs("app.bot.handlers", "WARNING"):
            self.assertIn("nothing was saved", await self.confirm())
        self.assert_untouched()
        self.assertIn("Resume saved", await self.confirm())

    async def test_unreadable_file_is_not_saved(self):
        self.extract.side_effect = ResumeError("I couldn't read that file.")
        await self.upload()
        self.assertIn("Nothing was saved", await self.confirm())
        self.assert_untouched()


if __name__ == "__main__":
    unittest.main()
