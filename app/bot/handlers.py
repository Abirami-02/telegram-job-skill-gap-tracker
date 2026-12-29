from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import asyncio
from app.services.resume_parser import (
    MAX_CHARS, MAX_FILE_BYTES, ResumeError, extract_resume_text, validate_text,
)
import logging

from openai import OpenAIError
from pydantic import ValidationError

from app.schemas import ResumeProfile
from app.services.profile_builder import build_profile

from app.services.jd_fetcher import (
    MAX_JD_CHARS, JobError, fetch_job_text, validate_job_text,
)
from app.services.job_cleaner import isolate_job

from app.services.analyzer import analyze
from app.services.scorer import calculate_score

from app.services.outreach import write_outreach
from app.services.report import build_report, cache_key

from app.services.qa import answer
from app.services.router import classify
from app.services.safe_log import describe

logger = logging.getLogger(__name__)

HELP_TEXT = (
    "/start - introduction\n"
    "/help - show commands\n"
    "/new - analyse a new job description\n"
    "/delete - delete your stored data\n"
    "/resume - paste your resume, then /done\n"
    "/confirm - save the file you just sent as your resume\n"
    "/status - check your saved resume\n"
    "/profile - show your profile\n"
    "/score - score the current job\n"
    "/cancel - cancel the current operation"
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Hi! I compare your resume with job descriptions.\n"
        "Resume and job text are sent to OpenRouter for analysis. "
        "Emails and phone numbers found in your resume are hidden first.\n\n"
        + HELP_TEXT
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP_TEXT)


async def allow_ai(update: Update, context: ContextTypes.DEFAULT_TYPE, retry: str) -> bool:
    """Count one AI request, or tell the user how long to wait."""
    wait = context.bot_data["limiter"].acquire(update.effective_user.id)
    if wait:
        await update.effective_message.reply_text(
            f"Too many AI requests. Please wait {wait} seconds, then {retry}."
        )
    return not wait


