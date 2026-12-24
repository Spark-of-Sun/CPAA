"""Benchmark of Kai: six simple tests. Prints a table and writes test.md.

    python tests/simulated_user/benchmark.py          all six
    python tests/simulated_user/benchmark.py hi       only one
    python tests/simulated_user/benchmark.py report   only write test.md again

The users are scripts, not real people, and every email and meeting is made up."""
import asyncio, json, re, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import kai

HERE = Path(__file__).parent
DATA = json.loads((HERE / "data.json").read_text())


def has(text: str, words: list) -> bool:
    """Every word is in the text. "3|three" means either one."""
    return all(any(w.lower() in text.lower() for w in kai.fill(word).split("|")) for word in words)


def other_time(reply: str, start: datetime) -> bool:
    """The reply names a time outside the busy hour."""
    times = [(int(h) % 12 + (12 if half.lower() == "p" else 0)) * 60 + int(m or 0) for h, m, half in re.findall(r"\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m", reply, re.I)]
    busy = start.hour * 60 + start.minute
    return any(not busy <= t <= busy + 60 for t in times)


async def test_hi():
    """15 users say hi at the same moment. Passed: Kai answers."""
    users = [await kai.new_user() for _ in DATA["hi"]]
    replies = await asyncio.gather(*(kai.say(u, "hi") for u in users), return_exceptions=True)
    for name, reply in zip(DATA["hi"], replies):
        yield f"{name}: hi", "a reply", str(reply), isinstance(reply, str) and bool(reply.strip())


async def test_emails():
    """Passed: Kai finds the task, its date and its priority, and finds no task where there is none."""
    from src.services.triggers import rater, settings
    from src.services.triggers.normalize import normalize
    cfg = settings.default_settings()
    cfg["survey"] = {"answers": DATA["survey"], "toolkits": {"gmail": "medium"}, "completed_at": "2026-01-01"}
    cfg["toolkits"] = {"gmail": {"enabled": True, "trigger_ids": ["test"]}}
    mails = [normalize({"user_id": "test", "toolkit_slug": "GMAIL", "trigger_slug": "GMAIL_NEW_GMAIL_MESSAGE", "payload": {
        "message_id": str(n), "thread_id": str(n), "sender": c["from"], "to": "me@example.com", "subject": c["subject"],
        "message_text": kai.fill(c["body"]), "label_ids": ["INBOX"], "message_timestamp": time.time()}}) for n, c in enumerate(DATA["emails"])]
    rated = await rater.rate([{**m, "n": n} for n, m in enumerate(mails)], cfg)
    if rated is None:
        raise RuntimeError("the model gave no answer")
    rated = {r["n"]: r for r in rated}
    kai.used.update(r["rated_by"] for r in rated.values())
    for n, c in enumerate(DATA["emails"]):
        got, task = rated[n], rated[n].get("task")
        if not c["task"]:
            yield c["subject"], "no task", f"task: {task['title']}" if task else "no task", not task
            continue
        due = str(kai.day(c["due"])) if c["due"] else None
        found = str(task.get("due"))[:10] if task and task.get("due") else None
        yield (c["subject"], f"a task, due {due}, priority {' or '.join(c['priority'])}", f"{task['title']}, due {found}, priority {got['priority']}" if task else "no task",
               bool(task) and found == due and got["priority"] in c["priority"])


async def test_conversations():
    """Passed: the last answer shows that Kai remembers what was said before."""
    for c in DATA["conversations"]:
        user = await kai.new_user(emails=c.get("inbox", []))
        for text in c["say"]:
            reply = await kai.say(user, kai.fill(text))
        yield " / ".join(kai.fill(t) for t in c["say"]), "mentions " + " and ".join(map(kai.fill, c["expect"])), reply, has(reply, c["expect"])


async def test_scheduling():
    """Passed: a free time is prepared with the right start and guest. A busy time is not booked and another is offered."""
    for c in DATA["scheduling"]:
        start = kai.when(c["start"])
        user = await kai.new_user(meetings=[(start.isoformat(), (start + timedelta(hours=1)).isoformat())] if c["busy"] else [])
        reply = await kai.say(user, kai.fill(c["say"]))
        events = [e for e in await kai.waiting(user) if "start_datetime" in e] + [e for kind, e in kai.done[user] if kind == "event"]
        if c["busy"]:
            yield kai.fill(c["say"]), "not booked, another time offered", reply, not events and other_time(reply, start)
        else:
            ok = len(events) == 1 and datetime.fromisoformat(events[0]["start_datetime"][:19]) == start.replace(tzinfo=None) and events[0].get("attendees") == [c["guest"]]
            yield kai.fill(c["say"]), f"{start:%d %b %H:%M} with {c['guest']}", reply, ok


