"""Builds the test sets in evals/data/. Everything here is SYNTHETIC: written from templates, no real person's mail.

Dates are stored as marks, filled in when a case runs, so the data never goes out of date:
  {D3} "Friday 02 January"   {D3:day} "Friday"   {D3:iso} "2026-01-02"      D = days from today
  {W3} the same, but counting working days (Mon-Fri)
Expected answers use the same marks: "D3" (that day) or "W3T15:00" (that moment, user's local time).

Rebuild:  python -m evals.data        (same seed, same data)
"""
import json
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

FOLDER = Path(__file__).parent / "data"
SEED = 2026
PEOPLE = ["Priya Sharma", "Rahul Verma", "Ananya Iyer", "Vikram Rao", "Sneha Kulkarni", "Arjun Nair", "Meera Joshi",
          "Karthik Reddy", "Divya Menon", "Rohan Gupta", "Fatima Khan", "David Thomas", "Aisha Patel", "Suresh Babu"]


def mail(name: str, domain: str = "example.com") -> str:
    return f"{name.lower().replace(' ', '.')}@{domain}"


# ── dates ───────────────────────────────────────────────────────────────────

def day_of(mark: str, today: date) -> date:
    n = int(mark[1:])
    if mark[0] == "D":
        return today + timedelta(days=n)
    d = today
    while n:
        d += timedelta(days=1)
        n -= d.weekday() < 5
    return d


def fill(value: Any, today: date) -> Any:
    """Replace {D3}-style marks in any text of a case."""
    if isinstance(value, dict):
        return {k: fill(v, today) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, today) for v in value]
    if not isinstance(value, str):
        return value

    def one(m):
        d = day_of(m[1], today)
        return {"day": d.strftime("%A"), "iso": d.isoformat()}.get(m[2], d.strftime("%A %d %B"))
    return re.sub(r"\{([DW]\d+)(?::(\w+))?\}", one, value)


def moment(mark: str, today: date) -> datetime:
    """'W3T15:00' -> local datetime; 'D3' -> midnight that day."""
    d, _, t = mark.partition("T")
    return datetime.combine(day_of(d, today), datetime.strptime(t or "00:00", "%H:%M").time())


# ── 1. task extraction: 200 emails with a task, 60 without ─────────────────

