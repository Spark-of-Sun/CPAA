# Simulated user tests

Six simple tests of Kai. The users are **scripts, not real people**, and all emails and meetings are made up. They do not replace the pilot described in the paper.

Kai's real code runs. Only Gmail, Google Calendar and the database are replaced, with empty test versions.

| Test | What is sent | Passed when |
|---|---|---|
| hi | 15 users say "hi" at the same moment | Every user gets a reply |
| emails | 20 emails, 15 with a task and 5 without | The task, date and priority are right, or no task is made |
| conversations | 10 short chats | The last answer shows Kai remembers what was said |
| scheduling | 10 requests, 5 at a busy time | The meeting is right, or another time is offered |
| writing | 10 email requests | One email to the right person, with the facts, sent only after "yes" |
| privacy | 5 users with one secret task each | Each user sees only their own task |

## Files

- `data.json`: every message sent and the expected answer
- `run_tests.sh`: runs everything in one step
- `benchmark.py`: the six tests
- `kai.py`: starts Kai with the test database and the made-up Gmail and Calendar
- `results.json`: what was expected and what Kai really did, for every case
- `test.md`: the results as a table, written by the script
- `larger_run.json`, `larger_run/`: an earlier run on more cases

## Run it

Needs Docker and `GEMINI_API_KEY` in `.env`. From the project folder:

    ./tests/simulated_user/run_tests.sh          # all six
    ./tests/simulated_user/run_tests.sh hi       # only one

With the free Gemini key it changes to another free model when a limit is reached.
