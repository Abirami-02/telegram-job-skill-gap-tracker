"""Real python-telegram-bot dispatching. Only its network call is replaced."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from telegram import Update
from telegram.error import NetworkError
from telegram.ext import Application, ExtBot

from app import main
from tests.fakes import JOB, RESUME, BotTest

OWNER, STRANGER = 111, 999


class AccessTest(BotTest):
    async def asyncSetUp(self):
        self.sent, self.fail_sending = [], False

        async def post(bot, endpoint, data, **kwargs):
            if endpoint == "getMe":
                return {"id": 5, "is_bot": True, "first_name": "b",
                        "username": "test_bot"}
            if self.fail_sending:
                raise NetworkError("offline")
            self.sent.append((endpoint, data.get("text")))
            return {"message_id": 1, "date": 0,
                    "chat": {"id": data["chat_id"], "type": "private"}}

        patcher = patch.object(ExtBot, "_do_post", post)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = Application.builder().token("1:fake").build()
        self.app.bot_data.update(self.context.bot_data)
        main.register_handlers(self.app, frozenset({OWNER}))
        await self.app.initialize()
        self.addAsyncCleanup(self.app.shutdown)

    async def deliver(self, user, chat_type="private", **content):
        message = {
            "message_id": 1, "date": 0,
            "chat": {"id": user, "type": chat_type},
            "from": {"id": user, "is_bot": False, "first_name": "x"},
            **content,
        }
        text = content.get("text", "")
        if text.startswith("/"):
            message["entities"] = [{
                "type": "bot_command", "offset": 0,
                "length": len(text.split()[0])}]
        self.sent.clear()
        await self.app.process_update(Update.de_json(
            {"update_id": 1, "message": message}, self.app.bot))

    def attempts(self):
        commands = ["/start", "/help", "/new", "/resume", "/confirm", "/done",
                    "/status", "/profile", "/score", "/cancel", "/delete confirm"]
        texts = ["How should I position my project?", JOB,
                 "https://example.com/job"]
        document = {"file_id": "f", "file_unique_id": "u",
                    "file_name": "cv.pdf", "file_size": 10}
        photo = [{"file_id": "p", "file_unique_id": "q",
                  "width": 1, "height": 1}]
        return ([{"text": t} for t in commands + texts]
                + [{"document": document}, {"photo": photo}])

    async def test_stranger_is_denied_everywhere(self):
        self.db.save_resume(STRANGER, RESUME)
        self.db.save_job(STRANGER, JOB)
        for content in self.attempts():
            await self.deliver(STRANGER, **content)
            self.assertEqual(self.sent, [("sendMessage", "Access denied.")], content)
        self.assertEqual(self.llm.calls, 0)
        self.assertIsNotNone(self.db.get_resume(STRANGER))  # delete did not run
        self.assertFalse(self.app.user_data.get(STRANGER))

    async def test_stranger_stays_blocked_if_the_denial_cannot_be_sent(self):
        self.db.save_resume(STRANGER, RESUME)
        self.db.save_job(STRANGER, JOB)
        self.fail_sending = True
        with self.assertLogs("app.bot.access", "WARNING"):
            await self.deliver(STRANGER, text="/score")
        self.assertEqual(self.llm.calls, 0)

    async def test_stranger_in_a_group_gets_no_reply(self):
        await self.deliver(STRANGER, chat_type="group", text="hello")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.llm.calls, 0)

    async def test_owner_can_use_the_bot(self):
        await self.deliver(OWNER, text="/help")
        self.assertIn("/confirm", self.sent[0][1])
        self.db.save_resume(OWNER, RESUME)
        self.db.save_job(OWNER, JOB)
        await self.deliver(OWNER, text="/score")
        self.assertGreater(self.llm.calls, 0)


# Runs the real startup in a separate process: the library logs the error itself.
REJECTED_TOKEN = """
from unittest.mock import patch
from telegram.error import InvalidToken
from telegram.ext import ExtBot
from app import main

async def post(*args, **kwargs):
    raise InvalidToken("Unauthorized")

with patch.object(ExtBot, "_do_post", post), patch.object(main, "Database"):
    main.main()
"""


class StartupTest(unittest.TestCase):
    def test_rejected_token_never_reaches_the_output(self):
        env = os.environ | {
            "OPENROUTER_API_KEY": "key-TOPSECRET",
            "TELEGRAM_BOT_TOKEN": "123:TOPSECRET",
            "ALLOWED_USER_IDS": "1",
        }
        result = subprocess.run(
            [sys.executable, "-c", REJECTED_TOKEN], capture_output=True,
            text=True, timeout=60, env=env,
            cwd=Path(__file__).resolve().parent.parent,
        )
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("TOPSECRET", output)
        self.assertIn("Telegram rejected TELEGRAM_BOT_TOKEN", output)


if __name__ == "__main__":
    unittest.main()