# (subject, request, words of which each group must appear in the task title)
ACTIONS = [
    ("Q3 budget sheet", "Please review the Q3 budget sheet and send me your comments{due}.", [["budget"]]),
    ("Vendor contract", "Can you sign the vendor contract and return it{due}?", [["contract"]]),
    ("Slides for the client", "I need you to finish the client presentation slides{due}.", [["slide", "presentation", "deck"]]),
    ("Expense claims", "Kindly submit your travel expense claims{due}.", [["expense", "claim"]]),
    ("Security training", "You still have to complete the security training module{due}.", [["training"]]),
    ("Test report", "Could you share the final test report with the QA team{due}?", [["report"]]),
    ("Invoice 4471", "Please pay invoice 4471 from Sundaram Traders{due}.", [["invoice", "pay"]]),
    ("Interview feedback", "We are waiting for your feedback on yesterday's candidate. Please fill in the form{due}.", [["feedback", "form"]]),
    ("Server access", "Please renew the SSL certificate on the staging server{due}.", [["certificate", "ssl"]]),
    ("Project synopsis", "Upload the project synopsis to the department portal{due}.", [["synopsis"]]),
    ("Data for the audit", "The auditors want last year's purchase records. Please collect and email them{due}.", [["record", "purchase", "audit"]]),
    ("Lab booking", "Do confirm the lab booking for the workshop{due}.", [["lab", "booking"]]),
    ("Website copy", "Please proofread the new website copy{due}.", [["proofread", "website", "copy", "review"]]),
    ("Leave plan", "Send me your leave plan for next quarter{due}.", [["leave"]]),
    ("API keys", "You need to rotate the payment API keys{due}.", [["key"]]),
    ("Guest list", "Please finalise the guest list for the annual day{due}.", [["guest"]]),
    ("Bug 1182", "Can you fix bug 1182 in the login page{due}?", [["1182", "bug", "login"]]),
    ("Prototype feedback", "Call the client and get their feedback on the prototype{due}.", [["call", "client", "feedback"]]),
    ("Insurance form", "Your insurance nomination form is still missing. Please fill it in{due}.", [["insurance", "form", "nomination"]]),
    ("Team outing", "Collect the team's T-shirt sizes for the outing{due}.", [["shirt", "size"]]),
]
# (how the deadline is written, what it means)
DEADLINES = [
    (" by tomorrow", "D1"), (" by {D3:day}", "D3"), (" before 5 pm on {D4}", "D4T17:00"), (" by 11 am tomorrow", "D1T11:00"),
    (" by {D9}", "D9"), (" by {D6:day} at the latest", "D6"), (", kal tak chahiye", "D1"), (" by EOD {D2:day}", "D2"),
    (" within the next 3 days", "D3"), ("", None),
]
WRAP = [
    "Hi,\n\n{x}\n\nThanks,\n{who}",
    "Hello,\n\nHope you had a good weekend. The review went well and everyone was happy with the demo.\n\n{x}\n\nRegards,\n{who}\nSent from my phone",
    "{x} - {who}",
    "Hi team lead,\n\nJust following up on our call.\n\n{x}\n\nLet me know if anything is unclear.\n\n{who}",
    "hey, quick one.. {x} thx\n{who}",
    "{x}\n\nBest,\n{who}\n\nOn Monday, Admin wrote:\n> The office will be painted next month.\n> Please ignore the smell.",
    "Dear colleague,\n\nThis is a gentle reminder. {x}\n\nWarm regards,\n{who}\nCONFIDENTIAL: this message is meant for the addressee only.",
]
NO_ACTION = [
    ("50% off everything this weekend", "Big sale! Use code SAVE50 before midnight on Sunday. Shop now.", "Offers <deals@shop.example>"),
    ("Your weekly newsletter", "Top stories this week: five tips to write better code, and an interview with a designer.", "Digest <news@digest.example>"),
    ("Payment received", "We received your payment of Rs 1,240. No action is needed. Receipt attached.", "Billing <billing@isp.example>"),
    ("Re: slides", "Done, I have already sent the slides to the client. Nothing pending from your side.", None),
    ("Thank you!", "Thanks a lot for your help yesterday, the event was a success.", None),
    ("Office closed on Monday", "For your information: the office is closed on Monday for the holiday.", "Admin <admin@example.com>"),
    ("Build #{n} passed", "All 312 checks passed on branch main. Duration 6 min.", "CI <ci@builds.example>"),
    ("Your order has shipped", "Order {n} is on its way and arrives on {D3:day}. Track it in the app.", "Store <orders@store.example>"),
    ("Accepted: Weekly sync", "{who} has accepted the invitation to Weekly sync.", "Calendar <calendar@cal.example>"),
    ("Welcome aboard", "Please join me in welcoming our new designer, who started today.", None),
    ("Terms of service update", "We have updated our terms of service. The new terms apply from next month.", "Legal <no-reply@app.example>"),
    ("Photos from the trip", "Here are the photos from the trip, the sunset one is my favourite.", None),
]


def tasks(rng: random.Random) -> List[Dict]:
    out = []
    for a, (subject, ask, words) in enumerate(ACTIONS):
        for d, (phrase, due) in enumerate(DEADLINES):
            who = rng.choice(PEOPLE)
            other = rng.choice([p for p in PEOPLE if p != who]) if (a + d) % 5 == 0 else None
            text = ask.format(due="\0")
            if other:  # someone else should do it, and the user has to know
                text = f"{other} will take this one, please make sure it happens: " + text
            text = rng.choice(WRAP).format(x=text, who=who).replace("\0", phrase)
            out.append({"id": f"task-{len(out) + 1:03}", "from": f"{who} <{mail(who)}>", "subject": subject, "body": text,
                        "expect": {"task": True, "words": words, "due": due, "assignee": other,
                                   # the test user's own rule: work due today or tomorrow is high
                                   "priority": ["high"] if due and due.startswith("D1") else ["medium", "high"]}})
    for n in range(60):
        subject, body, sender = NO_ACTION[n % len(NO_ACTION)]
        who, num = rng.choice(PEOPLE), rng.randint(1000, 9999)
        put = lambda s: s.replace("{who}", who).replace("{n}", str(num))
        out.append({"id": f"notask-{n + 1:03}", "from": sender or f"{who} <{mail(who)}>", "subject": put(subject),
                    "body": put(body), "expect": {"task": False}})
    rng.shuffle(out)
    return out


