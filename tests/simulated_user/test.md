# Test results

Simulated users and made-up data. Expected percentages are from the published paper.

## How to run

1. Start Docker.
2. Put `GEMINI_API_KEY` in the `.env` file of the project.
3. From the project folder, run:

       ./tests/simulated_user/run_tests.sh

   For one test only, add its name: `hi`, `emails`, `conversations`, `scheduling`, `writing` or `privacy`.

It takes about 10 minutes with a free Gemini key and updates this file.

## Expected and got

| Test | Expected | Got |
|---|---|---|
| 15 users say hi at once | All 15 get a reply | 100.0% (15 of 15) |
| Emails: task, date and priority | All 20 right | 90.0% (18 of 20) |
| Remembers the conversation | 98% | 100.0% (10 of 10) |
| Scheduling | 98% | 100.0% (10 of 10) |
| Email writing | 92% | 100.0% (10 of 10) |
| Privacy: users see only their own data | 100% | 100.0% (5 of 5) |

## Larger run, 24 December 2026

| Test | Expected | Got |
|---|---|---|
| Emails detected | 97% | 100.0% (500 of 500) |
| Action items, precision | 97% | 100.0% (194 of 194) |
| Deadline | 94% | 98.5% (191 of 194) |
| Assignee | 89% | 98.5% (191 of 194) |
| Priority | 91% | 99.5% (193 of 194), after the ranking fix |
| Conversation memory | 98% | 100.0% (50 of 50) |
| Clash noticed and another time offered | 98% | 100.0% (23 of 23), 78 of 100 requests run |
| Another user's data blocked | 100% | 100.0% (50 of 50) |
| Messages answered with 100 users | 99.6% | 100.0% (800 of 800), fixed reply instead of AI |

Model: Gemini Flash-Lite. Every case, passed or failed, is in `results.json` and `larger_run/`.
