# Job Tracker Bot

A Telegram bot that compares your resume with a job description, shows the gaps, drafts a short outreach message and answers follow-up questions about the role. It runs locally in Python, stores data in SQLite and uses a language model through OpenRouter.

> The match score is an indicative resume-to-job-description match. It is **not** a hiring probability.

## Overview

Comparing a resume with each job description by hand is slow, and outreach messages are easy to leave generic. You save your resume once, then send job descriptions as text or links. The bot works in private Telegram chats only, and only for the Telegram users you allow.

## Key features

- Resume input by PDF, DOCX or pasted text, with confirmation before a file is saved
- Job input by pasted text or a public web link
- Match score out of 100, with credit per category
- Strengths, partial matches, gaps, experience gap and next steps
- A three-sentence cold outreach message, plus a greeting and sign-off
- Follow-up questions about the most recently saved job
- Cached reports, per-user data and a command to delete your data
- User allowlist, per-user AI rate limit and redaction of emails and phone numbers

## Technology stack

| Technology | Why it is used |
|---|---|
| Python (tested with 3.12) | Application code |
| `python-telegram-bot` | Telegram commands, messages and file downloads, using polling |
| `openai` SDK | Client for OpenRouter's OpenAI-compatible API |
| OpenRouter, `openai/gpt-4o-mini` | Default model for extraction, comparison and answers |
| Pydantic | Schemas for structured model output (installed with `openai`) |
| SQLite (`sqlite3`) | Local storage with no separate database server |
| PyMuPDF | Text extraction from PDF files |
| `python-docx` | Text extraction from DOCX files |
| `httpx` | Downloading job pages |
| `python-dotenv` | Loading settings from `.env` |

## Architecture

```mermaid
flowchart TB
    U([Telegram user]) <-->|messages, files, replies| G["Access gate"]
    G -->|allowed users only| H["Telegram handlers"]
    H --> RL["AI rate limiter"]
    H <-->|classify text| R["Message router"]
    H <-->|read and write| DB[("SQLite: bot.db")]
    H --> P["Resume parser"]
    H --> PB["Profile builder"]
    H --> F["Job fetcher"]
    F -->|checked HTTP request| W([Public job page])
    H --> C["Job cleaner"]
    H --> AN["Analyzer"]
    H --> RP["Report builder"]
    RP --> SC["Scorer"]
    H --> O["Outreach generator"]
    H --> Q["Follow-up Q&A"]
    PB --> X["Contact redaction"]
    AN --> X
    O --> X
    Q --> X
    X <--> LLM([OpenRouter LLM])
    C <--> LLM
```

The handlers coordinate everything. They call each service, save results and send replies. Services do not write to the database.

| Component | File | Role |
|---|---|---|
| Entry point | `app/main.py` | Loads settings and registers handlers |
| Access gate | `app/bot/access.py` | Stops users who are not on the allowlist |
| Handlers | `app/bot/handlers.py` | Commands, messages, files and workflow |
| Rate limiter | `app/services/rate_limit.py` | Limits AI requests per user |
| Redaction | `app/services/redact.py` | Hides emails and phone numbers |
| Safe logging | `app/services/safe_log.py` | Keeps secrets and user data out of logs |
| Router | `app/services/router.py` | Classifies text as link, resume, job or question |
| Resume parser | `app/services/resume_parser.py` | Extracts and validates resume text |
| Profile builder | `app/services/profile_builder.py` | Builds a structured profile |
| Job fetcher | `app/services/jd_fetcher.py` | Downloads pages with safety checks |
| Job cleaner | `app/services/job_cleaner.py` | Finds the job description within a page |
| Analyzer | `app/services/analyzer.py` | Lists requirements and checks the quoted evidence |
| Report and scorer | `app/services/report.py`, `scorer.py` | Merges duplicates, scores and formats |
| Outreach | `app/services/outreach.py` | Assembles the outreach message |
| Q&A | `app/services/qa.py` | Answers follow-up questions |
| LLM client | `app/services/llm.py` | OpenRouter client and structured calls |
| Database | `app/db/database.py` | SQLite schema and queries |

## Processing workflow

### Resume

1. Upload a PDF or DOCX and send `/confirm`, or send `/resume`, paste the text and send `/done`. An uploaded file is not downloaded, saved or sent to the AI before `/confirm`.
2. The text is cleaned, validated and saved unchanged in the local database.
3. Emails and phone numbers are replaced with `[EMAIL]` and `[PHONE]`, then the model builds a profile of skills, projects, experience and education. Skills not found in the resume text are removed.