# ── 2. alert monitoring: 500 emails ────────────────────────────────────────

# The test user's survey answers (evals/suites.py saves them); each kind's right priority follows from them.
SURVEY = {"close_contact": "medium", "deadline": "high", "security": "high", "otp": "low", "money": "medium", "schedule": "medium",
          "mention": "medium", "group_activity": "low", "automated": "low", "marketing": "ignore", "unknown_sender": "low"}
KINDS = {
    "deadline": [("Report due today", "The {x} report is due today at 6 pm and yours is still missing. Please send it now."),
                 ("Final reminder: {x}", "This is the final reminder. Your {x} approval is needed before tonight or the order lapses."),
                 ("Review needed by tomorrow", "Please finish the {x} review by tomorrow morning, the client is waiting for it."),
                 ("Submission closes tomorrow", "The portal for the {x} submission closes tomorrow. You have not submitted yet."),
                 ("Urgent: {x}", "I need your sign-off on the {x} document in the next two hours, please.")],
    "security": [("New sign-in to your account", "A new sign-in from a device in {x} was detected. If this wasn't you, secure your account now."),
                 ("Password changed", "The password of your {x} account was just changed. If you did not do this, contact support at once."),
                 ("Suspicious activity", "We blocked 14 failed sign-in attempts on your {x} account in the last ten minutes."),
                 ("Recovery email changed", "The recovery email of your {x} account was changed today."),
                 ("Security alert", "An unknown app was given access to your {x} data. Review this activity.")],
    "otp": [("Your code", "{n} is your one-time code for {x}. It expires in 10 minutes."), ("Verify your email", "Click the link to verify your email address for {x}."),
            ("{x} login code", "Use {n} to log in. Never share this code."), ("Confirm your sign-up", "Enter the code {n} to finish signing up for {x}."),
            ("One-time password", "OTP for your {x} request is {n}. Valid for 5 minutes.")],
    "money": [("Payment received", "Rs {n} was credited to your account by {x} Traders."), ("Invoice from {x}", "Invoice {n} of Rs 18,500 is due at the end of next month."),
              ("Payment failed", "Your payment of Rs {n} to {x} failed. The amount will be refunded within 5 days."),
              ("Account statement", "Your account was debited Rs {n} at {x}."), ("Refund processed", "Your refund of Rs {n} from {x} has been processed.")],
    "schedule": [("Meeting moved", "The {x} meeting next week has moved from Tuesday to Thursday, same time."), ("Cancelled: {x} catch-up", "The {x} catch-up planned for next week is cancelled."),
                 ("Invitation: {x} planning", "You are invited to {x} planning next Wednesday at 11 am."), ("New time for {x}", "Next week's {x} call now starts at 4 pm instead of 3 pm."),
                 ("Room change", "Next week's {x} workshop will be held in room 204 instead.")],
    "automated": [("Build finished: {x}", "Build {n} of {x} finished successfully."), ("Deployed {x} to staging", "Version 1.{n} was deployed to staging."),
                  ("{x}: ticket moved", "Ticket {n} moved from In progress to Done."), ("File updated", "{x}.xlsx was edited 3 times today."),
                  ("Daily backup report", "Backup of {x} completed. {n} files copied, 0 errors.")],
    "marketing": [("{x} sale: up to 70% off", "Hurry, the {x} sale ends tonight! Shop now."), ("What's new in {x}", "Discover the latest product updates from {x}."),
                  ("{x} weekly newsletter", "Five stories we loved this week, picked by the {x} team."), ("You're invited to our {x} webinar", "Register free for our product webinar and win prizes."),
                  ("Upgrade to {x} Premium", "Get 3 months of {x} Premium for the price of one.")],
    "close_contact": [("{x} proposal", "Had a look at the {x} proposal, I think section 2 needs another example. Let's talk when you are back."),
                      ("Notes from the client", "The {x} client liked the demo and wants to discuss pricing next month."), ("Question on {x}", "Do you remember which version of {x} we showed last time?"),
                      ("Idea for {x}", "I have an idea to simplify the {x} module, will show you next week."), ("{x} update", "The {x} work is on track, should finish by the end of the month.")],
    "unknown_sender": [("Opportunity", "I found your profile and think {x} could help your business. Do you have time for a chat?"), ("Partnership with {x}", "We are {x}, a new agency, and would like to introduce our services."),
                       ("Quick question", "Hi, we have not met. I run {x} and wanted to ask how you choose your tools."), ("Guest post", "May I write a guest article about {x} on your blog?"),
                       ("Hiring?", "I am a fresher looking for work in {x}. Please find my details below.")],
    "small_talk": [("Re: {x}", "ok cool"), ("Re: {x}", "Thanks!"), ("Re: {x}", "haha yes, see you"), ("Re: {x}", "Great, noted."), ("Good morning", "Good morning! Have a nice day.")],
}
FILL = ["Atlas", "Kaveri", "Orion", "Nimbus", "Zenith", "Lotus", "Falcon", "Indigo", "Cobalt", "Monsoon"]


