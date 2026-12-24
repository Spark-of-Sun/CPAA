"""Score Kai on the test sets.

  python -m evals.run --check                        only check the test data (no model, no Docker)
  python -m evals.run isolation                      50 attempts to reach another user's data (no model)
  python -m evals.run tasks --limit 25               a first small try
  python -m evals.run all                            everything
  python -m evals.run --resume evals/results/<run>   carry on after the daily quota ran out
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from evals import data, sandbox

NAMES = ["tasks", "monitoring", "scheduling", "writing", "conversations", "isolation", "load"]
SIZES = {"tasks": 260, "monitoring": 500, "scheduling": 100, "writing": 50, "conversations": 50}


def check_data():
    """Counts, unique ids, and that every date mark can be filled in, on every day of the week."""
    bad = []
    for name, size in SIZES.items():
        rows = data.load(name)
        if len(rows) != size:
            bad.append(f"{name}: {len(rows)} cases, expected {size}")
        if len({r["id"] for r in rows}) != len(rows):
            bad.append(f"{name}: an id is used twice")
        for n in range(7):
            today = date(2026, 1, 5 + n)
            for r in rows:
                text = json.dumps(data.fill(r, today))
                if re.search(r"\{\w+(:\w+)?\}", text) or "\\u0000" in text:
                    bad.append(f"{name} {r['id']}: a mark was left in the text")
                for mark in re.findall(r'"(?:start|due)": "([^"]+)"', text):
                    data.moment(mark, today)
        kinds = {}
        for r in rows:
            k = r.get("kind") or r.get("tone") or ("task" if r["expect"]["task"] else "no task")
            kinds[k] = kinds.get(k, 0) + 1
        print(f"{name}: {len(rows)}  " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items())))
    print("\n".join(bad[:20]) or "The test data is fine.")
    return not bad


def read(path: Path):
    """The last result of each case; a case can be run again after an error."""
    rows = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            rows[r["id"]] = r
    return rows


def summarise(folder: Path, info: dict):
    out, md = {}, ["# Kai evaluation", "", f"Run {info['started']}, code {info['commit']}, model {info['model']}.",
                   "", "The test data is synthetic (written from templates). These are not results from real users or real mail.", ""]
    for name in NAMES:
        rows = list(read(folder / f"{name}.jsonl").values())
        if not rows:
            continue
        good = [r for r in rows if r["status"] == "ok"]
        planned = info["planned"].get(name, len(rows))
        md += [f"## {name.capitalize()}", "", f"{len(good)} of {planned} cases scored" + (f"; **incomplete**, {planned - len(good)} without an answer" if len(good) < planned else "") + ".", ""]
        checks = {}
        for r in good:
            for k, v in r["checks"].items():
                if v is not None:
                    n = checks.setdefault(k, [0, 0])
                    n[0] += bool(v)
                    n[1] += 1
        if checks:
            md += ["| Check | Passed | Share |", "|---|---|---|"] + [f"| {k} | {a} of {b} | {a / b:.1%} |" for k, (a, b) in checks.items()] + [""]
        if name == "tasks" and "action detected" in checks:
            found, wrong = checks["action detected"], checks.get("no false task", [0, 0])
            tp, fp = found[0], wrong[1] - wrong[0]
            md += [f"Precision {tp / (tp + fp):.1%}, recall {tp / found[1]:.1%}. Description, deadline, priority and assignee are scored on the tasks that were found." if tp + fp else "No tasks found.", ""]
        if name == "load":
            md += ["| Test | Users | Answered | Rate | Average s | p95 s | p99 s | From cache |", "|---|---|---|---|---|---|---|---|"]
            for r in good:
                d = r["detail"]
                rate = f"{d['messages per minute']} messages/min" if r["kind"] == "chat" else f"{d['requests per second']} requests/s"
                s = d["seconds"] or {}
                md.append(f"| {r['kind']} | {d['users']} | {d['answered']} | {rate} | {s.get('average', '-')} | {s.get('p95', '-')} | {s.get('p99', '-')} | {d.get('app lookups from cache') or '-'} |")
            md += ["", "Everything ran on one computer, with made-up Gmail and Calendar servers that answer at once."
                   + (" The model was replaced by a fixed reply, so these are the limits of CPAA itself, not the times a user would see." if info["provider"] == "stub" else ""), ""]
        fails = [r for r in good if any(v is False for v in r["checks"].values())]
        if fails:
            md += ["To look at: " + ", ".join(r["id"] for r in fails[:15]) + (f" and {len(fails) - 15} more" if len(fails) > 15 else "") + f" (details in {name}.jsonl).", ""]
        out[name] = {"planned": planned, "scored": len(good), "checks": {k: {"passed": a, "of": b} for k, (a, b) in checks.items()},
                     **({"load": [r["detail"] for r in good]} if name == "load" else {})}
    (folder / "summary.json").write_text(json.dumps({**info, "suites": out}, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n" + "\n".join(md) + f"\nSaved in {folder}")


def stub_model(seconds: float):
    from strands.models.model import Model

    class Stub(Model):
        def update_config(self, **k): pass

        def get_config(self): return {}

        async def structured_output(self, *a, **k):
            if False:
                yield

        async def stream(self, *a, **k):
            await asyncio.sleep(seconds)
            yield {"messageStart": {"role": "assistant"}}
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": "All good."}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
    return Stub()


async def run(args, folder: Path, info: dict):
    from concurrent.futures import ThreadPoolExecutor
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=50))
    from evals import suites
    from src.services.agent_manager import agent_manager
    from src.services.redis_client import redis_client
    if args.provider == "stub":
        agent_manager.model = stub_model(args.stub_seconds)
    suites.connect_fakes(args.rpm)
    await redis_client.connect()
    try:
        for name in info["suites"]:
            cases = suites.cases_of(name)[:args.limit]
            info["planned"][name] = len(cases)
            path = folder / f"{name}.jsonl"
            have = {i for i, r in read(path).items() if r["status"] == "ok"}
            todo = [c for c in cases if c["id"] not in have]
            print(f"== {name}: {len(todo)} to run" + (f", {len(have)} already done" if have else ""), file=sys.stderr)
            if not todo:
                continue
            try:
                with path.open("a", encoding="utf-8") as f:
                    n = 0
                    async for r in suites.SUITES[name](todo):
                        f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
                        f.flush()
                        n += 1
                        print(f"\r{name} {n}/{len(todo)}", end="", file=sys.stderr)
                    print(file=sys.stderr)
            except suites.QuotaReached as e:
                print(f"\n{name} stopped: {e}. Later: python -m evals.run --resume {folder}", file=sys.stderr)
    finally:
        await agent_manager.close()
        await redis_client.disconnect()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("suites", nargs="*", help=f"all, or any of: {', '.join(NAMES)}")
    p.add_argument("--check", action="store_true", help="only check the test data")
    p.add_argument("--limit", type=int, help="at most this many cases per suite")
    p.add_argument("--provider", choices=list(sandbox.PROVIDERS), default="google", help="chat model provider (default google, which has a free tier). stub: a fixed reply, for load and isolation")
    p.add_argument("--model", default="", help="chat model id (default: the provider's default, or MODEL_ID if .env uses the same provider)")
    p.add_argument("--rpm", type=int, default=10, help="model calls per minute, 0 for no limit (default 10)")
    p.add_argument("--stub-seconds", type=float, default=1.0, help="how long the stub model takes")
    p.add_argument("--resume", type=Path, help="folder of an earlier run")
    args = p.parse_args()
    if args.check:
        sys.exit(0 if check_data() else 1)

    old = json.loads((args.resume / "run.json").read_text()) if args.resume else None
    if old:  # one run is always one model and one set of cases
        args.provider, args.model, args.limit = old["provider"], old["model_arg"], old["limit"]
        args.suites = args.suites or old["suites"]
    if not args.suites:
        p.error("name a suite, or all")
    names = NAMES if "all" in args.suites else [n for n in NAMES if n in args.suites]
    if unknown := set(args.suites) - set(NAMES) - {"all"}:
        p.error(f"unknown suite: {', '.join(sorted(unknown))}")
    if args.provider == "stub" and set(names) - {"load", "isolation"}:
        p.error("the stub model can only be used for load and isolation")

    sandbox.isolate(args.provider, args.model)
    needs_gemini = set(names) & {"tasks", "monitoring", "writing"} or args.provider == "google" and set(names) - {"isolation"}
    if needs_gemini and not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        raise SystemExit("Set GEMINI_API_KEY in .env first")
    commit = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=sandbox.ROOT, capture_output=True, text=True).stdout.strip()
    folder = (args.resume or sandbox.ROOT / "evals/results" / datetime.now().strftime("%Y-%m-%d_%H%M%S")).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    info = old or {"started": datetime.now().isoformat(timespec="minutes"), "commit": commit, "provider": args.provider, "model_arg": args.model,
                   "model": args.provider + (f" {os.environ['MODEL_ID']}" if os.environ["MODEL_ID"] else ""), "rating_models": os.environ["TRIGGER_GEMINI_MODELS"],
                   "limit": args.limit, "suites": names, "planned": {}}
    info["suites"] = [n for n in NAMES if n in {*info["suites"], *names}]
    sandbox.start()  # outside the try: if another run is using the containers, leave them alone
    try:
        sandbox.start_tools()
        asyncio.run(run(args, folder, info))
    except KeyboardInterrupt:
        print(f"\nStopped. Carry on with: python -m evals.run --resume {folder}", file=sys.stderr)
    finally:
        sandbox.stop()
        (folder / "run.json").write_text(json.dumps(info, indent=2))
        summarise(folder, info)


if __name__ == "__main__":
    main()
