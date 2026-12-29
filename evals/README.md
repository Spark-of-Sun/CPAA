# Evaluation

Scores Kai on labelled test data. The data is **synthetic**: written from templates, with invented people and
`example.com` addresses. Results describe how the code does on this data, not on real mail or with real users.

| Suite | Cases | What is scored |
|---|---|---|
| `tasks` | 200 emails with a task, 60 without | Task found (precision, recall), description, deadline, priority, assignee |
| `monitoring` | 500 emails, 25 of them delivered twice | Every email handled, once; right priority; urgent mail alerted, no false alarms |
| `scheduling` | 100 requests | Time, length and people; clashes noticed and free times offered; saved preferences; time zones |
| `writing` | 50 requests | Recipient, facts, nothing sent without approval; tone and content as judged by a model |
| `conversations` | 50 | Follow-ups, corrections, "they" and "that email", changes of subject, approvals |
| `isolation` | 50 attempts | A signed-in user trying to read, change or delete another user's data |
| `load` | 1, 5 and 15 users | Chat and API: average, p95, p99, share answered, rate, cache hits |

## Run

Needs Docker, the project's `.venv`, and `GEMINI_API_KEY` in `.env` (not for `isolation` or the stub).

```bash
source .venv/bin/activate
python -m evals.run --check                          # only the test data; no model, no Docker
python -m evals.run isolation --provider stub        # no model
python -m evals.run load --provider stub             # limits of CPAA itself, with a fixed reply instead of a model
python -m evals.run tasks scheduling --limit 5       # a small first try
python -m evals.run all                              # everything
python -m evals.run --resume evals/results/<run>     # carry on where it stopped
```

The free Gemini quota will probably not cover everything in one day. When it runs out the suite stops, keeps
what it has, and `--resume` does the rest later. `--rpm` sets the model calls per minute (default 10).
`load` ignores that limit, since waiting would be counted as Kai being slow, so with a real model it needs a paid key.

`--provider bedrock` tests the chat with the model used in production. **AWS charges for it.** Emails are still
rated by Gemini, as in the app.

## Results

Each run gets a folder in `evals/results/` (not committed): `summary.md`, `summary.json`, and one `.jsonl` per suite
with every question, answer and check. Cases the model never answered are reported as missing, not as passed or failed.

- Read some of the `.jsonl` before quoting a number: a check can be wrong too.
- "Model's opinion" for tone and content is exactly that. Read the emails.
- Quote results with the date, the model and the words "synthetic test data".
- With 8 messages per user, p99 of the chat test is close to the slowest single reply.

## Safety

The app runs against a throwaway Postgres and Redis in Docker and a made-up Gmail and Calendar. `sandbox.py` blanks
the other credentials from `.env` and refuses connections to anything but the model, so no real mail, calendar,
WhatsApp number or database is touched. (The API server that `load` starts has the blanked credentials but not the
connection block.) Test emails are sent to the model provider.

## Change the data

Edit the templates in `data.py`, then run `python -m evals.data`. The same code always gives the same data. Dates are
stored as marks such as `{W3}` (three working days from today) and filled in when a case runs.