| Limit | Value |
|---|---|
| File size | 5 MB |
| PDF pages | 10 |
| Unpacked DOCX size | 20 MB |
| Resume text | 100 to 30,000 characters |

### Job description

1. Send a link, paste a full description as one message, or use `/new`, paste and `/done`. Use `/new` for short or long descriptions.
2. For a link, the bot downloads the page and the model returns the line numbers of the job description. The text itself is taken from the page.
3. The job is saved as your active job and analysed.

Job text must be 200 to 20,000 characters. For links, this limit applies to the text of the whole page. A single message over 4,000 characters is redirected to `/new`.

### Message routing

The router uses simple rules, in this order:

1. A URL with fewer than 300 characters of other text is a **link**.
2. Text with an email address and the words "education" and "projects" is a **resume**.
3. Text of 400 characters or more, with at least two job-related keywords and not ending in `?`, is a **job description**.
4. Anything else is a **question**.

While you are pasting after `/resume` or `/new`, text is collected until `/done` or `/cancel`. A link sent straight after `/new` is fetched instead.

## AI prompt design and structured output

The model does the reading. Python checks the results and does the scoring.

| Task | Output | Safeguard in code |
|---|---|---|
| Resume profile | `ResumeProfile` | Skills must appear in the resume text |
| Isolate job from page | `JobSection` | Line numbers must be in range |
| Compare resume and job | `JobAnalysis` | Quotes must exist in the source texts |
| Outreach fields | `Outreach` | Role, company and job ID must appear in the job text; project must be in the profile |
| Follow-up answer | Plain text | Prompt limits scope and length |

- Structured calls use Pydantic schemas with temperature 0. This reduces variation but does not guarantee identical results.
- Prompts for page text, resumes, jobs and answers tell the model to treat that content as untrusted data and not to follow instructions in it. This lowers the risk of prompt injection but cannot remove it.
- For the comparison, a requirement is dropped if its job quote is not in the job text. A claim without a real resume quote becomes "not mentioned", or "partial" if a named keyword for a skill or tool appears in the resume.
- If bulleted lines in the job are not covered, the analyzer makes one more attempt.
- Resume text is redacted inside each AI service, as are saved reports and chat history used for Q&A. Job text is not redacted.
- The outreach wording is a fixed template. The model only supplies the role, company, job ID and project.
- Q&A receives the resume, job, saved report and the last three exchanges for that job. The prompt asks for answers under 150 words.

The quote checks show that the text exists. They do not prove that it supports the judgment.

## Match scoring

| Category | Meaning | Weight |
|---|---|---|
| `required` | Mandatory skills | 40 |
| `project` | Job duties | 20 |
| `tool` | Named software or languages | 15 |
| `work` | Years of experience or past roles | 15 |
| `preferred` | Optional skills | 10 |

Each requirement earns 1 (demonstrated), 0.5 (partial) or 0 (not mentioned).

```text
score = round(100 × Σ(weight × earned ÷ items) ÷ Σ(weights of categories present))
```

Categories that the job does not mention are left out. Duplicate requirements are merged before scoring. Degrees and soft skills are not scored.

**Example**

| Category | Credit | Contribution |
|---|---|---|
| required | 1.5 of 2 | 40 × 0.75 = 30 |
| tool | 1 of 2 | 15 × 0.5 = 7.5 |
| project | 0.5 of 1 | 20 × 0.5 = 10 |

Score: 47.5 ÷ 75 × 100 = **63**

## State management and persistence

**In memory:** the paste buffer, paste mode and the file waiting for `/confirm` (`context.user_data`), and the rate limit counts. These are lost on restart.

**In SQLite** (`bot.db`, created on first run):

| Table | Contents |
|---|---|
| `users` | Telegram user ID and active job |
| `resumes` | Extracted resume text and profile |
| `jobs` | Job descriptions |
| `messages` | Questions and answers, per job |
| `reports` | Cached reports and outreach |

- Every query for user data is filtered by Telegram user ID.
- A new resume replaces the old one. A new job becomes the active job.
- The report cache key covers the model, analysis prompt, weights, report version, resume and job. `/score` reuses a cached result. Changes to the outreach code do not invalidate the cache unless `VERSION` in `report.py` is increased.
- Uploaded files are not stored, only their text.

## Project structure