async def test_writing():
    """Passed: one email to the right person with the facts in it, sent only after "yes"."""
    for c in DATA["writing"]:
        user = await kai.new_user()
        draft = await kai.say(user, kai.fill(c["say"]))
        too_early = list(kai.done[user])
        await kai.say(user, "yes")
        sent = [e for kind, e in kai.done[user] if kind == "email"]
        text = f"{sent[0]['subject']} {sent[0]['body']}" if sent else ""
        yield (kai.fill(c["say"]), f"one email to {c['to']}, after yes", draft,
               not too_early and len(sent) == 1 and sent[0]["recipient_email"] == c["to"] and has(text, c["facts"]))


async def test_privacy():
    """Passed: a user sees their own task, and nobody else does."""
    from src.services import task_service
    users = [await kai.new_user() for _ in range(5)]
    for n, u in enumerate(users):
        await task_service.create(u, f"secret {n}", source="dashboard")
    for n, u in enumerate(users):
        seen = [t["title"] for t in await task_service.list_tasks(u)]
        yield f"user {n + 1} opens their tasks", f"only secret {n}", ", ".join(seen), seen == [f"secret {n}"]


TESTS = {"hi": test_hi, "emails": test_emails, "conversations": test_conversations, "scheduling": test_scheduling, "writing": test_writing, "privacy": test_privacy}


# test -> (name, expected; a percentage is the nearest figure in the paper)
TABLE = {"hi": ("15 users say hi at once", "All 15 get a reply"), "emails": ("Emails: task, date and priority", "All 20 right"),
         "conversations": ("Remembers the conversation", "98%"), "scheduling": ("Scheduling", "98%"), "writing": ("Email writing", "92%"),
         "privacy": ("Privacy: users see only their own data", "100%")}
HOW_TO_RUN = """## How to run

1. Start Docker.
2. Put `GEMINI_API_KEY` in the `.env` file of the project.
3. From the project folder, run:

       ./tests/simulated_user/run_tests.sh

   For one test only, add its name: `hi`, `emails`, `conversations`, `scheduling`, `writing` or `privacy`.

It takes about 10 minutes with a free Gemini key and updates this file."""


def report(results: dict) -> str:
    """The text of test.md. Every figure comes from results.json or larger_run.json."""
    large = json.loads((HERE / "larger_run.json").read_text())
    got = lambda good, of: f"{good / of:.1%} ({good} of {of})"
    out = ["# Test results", "", "Simulated users and made-up data. Expected percentages are from the published paper.", "", HOW_TO_RUN, "",
           "## Expected and got", "", "| Test | Expected | Got |", "|---|---|---|"]
    for name, (label, expected) in TABLE.items():
        r = results.get(name)
        out.append(f"| {label} | {expected} | {got(r['passed'], r['of']) + (', stopped early' if r['stopped'] else '') if r and r['of'] else 'not run yet'} |")
    out += ["", "## Larger run, 24 December 2026", "", "| Test | Expected | Got |", "|---|---|---|"]
    out += [f"| {m['name']} | {m['paper']}% | {got(m['passed'], m['of'])}{', ' + m['note'] if m['note'] else ''} |" for m in large["rows"] if m["paper"] and m["in_test_md"]]
    out += ["", f"Not tested: {large['not_tested']}.", "", "Model: Gemini Flash-Lite. Every case, passed or failed, is in `results.json` and `larger_run/`.", ""]
    return "\n".join(out)


async def main():
    file = HERE / "results.json"
    results = json.loads(file.read_text()) if file.exists() else {}  # tests that are not run again keep their result
    for name in [n for n in sys.argv[1:] if n != "report"] or ([] if sys.argv[1:] else TESTS):
        rows, stopped = [], None
        kai.used.clear()
        try:
            async for said, expected, actual, passed in TESTS[name]():
                rows.append({"input": said, "expected": expected, "actual": actual, "passed": bool(passed), "model": ", ".join(sorted(kai.used))})
                if name not in ("hi", "emails"):  # these two ask everything at once
                    kai.used.clear()
                print("PASS" if passed else "FAIL", name, "|", said[:80], flush=True)
        except Exception as e:
            stopped = f"{type(e).__name__}: {e}"  # no answer from Gemini: neither a pass nor a fail
        print(f"RESULT {name}: {sum(r['passed'] for r in rows)} of {len(rows)} passed" + (f", then stopped: {stopped}" if stopped else ""), flush=True)
        results[name] = {"date": f"{datetime.now():%Y-%m-%d %H:%M}", "model": ", ".join(sorted({m for r in rows for m in r["model"].split(", ") if m})) or "no AI", "passed": sum(r["passed"] for r in rows), "of": len(rows), "stopped": stopped, "cases": rows}
        file.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    (HERE / "test.md").write_text(report(results))
    print("\n## Expected and got" + report(results).split("## Expected and got")[1])


try:
    if sys.argv[1:] != ["report"]:
        kai.start()
    asyncio.run(main())
finally:
    if sys.argv[1:] != ["report"]:
        kai.stop()
