# Sohag Science Telegram Bot

A Flask-based Telegram webhook bot for Faculty of Science (Sohag University) students. It provides fast access to course materials and calculates cumulative GPA and target grade hour requirements directly from PDF academic transcripts.

## Features

- **Curriculum Navigation:** Dynamic reply-keyboard menus built from `Data/Map.json` and batched `copyMessages` delivery from a source Telegram channel.
- **PDF Transcript Analyzer:** Extracts and cleans Arabic academic transcript tables (`pdfplumber` + `pandas`), computes current GPA, and calculates required credit hours for higher grade targets.
- **Admin Forwarding:** Lets users forward questions/messages to an admin group after inline confirmation.
- **SQLite Persistence:** Stores user profiles, navigation paths, and conversation state safely in SQLite (WAL mode).
- **Webhook Security:** Validates `X-Telegram-Bot-Api-Secret-Token` using constant-time comparison (`hmac.compare_digest`).

## Project Structure

```text
├── main.py              # Flask app factory & /webhook, /health endpoints
├── settings.py          # Typed Settings dataclass loaded from environment
├── messages.py          # Arabic UI copy, button labels, and emojis
├── setup_webhook.py     # Standalone CLI script to register Telegram webhook
├── bot/
│   ├── api.py           # Typed Telegram Bot API client
│   ├── handlers.py      # Message, navigation, transcript, and callback handlers
│   ├── keyboards.py     # Reply & inline keyboard builders
│   ├── models.py        # Shared dataclasses & TypedDicts
│   ├── storage.py       # SQLite UserStore & read-only CurriculumStore
│   └── update.py        # Strict Telegram update parser
├── transcript/
│   ├── extraction.py    # PDF table extraction
│   ├── cleaning.py      # Arabic digit & transcript data cleaning
│   ├── calculations.py  # GPA & target grade hours calculations
│   ├── formatting.py    # HTML summary formatter
│   └── workflow.py      # End-to-end transcript pipeline
└── Data/
    ├── Map.json         # Curriculum menu hierarchy
    └── bot.db           # SQLite database (users, course_materials, submissions, raw_updates)
```

## Setup

1. **Install dependencies:**

   ```bash
   uv sync
   ```

2. **Configure environment variables:**

   ```bash
   cp .env.example .env
   ```

   Fill in your bot token, Telegram chat/group IDs, webhook URL, and generate a webhook secret:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

3. **Run locally:**

   ```bash
   uv run python main.py
   ```

4. **Register the webhook (after deploying):**
   ```bash
   uv run python setup_webhook.py
   ```