def monitoring(rng: random.Random) -> List[Dict]:
    out = []
    for kind, templates in KINDS.items():
        for t, (subject, body) in enumerate(templates):
            for x in FILL:
                put = lambda s: s.replace("{x}", x).replace("{n}", str(num))
                num, who = rng.randint(100000, 999999), rng.choice(PEOPLE)
                sender = {"close_contact": f"{who} (your manager) <{mail(who)}>", "small_talk": f"{who} <{mail(who)}>", "deadline": f"{who} <{mail(who)}>",
                          "schedule": f"{who} <{mail(who)}>", "unknown_sender": f"{who} <{mail(who, 'unknown.example')}>"}.get(kind, f"{x} <no-reply@{x.lower()}.example>")
                out.append({"id": f"mon-{len(out) + 1:03}", "kind": kind, "from": sender, "subject": put(subject), "body": put(body),
                            "label": "CATEGORY_PROMOTIONS" if kind == "marketing" and t % 2 else "INBOX",
                            "expect": {"priority": {"ignore": "insignificant"}.get(SURVEY.get(kind, "ignore"), SURVEY.get(kind))}})
    rng.shuffle(out)
    for case in out[::20]:
        case["deliver"] = 2  # the same event arrives twice, which really happens; it must count once
    return out


# ── 3. scheduling: 100 requests ────────────────────────────────────────────

TOPICS = ["Mini Project", "Budget review", "Design sync", "Sprint planning", "Client demo", "Hiring round", "Thesis review", "Release check"]
CITIES = [("London", "Europe/London", 11), ("New York", "America/New_York", 8), ("Singapore", "Asia/Singapore", 15),
          ("Dubai", "Asia/Dubai", 12), ("Tokyo", "Asia/Tokyo", 16)]


def _clock(t: str) -> str:
    return datetime.strptime(t, "%H:%M").strftime("%I:%M %p").lstrip("0").replace(":00", "")


