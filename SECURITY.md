# Security notes

These agents read text written by strangers (web pages, PDFs, code
in a repo) and pass it to Claude. Any of that text can try to give the model
instructions. So the rule in this project is: **the model's output is untrusted,
and safety is enforced in code, not in the prompt.**

## What an attacker could do if they fully controlled the model

| Agent | Untrusted input | What the model's answer can do | Worst case |
|---|---|---|---|
| To-do bot | Existing Todoist task text | Mark one of *your* new items as "already there" | A task is skipped, and the bot tells you which |
| Spending auditor | Merchant names in your CSV | Write an advice paragraph | Bad advice text. Totals are computed in code |
| Price watcher | The product page | Pick a price | It can only pick an amount the page shows next to a currency |
| Revision agent | Your PDF | Write flashcards and a summary | Wrong flashcards |
| Code reviewer | Files in the repo | Write a review | Wrong review. No links or images survive |

No agent lets the model run commands, send email, spend money, delete anything
or choose a URL to fetch. The only write to another service is the to-do bot
adding tasks you typed yourself.

## Attacks that were tested and fixed (16 Dec 2026)

Each has a regression test in `tests/test_agents.py`.

1. **Private key bodies were sent to the API.** The code reviewer masked only the
   `BEGIN PRIVATE KEY` header. Now files containing a key block, and files named
   like secrets, are never sent, and any line with a secret is masked whole.
2. **A symlink in a downloaded repo could leak a file from outside it.** Links are
   now skipped and every path must resolve inside the repo.
3. **Text hidden in a file could plant tracking images or phishing links in a
   report.** All model-written markdown now goes through `sanitize_markdown`.
4. **A product page could make the model report a made-up price.** The model can
   now only choose between prices the page really shows.

Tools run: Bandit (clean), pip-audit (no known vulnerable dependencies).

## What is still your job

- Keep `.env` private. It is git-ignored; never paste keys into code.
- The spending, revision and code-review agents send your data to the
  Claude API. Use `--no-llm` if you do not want that for a given file.
- Phone alerts through the public ntfy.sh server can be read by anyone who knows
  your topic name. Use a long random topic, or set `NTFY_TOKEN` / `NTFY_SERVER`.
- The code reviewer's secret scan uses patterns. It can miss an unusual secret,
  so do not point it at a repo that holds credentials you cannot afford to leak.
- Dependencies are not pinned to exact versions. Run `pip-audit` now and then.