```text
job-tracker-bot/
├── app/
│   ├── bot/
│   │   ├── access.py
│   │   └── handlers.py
│   ├── db/database.py
│   ├── services/
│   │   ├── analyzer.py
│   │   ├── jd_fetcher.py
│   │   ├── job_cleaner.py
│   │   ├── llm.py
│   │   ├── outreach.py
│   │   ├── profile_builder.py
│   │   ├── qa.py
│   │   ├── rate_limit.py
│   │   ├── redact.py
│   │   ├── report.py
│   │   ├── resume_parser.py
│   │   ├── router.py
│   │   ├── safe_log.py
│   │   └── scorer.py
│   ├── config.py
│   ├── main.py
│   └── schemas.py
├── tests/
│   ├── fakes.py
│   ├── test_access.py
│   ├── test_config.py
│   ├── test_database.py
│   ├── test_documents.py
│   ├── test_errors.py
│   ├── test_handlers.py
│   ├── test_rate_limit.py
│   ├── test_redact.py
│   ├── test_report.py
│   ├── test_router.py
│   └── test_scorer.py
├── .env.example
├── .gitignore
├── README.md
└── requirements.txt
```

Package `__init__.py` files are omitted above.

## Setup on Windows

You need Python, a Telegram bot token from [@BotFather](https://t.me/BotFather) and an [OpenRouter](https://openrouter.ai) API key with access to the model.

Run these in PowerShell from the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

If PowerShell blocks activation, run this first. It applies to the current window only.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

If you already have a `.env` file, skip the `Copy-Item` step so it is not overwritten.

### Environment variables

```ini
OPENROUTER_API_KEY="your_api_key_here"
OPENROUTER_MODEL=openai/gpt-4o-mini
TELEGRAM_BOT_TOKEN="your_telegram_bot_token_here"
ALLOWED_USER_IDS=
AI_RATE_LIMIT=6
AI_RATE_WINDOW_SECONDS=60
```

`ALLOWED_USER_IDS` is required: one or more numeric Telegram user IDs separated by commas, such as `111111111,222222222` (not a `@username`). The bot will not start without it. Your ID can be shown by a Telegram ID bot such as [@userinfobot](https://t.me/userinfobot), which is a third-party service. Restart the bot after changing the list.

`AI_RATE_LIMIT` and `AI_RATE_WINDOW_SECONDS` are optional. By default each user gets 6 AI requests per 60 seconds. A profile, an analysis, a job link and a question each count once. Commands such as `/help` and `/status`, and cached scores, do not count.

`OPENROUTER_MODEL` is optional and defaults to `openai/gpt-4o-mini`. A replacement model must support structured output and the request parameters used here. Never commit `.env`.

### Run the bot

```powershell
python -m app.main
```

Run it as a module, not as `python app/main.py`. Keep the window open. Press `Ctrl+C` to stop.

## Commands

| Command | Action |
|---|---|
| `/start` | Introduction and command list |
| `/help` | Command list |
| `/resume` | Start pasting a resume |
| `/new` | Start a new job description or link |
| `/done` | Finish pasting |
| `/confirm` | Save the file you sent as your resume |
| `/status` | Check the saved resume |
| `/profile` | Show the extracted profile |
| `/score` | Score the active job |
| `/cancel` | Cancel pasting or discard an unconfirmed file |
| `/delete confirm` | Delete your stored data |

### Usage examples

| You send | The bot does |
|---|---|
| A PDF or DOCX resume, then `/confirm` | Saves the text and builds a profile |
| `/new`, the job text, then `/done` | Replies with a report and outreach message |
| A public job link | Fetches, analyses and replies, or asks you to paste the text |
| `How should I position my Python project for this role?` | Answers using your resume and the active job |

Do not put a link inside a question. It may be treated as a job link.

## Demo and expected output

1. Send `/start`.
2. Upload a resume, send `/confirm` and wait for "Profile ready".
3. Send `/new`, paste a job description and send `/done`.
4. Read the report and outreach message.
5. Ask a follow-up question about the job.

The report contains the match score with credit by category, a match summary, strengths, partial matches, skills to improve, experience gap, next steps and a note on unproven skills.

The outreach message follows this template:

```text
Hi [Hiring Manager],

I saw the <role> role at <company>. My skills include <skills> and I worked on <project>; my resume is attached. If it's not a fit, no problem, but I'd welcome a short chat.

Thank you
```

Parts that cannot be confirmed are left out or replaced with neutral wording. Add the recipient's name and attach your resume before sending.

## Testing

```powershell
python -m unittest discover -s tests -t . -v
```

There are 65 tests:

| File | Tests | Covers |
|---|---|---|
| `test_access.py` | 5 | Allowlist through the real Telegram dispatcher, token masking at startup |
| `test_config.py` | 4 | Allowlist and limit validation |
| `test_database.py` | 7 | Storage, user isolation, deletion, resume and job validation, file parsing |
| `test_documents.py` | 8 | Confirmation before saving a file, download and parsing failures |
| `test_errors.py` | 8 | AI and database failures, paste fallback, private data in logs |
| `test_handlers.py` | 9 | Paste flows, link handling, blocked addresses, length limits |
| `test_rate_limit.py` | 7 | Sliding window, concurrent requests, what counts |
| `test_redact.py` | 7 | Contact formats, every AI request, original kept locally |
| `test_report.py` | 5 | Duplicate merging and report contents |
| `test_router.py` | 4 | Link, job and question routing |
| `test_scorer.py` | 1 | Weight rescaling |

The tests use fake AI and Telegram network calls, so they need no keys and spend no credit. They do not measure the quality of AI answers, and do not directly cover redirect handling or quote verification.

## Security and privacy

- Only users in `ALLOWED_USER_IDS` reach the bot. The check runs before every command, message and file, and others get "Access denied." in private chats.
- AI requests are rate limited per user. Also set a spending limit on the API key.
- Before resume text is sent to OpenRouter, detected email addresses and phone numbers are replaced with `[EMAIL]` and `[PHONE]`. The same applies to reports, chat history and questions used in Q&A.
- **Redaction is pattern-based and can miss things.** Names, postal addresses, profile links, unusual formats (such as `name at example dot com`) and short local phone numbers without a country code are not removed. It can also hide some long numbers that are not phone numbers.
- Job descriptions are not redacted. Do not paste resume text as a job description.
- The original resume stays in the local `bot.db`, which is **not encrypted**.
- Text is still sent to OpenRouter and the model provider.
- Logs record error types and code locations, not resumes, jobs or questions. The bot token and API key are masked.
- Secrets are read from `.env`, which Git ignores, as it does `*.db`. Do not share either file, including inside a ZIP.
- Link fetching accepts only `http` and `https` on ports 80 and 443, without embedded credentials.
- Private and reserved addresses are blocked, redirects are rechecked, and the connection uses the checked IP address.
- Downloads are limited by size, time, redirect count and content type.
- `/delete confirm` removes your local database records. It does not delete Telegram chat history or data held by external services.

## Known Limitations and Future Improvements

| Current limitation | Future improvement |
|---|---|
| AI skill judgments can be inaccurate | Test against a labelled set of resumes and jobs |
| A new analysis may give a different score; cached reports stay the same | Measure variation and tighten the comparison rules |
| Simple matching and routing can misclassify inputs, such as a question containing a link | Improve routing rules and ask the user when unsure |
| Some links fail, especially login-protected or JavaScript-heavy pages | Keep the paste fallback; consider local browser rendering |
| Scanned resumes are unsupported (no OCR) | Add local OCR |
| English is assumed; other languages are untested | Add multilingual test cases and prompts |
| Outreach needs human review and a manually attached resume | Let the user enter a recipient name and edit the draft |
| Unfinished pastes and unconfirmed files are lost on restart | Persist this state in SQLite |
| Redaction can miss personal details, and `bot.db` is unencrypted | Improve detection; encrypt the database |
| Rate limit counts reset on restart and are not shared between processes | Store counts if the bot is ever run as several processes |
| The bot stops when the laptop sleeps or loses internet | Run it on an always-on machine |
| Redirect handling and quote verification lack direct tests | Add fetcher, analyzer and live integration tests |
| Messages are processed one at a time | Enable concurrent processing with per-user ordering |
| Large job pages are rejected before the description is isolated | Allow a larger page limit than job limit |
| The default model, `openai/gpt-4o-mini`, [shuts down on OpenAI's own API](https://developers.openai.com/api/docs/deprecations) on January 14, 2027. OpenRouter can also serve it [through other providers](https://openrouter.ai/openai/gpt-4o-mini), so this does not by itself end its availability there, but continued availability is not guaranteed | Check the model page around that date; test a replacement and set `OPENROUTER_MODEL` |