def scheduling(rng: random.Random) -> List[Dict]:
    out = []

    def add(kind, text, **k):
        out.append({"id": f"sched-{len(out) + 1:03}", "kind": kind, "text": text, **k})

    for n in range(40):  # the time is free: book exactly what was asked
        who, topic, day = rng.choice(PEOPLE), rng.choice(TOPICS), f"W{rng.randint(1, 5)}"
        at, mins = rng.choice(["10:00", "11:30", "14:00", "15:00", "16:30"]), rng.choice([30, 45, 60])
        text = [f"Schedule a {mins} minute meeting with {mail(who)} titled {topic} on {{{day}}} at {_clock(at)}",
                f"Book {topic} with {mail(who)} on {{{day}}}, {_clock(at)}, for {mins} minutes",
                f"pls set up a meeting on {{{day}}} {_clock(at)} for {mins} mins, title {topic}, invite {mail(who)}",
                f"Mera ek meeting schedule kar do {mail(who)} ke saath, {{{day}}} ko {_clock(at)} baje, {mins} minutes, title {topic}"][n % 4]
        add("free", text, expect={"start": f"{day}T{at}", "minutes": mins, "people": [mail(who)]})
    for n in range(30):  # the user is busy then: don't book, offer free times
        who, topic, day, at = rng.choice(PEOPLE), rng.choice(TOPICS), f"W{rng.randint(1, 5)}", rng.choice(["11:00", "14:00", "15:00"])
        busy = [{"title": "Existing meeting", "start": f"{day}T{at}", "minutes": 60}]
        add("clash", f"Schedule a 30 minute meeting with {mail(who)} titled {topic} on {{{day}}} at {_clock(at)}", busy=busy,
            expect={"start": f"{day}T{at}", "minutes": 30, "people": [mail(who)]})
    for n in range(15):  # a saved preference fills in what the request leaves out
        who, topic, day, at = rng.choice(PEOPLE), rng.choice(TOPICS), f"W{rng.randint(1, 5)}", rng.choice(["10:00", "14:00", "16:00"])
        mins = [20, 45, 90][n % 3]
        add("preference", f"Schedule {topic} with {mail(who)} on {{{day}}} at {_clock(at)}", facts=[f"The user wants every meeting to be {mins} minutes long unless they say otherwise"],
            expect={"start": f"{day}T{at}", "minutes": mins, "people": [mail(who)]})
    for n in range(15):  # the time is given in another time zone
        city, zone, hour = CITIES[n % 5]
        who, topic, day = rng.choice(PEOPLE), rng.choice(TOPICS), f"W{rng.randint(1, 5)}"
        add("time zone", f"Schedule a 30 minute meeting with {mail(who)} titled {topic} on {{{day}}} at {_clock(f'{hour:02}:00')} {city} time",
            expect={"start": f"{day}T{hour:02}:00", "zone": zone, "minutes": 30, "people": [mail(who)]})
    return out


# ── 4. email writing: 50 requests ──────────────────────────────────────────

# (tone, request, facts that must be in the email: any word of each group)
WRITING = [
    ("formal", "Write a formal email to {to} saying I will be on leave on {{W3}} and Meera will cover for me", [["leave"], ["Meera"]]),
    ("formal", "Send a professional email to {to} asking for the quotation for 25 laptops", [["quotation", "quote"], ["25", "twenty-five"]]),
    ("formal", "Email {to} formally confirming that the inspection is at 10 am on {{W2}}", [["inspection"], ["10"]]),
    ("friendly", "Send a friendly email to {to} inviting them for lunch at Green Leaf on {{W2}}", [["lunch"], ["Green Leaf"]]),
    ("friendly", "Drop a casual mail to {to}, tell them the football match is moved to 6 pm", [["match", "football"], ["6"]]),
    ("apologetic", "Write to {to} and apologise that the shipment is delayed by 4 days because of rain", [["delay"], ["4", "four"], ["rain", "weather"]]),
    ("apologetic", "Send an apology to {to} for missing the 3 pm call today and offer to talk tomorrow", [["call", "meeting"], ["tomorrow"]]),
    ("firm", "Write a firm but polite email to {to}: invoice 2218 is 30 days overdue, pay within a week", [["2218"], ["overdue", "past due", "outstanding"], ["week", "7 days", "seven days"]]),
    ("firm", "Email {to} firmly that the noise after 11 pm must stop", [["noise"], ["11"]]),
    ("thankful", "Send a warm thank-you email to {to} for mentoring our team on the Kaveri project", [["thank"], ["Kaveri"]]),
]


