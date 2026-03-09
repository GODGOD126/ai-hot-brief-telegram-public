# AI Hot Brief Telegram Public

Public-facing repository packaging for the `ai-hot-brief-telegram-public` skill.

This skill helps Codex build a Chinese AI digest for Telegram with a strict two-stage workflow:

1. Run a bundled Stage 1 collector to build a candidate pool.
2. Do a mandatory Stage 2 live-web review and final ranking.
3. Send the final brief with the bundled Telegram sender helper.

## What Third-Party Users Need

- Python 3.10+
- `pip install -r requirements.txt`
- A writable workspace
- Telegram credentials via environment variables or a workspace `.env` file

Required environment variables:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `TELEGRAM_TIMEOUT_SECONDS` optional, default `30`

## Install

If this repository is published with the skill at the repository root:

```bash
npx skills add <owner>/<repo>
```

If this repository is published as a collection repo with multiple skills:

```bash
npx skills add <owner>/<repo> --skill ai-hot-brief-telegram-public
```

Codex-local manual install also works by copying the folder into `~/.codex/skills/`.

## Quick Start

1. Install Python dependencies:

```bash
python -m pip install -r requirements.txt
```

2. Create a `.env` file in the workspace where you want the brief to run:

```text
TELEGRAM_BOT_TOKEN=123456789:replace-with-your-bot-token
TELEGRAM_CHAT_ID=123456789
TELEGRAM_TIMEOUT_SECONDS=30
```

3. Use the skill in a writable workspace. Stage 1 writes to `output/briefings/` and creates that directory if it does not already exist.

4. Stage 1 candidate-pool build:

```powershell
python "<skill-dir>/scripts/build_brief.py" --cwd "." --window-minutes 120 --runtime-budget-seconds 600 --x-budget-seconds 180 --hot-count 5 --watch-count 5 --skip-send
```

5. After Codex finishes Stage 2 ranking and rewrites `output/briefings/latest.txt`, send it with the bundled helper:

```powershell
python "<skill-dir>/scripts/send_brief.py" --message-file "./output/briefings/latest.txt"
```

## Third-Party Usability Notes

- The skill no longer depends on a project-local `main.py` or PowerShell sender wrapper.
- Stage 1 works in any writable workspace with Python and `requests`.
- Final send works in any workspace that exposes valid Telegram credentials.
- Stage 2 ranking is still intentionally agent-driven. The skill does not auto-decide the final 5 hot items plus 5 watch items during Stage 1.
- `agents/openai.yaml` is optional Codex metadata. The core `skills.sh` compatibility comes from `SKILL.md` plus the bundled scripts and references.

## Repository Layout

```text
.
|-- SKILL.md
|-- README.md
|-- .env.example
|-- requirements.txt
|-- agents/
|   `-- openai.yaml
|-- references/
|   |-- output-style.md
|   `-- source-policy.md
`-- scripts/
    |-- build_brief.py
    `-- send_brief.py
```