async def new_job(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("pending_document", None)
    context.user_data.update(paste=[], mode="job")
    await update.effective_message.reply_text(
        "Paste the job description, then /done. Or send a job link."
    )


async def resume_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("pending_document", None)
    context.user_data.update(paste=[], mode="resume")
    await update.effective_message.reply_text(
        "Paste your resume. Send /done when finished."
    )


async def done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    parts = context.user_data.pop("paste", None)
    mode = context.user_data.pop("mode", None)
    if parts is None:
        hint = (
            "Send /confirm to save your file, or /cancel."
            if "pending_document" in context.user_data
            else "Send /resume or /new first."
        )
        await message.reply_text(hint)
        return
    context.user_data.pop("pending_document", None)
    text = "\n".join(parts)
    try:
        if mode == "job":
            await save_job(update, context, text)
            return
        text = validate_text(text)
    except (JobError, ResumeError) as error:
        await message.reply_text(f"{error} Please start again.")
        return
    context.bot_data["db"].save_resume(update.effective_user.id, text)
    await message.reply_text(f"Resume saved ({len(text)} characters).")
    await create_profile(update, context, text)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    text = message.text.strip()
    parts = context.user_data.get("paste")
    mode = context.user_data.get("mode") if parts is not None else None

    kind, value = classify(text)
    # A link counts as a job link unless the user is partway through a paste.
    if kind == "link" and mode != "resume" and not parts:
        context.user_data.pop("paste", None)
        context.user_data.pop("mode", None)
        await message.reply_text("Reading the link...")
        try:
            page = await fetch_job_text(value)
            if not await allow_ai(update, context, "send the link again"):
                return
            job = await isolate_job(
                context.bot_data["llm"], context.bot_data["model"], page
            )
            await save_job(update, context, job, charge=False)
        except JobError as error:
            await message.reply_text(f"{error} Send /new and paste the text instead.")
        except (OpenAIError, ValidationError, RuntimeError) as error:
            logger.warning("Link cleanup failed: %s", describe(error))
            await message.reply_text("AI cleanup failed. Send /new and paste the text.")
        return

    if parts is None:
        if kind == "resume":
            await message.reply_text("This looks like a resume. Send /resume first.")
        elif kind == "question":
            await ask_question(update, context, value)
        elif len(text) > 4000:
            await message.reply_text("That's long. Use /new, paste, then /done.")
        else:
            try:
                await save_job(update, context, value)
            except JobError as error:
                await message.reply_text(str(error))
        return

    parts.append(text)


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    row = context.bot_data["db"].get_resume(update.effective_user.id)
    reply = (
        f"Resume saved: {len(row[0])} characters, updated {row[1]} UTC."
        if row
        else "No resume saved yet."
    )
    await update.effective_message.reply_text(reply)


async def delete_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if context.args != ["confirm"]:
        await message.reply_text("To erase your data, send: /delete confirm")
        return
    context.user_data.clear()
    deleted = context.bot_data["db"].delete_user(update.effective_user.id)
    await message.reply_text("Your data is deleted." if deleted else "Nothing stored.")




async def handle_other(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("I can only read text for now.")

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Remember the file, and do nothing with it until the user confirms."""
    message = update.effective_message
    document = message.document
    name = document.file_name or ""
    context.user_data.pop("pending_document", None)

    if document.file_size is None or document.file_size > MAX_FILE_BYTES:
        await message.reply_text("Please send a file smaller than 5 MB.")
        return
    if not name.lower().endswith((".pdf", ".docx")):
        await message.reply_text("Please send a PDF or DOCX file.")
        return

    context.user_data["pending_document"] = (document.file_id, name)
    await message.reply_text(
        "Is this file your resume?\n"
        "/confirm - save it and analyse it with AI\n"
        "/cancel - discard it"
    )


async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    pending = context.user_data.pop("pending_document", None)
    if pending is None:
        await message.reply_text("No file is waiting. Send your PDF or DOCX first.")
        return

    file_id, name = pending
    await message.reply_text("Reading your resume...")
    try:
        telegram_file = await context.bot.get_file(file_id)
        data = bytes(await telegram_file.download_as_bytearray())
    except TelegramError as error:
        context.user_data["pending_document"] = pending
        logger.warning("Download failed: %s", describe(error))
        await message.reply_text(
            "I couldn't download the file, so nothing was saved. "
            "Send /confirm to try again."
        )
        return

    try:
        text = await asyncio.to_thread(extract_resume_text, data, name)
    except ResumeError as error:
        await message.reply_text(f"{error} Nothing was saved.")
        return

    context.user_data.pop("paste", None)
    context.user_data.pop("mode", None)
    context.bot_data["db"].save_resume(update.effective_user.id, text)
    await message.reply_text(f"Resume saved ({len(text)} characters).")
    await create_profile(update, context, text)

async def create_profile(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    message = update.effective_message
    if not await allow_ai(update, context, "send /profile"):
        return
    await message.reply_text("Building your profile with AI...")
    try:
        profile = await build_profile(
            context.bot_data["llm"], context.bot_data["model"], text
        )
    except (OpenAIError, ValidationError, RuntimeError) as error:
        logger.warning("Profile failed: %s", describe(error))
        await message.reply_text("Your resume is saved, but try /profile again.")
        return
    context.bot_data["db"].save_profile(
        update.effective_user.id, text, profile.model_dump_json()
    )
    await message.reply_text("Profile ready. Send /profile to see it.")


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    user_id = update.effective_user.id
    saved = db.get_profile(user_id)
    if not saved:
        resume = db.get_resume(user_id)
        if resume:
            await create_profile(update, context, resume[0])
        else:
            await update.effective_message.reply_text("No resume saved yet.")
        return

    profile = ResumeProfile.model_validate_json(saved)
    projects = "\n".join(f"- {p.name}" for p in profile.projects)
    reply = (
        f"Skills: {', '.join(profile.skills) or 'none found'}\n\n"
        f"Projects:\n{projects or 'none found'}\n\n"
        f"Experience entries: {len(profile.experience)}\n"
        f"Education entries: {len(profile.education)}"
    )
    await update.effective_message.reply_text(reply[:4000])

async def save_job(
    update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, charge: bool = True
):
    text = validate_job_text(text)
    context.bot_data["db"].save_job(update.effective_user.id, text)
    await update.effective_message.reply_text(
        f"Job saved ({len(text)} characters). Check the preview:\n\n{text[:500]}"
    )
    await run_analysis(update, context, charge)

async def run_analysis(
    update: Update, context: ContextTypes.DEFAULT_TYPE, charge: bool = True
) -> None:
    message = update.effective_message
    db, user_id = context.bot_data["db"], update.effective_user.id
    llm, model = context.bot_data["llm"], context.bot_data["model"]
    resume, job = db.get_resume(user_id), db.get_active_job(user_id)
    if not resume or not job:
        await message.reply_text("I need a resume and a job, then send /score.")
        return

    key = cache_key(model, resume[0], job[1])
    report, outreach = db.get_report(user_id, key) or (None, None)
    cached = report is not None and outreach is not None
    if charge and not cached and not await allow_ai(update, context, "send /score"):
        return
    try:
        if report is None or outreach is None:
            await message.reply_text("Analysing...")
            items = await analyze(llm, model, resume[0], job[1])
            if report is None:
                report = build_report(items)
                db.save_report(user_id, key, report)
            saved = db.get_profile(user_id)
            projects = (
                [p.name for p in ResumeProfile.model_validate_json(saved).projects]
                if saved else []
            )
            outreach = await write_outreach(
                llm, model, job[1], resume[0], projects, items
            )
            db.save_report(user_id, key, report, outreach)
    except (OpenAIError, ValidationError, RuntimeError) as error:
        logger.warning("Analysis failed: %s", describe(error))

    if report is None:
        await message.reply_text("Analysis failed. Try /score again.")
        return
    for start in range(0, len(report), 4000):
        await message.reply_text(report[start:start + 4000])
    if outreach is None:
        await message.reply_text("Outreach failed. Try /score again.")
        return
    await message.reply_text(outreach)
    await message.reply_text("Before sending: add the name and attach your resume.")

async def ask_question(update: Update, context: ContextTypes.DEFAULT_TYPE, question: str):
    message = update.effective_message
    db, user_id = context.bot_data["db"], update.effective_user.id
    model = context.bot_data["model"]
    resume, job = db.get_resume(user_id), db.get_active_job(user_id)
    if not resume or not job:
        await message.reply_text("First send your resume, then a job with /new.")
        return
    if len(question) > 2000:
        await message.reply_text("Please ask a shorter question.")
        return

    if not await allow_ai(update, context, "ask again"):
        return

    saved = db.get_report(user_id, cache_key(model, resume[0], job[1]))
    try:
        reply = await answer(
            context.bot_data["llm"], model, resume[0], job[1],
            saved[0] if saved else None,
            db.get_history(user_id, job[0]), question,
        )
    except (OpenAIError, RuntimeError) as error:
        logger.warning("Q&A failed: %s", describe(error))
        await message.reply_text("I couldn't answer that. Please try again.")
        return
    db.add_exchange(user_id, job[0], question, reply)
    await message.reply_text(reply[:4000])

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    await update.effective_message.reply_text("Cancelled. Nothing was saved.")