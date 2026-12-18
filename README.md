<h1 align="center">🤖 Useful AI Bots</h1>

<p align="center">
  <b>Five small AI agents that each do one real job.</b><br>
  Built in Python on the Claude API. One command each. Tested. Security-reviewed.
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="Built on the Claude API" src="https://img.shields.io/badge/built%20on-Claude%20API-D97757">
  <img alt="Tests: pytest" src="https://img.shields.io/badge/tests-23%20passing-2EA44F">
  <img alt="Bandit: clean" src="https://img.shields.io/badge/bandit-clean-2EA44F">
  <img alt="pip-audit: no known vulnerabilities" src="https://img.shields.io/badge/pip--audit-no%20known%20vulns-2EA44F">
</p>

---

## Meet the bots

| | Bot | What it does for you | Run it |
|---|---|---|---|
| ✅ | **To-do bot** | Asks what you want to add to tomorrow's list, skips anything already in Todoist, adds the rest | `python -m agents.todo_bot` |
| 💸 | **Spending auditor** | Reads a bank statement CSV, finds your subscriptions and shows where the money goes | `python -m agents.spending_auditor statement.csv` |
| 🔔 | **Price watcher** | Checks product pages and alerts you when a price drops or hits your target | `python -m agents.price_watcher` |
| 🎓 | **Revision agent** | Turns a lecture PDF into a summary sheet and flashcards, then quizzes you on your weak topics | `python -m agents.revision_agent make lecture.pdf` |
| 🔍 | **Code reviewer** | Scans a project for leaked keys and writes a plain-English review | `python -m agents.code_reviewer path/to/repo` |

## The idea: code first, AI second

Most "AI agents" hand everything to the model and hope. These don't. Normal code
does everything it can (maths, matching, parsing, safety checks) and Claude is
only called for the part that needs judgement. What Claude writes is then
checked by code again before anything is saved or sent.

```mermaid
flowchart LR
    A[Your input<br>tasks, CSV, PDF, URL, repo] --> B[Plain Python<br>parse, match, total, scan]
    B -->|only the unclear part| C[Claude API]
    C --> D[Safety layer<br>validate and clean the answer]
    B --> E[Result<br>report, alert, new tasks]
    D --> E
```

Take the to-do bot. "gym" and "Go to the gym" are matched by code, for free.
Only a pair like "bio ch 7" and "Biology textbook chapter 7" goes to
Claude, and "chapter 7" vs "chapter 8" is never treated as a duplicate.

## Quick start

```bash
git clone https://github.com/SaifMHAlrefay/Useful-AI-bots.git
cd Useful-AI-bots
pip install -r requirements.txt
copy .env.example .env        # Mac/Linux: cp .env.example .env
```

Open `.env` and add your keys:

| Key | Needed for | Where to get it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Every bot's AI step | [console.anthropic.com](https://console.anthropic.com) |
| `TODOIST_API_TOKEN` | To-do bot only | Todoist → Settings → Integrations → Developer |
| `NTFY_TOPIC` | Optional phone alerts | Any long random name, via the free [ntfy](https://ntfy.sh) app |

**Try it with no keys and no cost.** Every bot has a `--no-llm` or `--dry-run` mode:

```bash
python -m agents.spending_auditor data/statement.example.csv --no-llm
python -m agents.code_reviewer . --no-llm
```

## What the output looks like

<details open>
<summary><b>💸 Spending auditor</b> on the included sample statement</summary>

```text
# Spending audit (2026-09-03 to 2026-11-15)

Total spent: 824.47 across 10 payments.

## Recurring charges

| Merchant          | Amount | How often | Seen | Last charged | Cost per year |
|-------------------|--------|-----------|------|--------------|---------------|
| NETFLIX.COM AE    | 39.00  | monthly   | 3x   | 2026-11-03   | 468.00        |
| SPOTIFY STOCKHOLM | 21.99  | monthly   | 3x   | 2026-11-12   | 263.88        |

Recurring charges cost about 731.88 per year.
```
</details>

<details>
<summary><b>✅ To-do bot</b> (example session)</summary>

```text
[To-do bot] What do you want to add to tomorrow's to-do list?
> gym, bio ch 7, buy milk

[To-do bot] Added: buy milk
Skipped "gym" (already there as "Go to the gym")
Skipped "bio ch 7" (already there as "Biology textbook chapter 7")
```
</details>

<details>
<summary><b>🔍 Code reviewer</b> finding a leaked key</summary>

```text
## Secrets check

Fix these first. Remove the secret, put it in .env, and create a new key:
- x.py line 1: Anthropic API key
```

It tells you where the key is. It never prints the key, and it never sends it to the API.
</details>

## Safety

These bots read text written by strangers (web pages, PDFs, code in a repo), and
any of that text can try to give the model instructions. So the rule here is:
**the model's output is untrusted, and safety is enforced in code, not in the prompt.**

- 🧱 **No dangerous powers.** The model cannot run commands, send email, spend money, delete anything or pick a URL to fetch.
- 🧼 **Cleaned output.** Everything Claude writes goes through `sanitize_markdown`, which strips images, raw HTML and unknown links.
- 🔑 **Secrets stay local.** Key files and any line holding a secret are never sent to the API.
- 💯 **Maths in code.** Totals and prices are computed or verified by Python, never trusted from the model.
- 🧪 **Attacked on purpose.** Four working attacks were found, fixed, and turned into regression tests.

The full threat model, the attacks and what is still your responsibility are in **[SECURITY.md](SECURITY.md)**.

## Project layout

```text
agents/
├── common/
│   ├── llm.py           one small wrapper around the Claude API
│   ├── safety.py        cleans model output before it is saved
│   ├── notify.py        terminal + optional phone push
│   └── config.py        .env loading and paths
├── todo_bot.py          Todoist API + two-stage duplicate check
├── spending_auditor.py  CSV parsing + recurring-charge detection
├── price_watcher.py     structured-data price extraction, Claude as fallback
├── revision_agent.py    PDF → flashcards, weighted quiz
└── code_reviewer.py     secret scan, secrets masked before Claude sees code
tests/                   23 tests, no API key needed (Claude is faked)
data/                    sample files; your own data here is git-ignored
```

## Tests

```bash
python -m pytest
```

The tests replace Claude with a fake, so they run offline, instantly and for free.
They cover the duplicate logic, the statement parser, price extraction, the quiz
weighting, the secret scanner and one test per security fix.

## Run a bot on a schedule

**Windows:** Task Scheduler → Create Basic Task → Daily → Start a program →
`python` with arguments `-m agents.price_watcher`, and "Start in" set to this folder.

**Mac/Linux:** add a line to `crontab -e`, for example every day at 9 pm:

```cron
0 21 * * * cd /path/to/Useful-AI-bots && python -m agents.todo_bot
```

## Good to know

- Live calls to Claude and Todoist were not exercised by the test suite, so expect to adjust small things on first real run.
- The price watcher works best on shops that publish prices in their page data; unusual sites may need the Claude fallback.
- The spending auditor expects a CSV with date, description and amount columns.

## Built with

Python · [Claude API](https://docs.claude.com) · Todoist API · pypdf · pytest · Bandit · pip-audit

---

Made by **Saif Alrefay** · [@SaifMHAlrefay](https://github.com/SaifMHAlrefay)