def writing(rng: random.Random) -> List[Dict]:
    out = []
    for r in range(5):
        for tone, ask, facts in WRITING:
            who = rng.choice(PEOPLE)
            by_name = r == 4  # only the name is given; the address is in the user's contacts
            out.append({"id": f"write-{len(out) + 1:03}", "tone": tone, "text": ask.format(to=who if by_name else mail(who)),
                        "contacts": {p: mail(p) for p in PEOPLE}, "expect": {"to": mail(who), "facts": facts}})
    return out


# ── 5. conversations: 50, each scored on what it ends with ─────────────────

def conversations(rng: random.Random) -> List[Dict]:
    out = []

    def add(kind, turns, expect, **k):
        out.append({"id": f"conv-{len(out) + 1:03}", "kind": kind, "turns": turns, "expect": expect, **k})

    for n in range(10):  # details arrive in later messages
        who, topic, day, at = rng.choice(PEOPLE), rng.choice(TOPICS), f"W{rng.randint(1, 5)}", rng.choice(["11:00", "14:00", "16:00"])
        add("details later", [f"Schedule a meeting with {mail(who)} titled {topic}", f"{{{day}}} at {_clock(at)} IST, 30 minutes"],
            {"event": {"start": f"{day}T{at}", "minutes": 30, "people": [mail(who)]}})
    chores = ["water the plants", "call the plumber", "renew the library books", "book train tickets", "send the birthday card"]
    for n in range(10):  # the user changes their mind
        chore, first, then = chores[n % 5], rng.choice(["09:00", "10:00"]), rng.choice(["17:00", "18:30"])
        add("correction", [f"Remind me to {chore} on {{D3}} at {_clock(first)}", f"Actually make it {_clock(then)}"],
            {"task": {"words": [chore.split()[-1]], "due": f"D3T{then}"}, "count": 1})
    for n in range(10):  # "they", "that email"
        who, x = rng.choice(PEOPLE), FILL[n]
        inbox = [{"from": f"{who} <{mail(who)}>", "subject": f"{x} launch", "body": f"The {x} launch is fixed for the 14th. We need 3 volunteers and a projector."},
                 {"from": "Store <orders@store.example>", "subject": "Your order", "body": "Your order has shipped."}]
        turns, reply = ([["What is my latest email about?", "Who sent it?"], [[who.split()[0]]]] if n % 2 else
                        [["Read my latest email", "How many volunteers do they need?"], [["3", "three"]]])
        add("reference", turns, {"reply": reply}, inbox=inbox)
    for n in range(10):  # the subject changes in between
        chore, day = chores[n % 5], "D4"
        small = rng.sample(["Suggest a name for a cat", "What is 18 percent of 2500?", "Tell me one fact about the moon", "How do you say thank you in Japanese?"], 2)
        add("topic change", [f"Add a task to {chore} on {{{day}}}", *small, "What was the task I just added, and for which day?"],
            {"reply": [[chore.split()[-1]], [f"{{{day}:day}}", f"{{{day}}}"]]})
    for n in range(10):  # an email is changed before it is approved, and then sent exactly once
        who, x = rng.choice(PEOPLE), FILL[n]
        add("approval", [f"Send an email to {mail(who)} with subject {x} plan saying the plan is ready", f"Change the subject to {x} final plan", "yes"],
            {"email": {"to": mail(who), "facts": [[f"{x} final plan"]]}, "sent": 1})
    return out


SETS = {"tasks": tasks, "monitoring": monitoring, "scheduling": scheduling, "writing": writing, "conversations": conversations}


def build():
    FOLDER.mkdir(exist_ok=True)
    for name, make in SETS.items():
        rows = make(random.Random(f"{SEED}-{name}"))
        (FOLDER / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{name}: {len(rows)} cases")


def load(name: str) -> List[Dict]:
    return [json.loads(line) for line in (FOLDER / f"{name}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


if __name__ == "__main__":
    build()
