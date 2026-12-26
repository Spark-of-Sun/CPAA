"""Gives the model its tools. The model decides what to use, not this file.

  1. Only apps this user has connected are considered.
  2. The message sets how much is loaded at the start: little for a simple question, more for
     each app it involves (tool_budget). The tools that fit it best go first.
  3. The model knows what else there is, and find_tools loads any of it, as often as it wants.

TOOL_ROUTING=strict goes back to a few tools picked by the words in the message (cheapest);
off sends every tool in full. Specialists (AGENT_MODE=multi) always get a few picked tools.
"""
import difflib
import json
import math
import os
import re
import time
from collections import Counter
from typing import Dict, Iterable, List, Optional, Set

from strands import ToolContext, tool

from src.services.action_guard import title_of

MAX_TOOLS = int(os.getenv("KAI_MAX_TOOLS", "30"))
TOOL_TOKENS = int(os.getenv("KAI_MAX_TOOL_TOKENS", "6000"))  # for the tools alone; everything else is 5,000 to 7,000 a step
FIND_TOOLS_LIMIT = 6  # at a time
MAX_APPS = 20
LISTED_NAMES = 300  # tools named in the prompt, for find_tools to load
STICKY_SECONDS = 30 * 60  # as long as Ergo keeps its cache
MIN_IMPLIED_SCORE = 2.0  # how well a message must match a tool when it names no app

# Words that mean an app without naming it. "email" also matches "emails".
TOOLKIT_KEYWORDS = {
    "GMAIL": ["email", "e-mail", "mail", "inbox", "unread"],
    "GOOGLECALENDAR": ["calendar", "schedule", "event", "meeting", "appointment", "agenda", "free slot", "free time",
                       "busy", "reschedule", "postpone"],
    "GOOGLEDRIVE": ["drive", "folder", "my files"],
    "ZOOM": ["video call"],
    "GOOGLEMEET": ["gmeet", "meet link", "meet call", "meet room"],
}
EMAIL_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

# "email Tara about lunch": email as the action, not "the email from Tara" or "email address"
_EMAIL_SOMEONE = re.compile(r"(?<!my )(?<!the )(?<!an )(?<!new )(?<!last )(?<!latest )(?<!unread )(?<!this )(?<!that )(?<!any )(?<!by )(?<!via )(?<!recent )(?<!from )"
                            r"\be?-?mail\s+(?!(?:about|from|of|for|in|on|is|was|id|ids|address|addresses|and|or|with|by|that|which|i|me|please|today|yesterday|tomorrow)\b)[a-z]")

# app -> [(action words, tools[, WEAK])]. WEAK rules only apply when no other rule of that app matched.
WEAK = "weak"
ACTION_RULES = {
    "GOOGLECALENDAR": [
        (["create", "add", "schedule", "book", "set up", "setup", "new", "plan", "put"], ["GOOGLECALENDAR_CREATE_EVENT"]),
        (["list", "show", "what", "upcoming", "agenda", "today", "tomorrow", "week", "check", "any"], ["GOOGLECALENDAR_EVENTS_LIST"], WEAK),
        (["find", "search", "when", "look"], ["GOOGLECALENDAR_FIND_EVENT"]),
        (["update", "change", "edit", "reschedule", "move", "postpone", "shift", "rename", "extend"],
         ["GOOGLECALENDAR_FIND_EVENT", "GOOGLECALENDAR_PATCH_EVENT"]),
        (["delete", "cancel", "remove", "clear"], ["GOOGLECALENDAR_FIND_EVENT", "GOOGLECALENDAR_DELETE_EVENT"]),
        (["free", "busy", "available", "availability", "slot"], ["GOOGLECALENDAR_EVENTS_LIST"]),
        (["attendee", "guest", "invitee", "participant"], ["GOOGLECALENDAR_FIND_EVENT", "GOOGLECALENDAR_PATCH_EVENT"]),
    ],
    "GMAIL": [
        (["send", "write", "compose", "mail to ", "email to ", "details to ", "tell"], ["GMAIL_SEND_EMAIL"]),
        (["draft"], ["GMAIL_CREATE_EMAIL_DRAFT", "GMAIL_LIST_DRAFTS", "GMAIL_SEND_DRAFT"]),
        (["reply", "respond"], ["GMAIL_FETCH_EMAILS", "GMAIL_REPLY_TO_THREAD"]),
        (["forward"], ["GMAIL_FETCH_EMAILS", "GMAIL_FORWARD_MESSAGE"]),
        (["read", "check", "inbox", "unread", "latest", "last", "recent", "new", "show", "search", "find", "any", "summar"],
         ["GMAIL_FETCH_EMAILS"], WEAK),
        (["attachment"], ["GMAIL_FETCH_EMAILS", "GMAIL_GET_ATTACHMENT"]),
        (["delete", "trash", "remove"], ["GMAIL_FETCH_EMAILS", "GMAIL_MOVE_TO_TRASH"]),
        (["contact", "address of", "email of", "email id of"], ["GMAIL_SEARCH_PEOPLE"]),
    ],
    "ZOOM": [
        (["create", "schedule", "set up", "setup", "new", "start", "book"], ["ZOOM_CREATE_A_MEETING"]),
        (["list", "upcoming", "show", "my meetings", "link", "details", "join", "password"], ["ZOOM_LIST_MEETINGS", "ZOOM_GET_A_MEETING"], WEAK),
        (["update", "change", "edit", "reschedule", "move", "postpone"], ["ZOOM_LIST_MEETINGS", "ZOOM_UPDATE_A_MEETING"]),
        (["delete", "cancel", "remove"], ["ZOOM_LIST_MEETINGS", "ZOOM_DELETE_A_MEETING"]),
        (["recording", "transcript", "summary", "notes"], ["ZOOM_LIST_ALL_RECORDINGS", "ZOOM_GET_MEETING_TRANSCRIPT", "ZOOM_GET_A_MEETING_SUMMARY"]),
    ],
    "GOOGLEDRIVE": [
        (["find", "search", "list", "where", "show", "look"], ["GOOGLEDRIVE_FIND_FILE"], WEAK),
        (["create", "upload", "save", "write", "new", "make"], ["GOOGLEDRIVE_CREATE_FILE_FROM_TEXT", "GOOGLEDRIVE_CREATE_FOLDER"]),
        (["share", "access", "permission"], ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_CREATE_PERMISSION"]),
        (["read", "open", "download", "content", "summar"], ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_DOWNLOAD_FILE"]),
        (["delete", "remove", "trash"], ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_GOOGLE_DRIVE_DELETE_FOLDER_OR_FILE_ACTION"]),
    ],
}
CORE_TOOLS = {
    "GOOGLECALENDAR": ["GOOGLECALENDAR_EVENTS_LIST"],
    "GMAIL": ["GMAIL_FETCH_EMAILS"],
    "ZOOM": ["ZOOM_LIST_MEETINGS"],
    "GOOGLEDRIVE": ["GOOGLEDRIVE_FIND_FILE"],
}

_STOP = set("the and for with that this from into about please can you your my me to a an of on in at is it be will tool "
            "tools using use what whats how do does did i we our have has get got are was were all any some new now today "
            "tomorrow just want need would could should tell give let us them him her his their if so or not no yes hey hi "
            "hello thanks ok okay by up out as its there here who when where which api account".split())
_SAME = {"msg": "message", "messages": "message", "post": "send", "write": "send", "make": "create", "add": "create", "raise": "create",
         "bug": "issue", "ticket": "issue", "remove": "delete", "erase": "delete", "change": "update", "edit": "update",
         "modify": "update", "show": "list", "see": "list", "view": "list", "fetch": "list", "retrieve": "list", "read": "list",
         "search": "find", "lookup": "find", "tweet": "tweet", "song": "track", "songs": "track", "people": "contact", "person": "contact",
         "bill": "invoice", "spreadsheet": "sheet", "folder": "folder", "repo": "repository", "pr": "pull"}
_AMBIGUOUS_NAMES = {"box", "front", "close", "reply", "linear", "notion", "discord", "you", "kit", "clay", "copper", "canvas", "bill",
                    "mem", "make", "render", "sentry", "square", "wave", "monday", "bolt", "coda", "height", "pipe", "loom", "fly"}
_NAME_CUES = re.compile(r"\b(in|on|to|from|via|using|with|into|my|the|check|open)\s+$")

_last_used: Dict[str, tuple] = {}  # user -> (time, [tool names])
_offered: Dict[str, tuple] = {}    # user -> (time, [names of the tools the model had]), latest first
MAX_CARRIED = 8

_KNOWN_WORDS = {w for words in TOOLKIT_KEYWORDS.values() for w in words if len(w) >= 6 and w.isalpha()}


def fix_typos(text: str) -> str:
    """"calender" -> "calendar": a slip in a word that decides which tools are loaded"""
    def fix(m):
        word = m.group(0)
        if word in _KNOWN_WORDS or word.rstrip("s") in _KNOWN_WORDS:
            return word
        close = difflib.get_close_matches(word, _KNOWN_WORDS, 1, 0.85)
        return close[0] if close else word
    return re.sub(r"[a-z]{6,}", fix, text)


def _name(t) -> str:
    return getattr(t, "tool_name", None) or getattr(t, "name", None) or str(t)


def _spec(t) -> Dict:
    try:
        return t.tool_spec
    except Exception:
        return {}


def tokens_of(t) -> int:
    return getattr(t, "tokens", None) or len(json.dumps(_spec(t), default=str)) // 4


def _stem(w: str) -> str:
    w = _SAME.get(w, w)
    for end in ("ing", "ies", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            w = w[:-len(end)] + ("y" if end == "ies" else "")
            break
    return _SAME.get(w, w).rstrip("e")


def _words(text: str) -> List[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w not in _STOP]


def _mentions(words: Iterable[str], text: str) -> bool:
    return any(re.search(r"\b" + re.escape(w), text) for w in words)


class ToolIndex:
    """Search index over one user's tools. Built once per tool list, then every lookup is instant."""

    def __init__(self, tools: list, slugs: Iterable[str] = ()):
        self.tools = {_name(t): t for t in tools}
        prefixes = sorted({s.upper() + "_" for s in slugs if s}, key=len, reverse=True)
        self.app: Dict[str, str] = {}
        self.by_app: Dict[str, List[str]] = {}
        self.docs: Dict[str, Counter] = {}
        seen: Counter = Counter()
        for n, t in self.tools.items():
            upper = n.upper()
            prefix = next((p for p in prefixes if upper.startswith(p)), upper.split("_", 1)[0] + "_")
            app = prefix[:-1]
            self.app[n] = app
            self.by_app.setdefault(app, []).append(n)
            words = Counter()
            for w in set(_words(n[len(prefix):].replace("_", " "))):
                words[w] += 3
            about = getattr(t, "search_text", None) or str(_spec(t).get("description", ""))[:300]
            for w in set(_words(about)):
                words[w] += 1
            self.docs[n] = words
            seen.update(words.keys())
        # Words found in the names of only one or two apps' tools ("directions", "playlist") identify them alone
        owners: Dict[str, Set[str]] = {}
        for n, doc in self.docs.items():
            for w, c in doc.items():
                if c >= 3 and len(w) >= 6:
                    owners.setdefault(w, set()).add(self.app[n])
        self.telling = {w for w, a in owners.items() if len(a) <= 2}
        total = len(self.tools) or 1
        self.idf = {w: math.log(1 + total / c) / math.log(1 + total) for w, c in seen.items()}  # 0..1, rare words weigh more
        self.names = {app: self._spellings(app) for app in self.by_app if app != "COMPOSIO"}

    @staticmethod
    def _spellings(app: str) -> re.Pattern:
        low = app.lower()
        forms = {low, low.replace("_", " "), low.replace("_", "")}
        if low.startswith("google") and "_" not in low and len(low) > 8:
            forms |= {"google " + low[6:]}
        return re.compile(r"\b(" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)) + r")\b")

    def named_apps(self, text: str) -> Set[str]:
        """Apps mentioned by name. Names that are ordinary words need a cue: "in linear", not "linear growth"."""
        found = {}
        for app, pattern in self.names.items():
            for m in pattern.finditer(text):
                if m.group(1) not in _AMBIGUOUS_NAMES or _NAME_CUES.search(text[:m.start()]):
                    found[app] = m.group(1)
        # "google drive" shouldn't also count as a "google" or "drive" app
        return {a for a, n in found.items() if not any(n != o and n in o.split() for o in found.values())}

    def rank(self, query: str, apps: Optional[Set[str]] = None, limit: int = 6, need: float = 0.0) -> List[str]:
        ignore = {w for a in apps or () for w in _words(a.replace("_", " ") + " " + a)}
        q = [w for w in dict.fromkeys(_words(query)) if w not in ignore]
        if not q:
            return []
        scored = []
        for n in (self.tools if apps is None else [n for a in apps for n in self.by_app.get(a, [])]):
            if self.app[n] == "COMPOSIO":
                continue
            doc = self.docs[n]
            score = sum(doc[w] * self.idf.get(w, 0) for w in q if w in doc)
            if score <= 0:
                continue
            extra = sum(1 for w, c in doc.items() if c >= 3 and w not in q)  # prefer CREATE_ISSUE over CREATE_ISSUE_LINK_TYPE
            in_name = sum(2 if w in self.telling else 1 for w in q if doc.get(w, 0) >= 3)
            scored.append((score - 0.4 * extra, in_name, n))
        scored.sort(key=lambda s: (-s[0], len(s[2]), s[2]))
        need = max(need, 0.55 * scored[0][0]) if scored else need  # weak runners-up only cost tokens
        return [n for s, in_name, n in scored if s >= need and (apps is not None or in_name >= 2)][:limit]


# "Book Mini Project with a@b.com, 4:30 PM" is a calendar request although it never says "meeting"
_CLOCK = re.compile(r"\b\d{1,2}([:.]\d\d)?\s*(am|pm|a\.m|p\.m|o'?clock|baje)\b|\b([01]?\d|2[0-3]):[0-5]\d\b")
_TOGETHER = re.compile(r"\b(with|saath|sath)\b")
_BOOK = re.compile(r"\b(book|set ?up|arrange|fix|block|call|sync|catch[ -]?up|interview|meet|demo|standup|1:1)\b")
_PLAN = re.compile(r"\b(schedule|book|set ?up|arrange|plan|invite)\b")
_MOVE = re.compile(r"\b(move|shift|push|prepone|postpone|reschedule|bring forward|change)\b")
_ADD_PERSON = re.compile(r"\b(add|invite|remove)\b.*\b(to|from)\b")
_NOT_BOOKING = re.compile(r"\b(remind|reminder|yaad|task|to-?do)\b")


def is_booking(text: str) -> bool:
    """A time and someone to share it with"""
    return bool(_CLOCK.search(text) and (_TOGETHER.search(text) or EMAIL_ADDRESS.search(text)) and not _NOT_BOOKING.search(text))


def relevant_apps(index: ToolIndex, text: str) -> Set[str]:
    text = fix_typos(text)
    named = index.named_apps(text)
    apps = set(named)
    for app, words in TOOLKIT_KEYWORDS.items():
        if app in index.by_app and _mentions(words, text):
            apps.add(app)
    # "zoom meeting" is Zoom, not also Calendar, unless other calendar words appear
    if apps & {"ZOOM", "GOOGLEMEET"} and "GOOGLECALENDAR" in apps - named:
        if not _mentions([w for w in TOOLKIT_KEYWORDS["GOOGLECALENDAR"] if w not in ("meeting", "schedule")], text):
            apps.discard("GOOGLECALENDAR")
    # "mail" inside another mail app's request ("send with mailchimp") isn't Gmail
    if "GMAIL" in apps - named and any("MAIL" in a or "OUTLOOK" in a for a in named - {"GMAIL"}):
        apps.discard("GMAIL")
    if EMAIL_ADDRESS.search(text) and "GMAIL" in index.by_app and not named and "GOOGLECALENDAR" not in apps \
            and _mentions(["send", "share", "tell", "details", "write"], text):
        apps.add("GMAIL")
    if not apps and "GOOGLECALENDAR" in index.by_app and is_booking(text) and _BOOK.search(text):
        apps.add("GOOGLECALENDAR")
    if "GOOGLECALENDAR" in index.by_app and not _NOT_BOOKING.search(text):
        if not apps and ((_MOVE.search(text) and _CLOCK.search(text)) or (_ADD_PERSON.search(text) and EMAIL_ADDRESS.search(text))):
            apps.add("GOOGLECALENDAR")  # "move Team sync to 4 pm", "add asha@x.com to Team sync"
        if "GOOGLEMEET" in apps and _CLOCK.search(text) and (_PLAN.search(text) or is_booking(text)):
            apps = (apps - {"GOOGLEMEET"}) | {"GOOGLECALENDAR"}  # a calendar event comes with its own Meet link
    return apps


def choose(index: ToolIndex, message: str) -> List[str]:
    """Names of the tools for this message, best first, within the limits."""
    text = fix_typos((message or "").lower())
    apps = relevant_apps(index, text)
    if not apps:
        picked = index.rank(text, None, 4, need=MIN_IMPLIED_SCORE)
    else:
        lists = []
        for app in sorted(apps)[:MAX_APPS]:
            rules = ACTION_RULES.get(app)
            if rules:
                hits = [r for r in rules if _mentions(r[0], text)]
                if app == "GMAIL" and EMAIL_ADDRESS.search(text) and not any(r[0][0] in ("reply", "forward", "delete", "draft") for r in hits):
                    hits = [ACTION_RULES["GMAIL"][0]]  # an address to write to: "email the plan to bob@x.com"
                elif app == "GMAIL" and not EMAIL_ADDRESS.search(text):
                    if _EMAIL_SOMEONE.search(text) and not any(len(r) < 3 for r in hits):
                        hits = [rules[0]] + hits
                    if any(r[0][0] in ("send", "draft", "forward") for r in hits):  # someone named, so their address is needed
                        hits = [(r[0], r[1][:1] + ["GMAIL_SEARCH_PEOPLE"] + r[1][1:]) if len(r) < 3 else r for r in hits]
                if app == "GOOGLECALENDAR" and is_booking(text) and all(len(r) > 2 for r in hits):
                    hits = [rules[0]] + hits  # "Meeting with Tara, Monday 3 PM": no action word, but it's a booking
                if app == "GOOGLECALENDAR":
                    change = next(r for r in rules if "reschedule" in r[0])
                    if _MOVE.search(text) and not _PLAN.search(text.replace("reschedule", "")):
                        hits = [change]  # not also the tool that makes a new event
                    elif EMAIL_ADDRESS.search(text) and _ADD_PERSON.search(text) and not _CLOCK.search(text) and not _mentions(["new", "create", "schedule"], text):
                        hits = [change]
                names = [n for r in ([r for r in hits if len(r) < 3] or hits) for n in r[1]] or CORE_TOOLS[app]
                names += CORE_TOOLS.get(app, [])  # whatever is asked, it can look things up first
                names = [n for n in dict.fromkeys(names) if n in index.tools]
            else:
                names = index.rank(text, {app}, 4) or index.rank("list get find", {app}, 2)
            lists.append(names)
        # one from each app in turn, so a limit never drops an app completely
        picked = [l[i] for i in range(max(map(len, lists), default=0)) for l in lists if i < len(l)]
    out, used = [], 0
    for n in dict.fromkeys(picked):
        cost = tokens_of(index.tools[n])
        if len(out) >= MAX_TOOLS or (out and used + cost > TOOL_TOKENS):
            break
        out.append(n)
        used += cost
    return out


def usual_tools(index: ToolIndex, app: str) -> List[str]:
    """An app's everyday tools: from the rules above, or for other apps the plainest ones for looking up, making and changing things"""
    names = [n for rule in ACTION_RULES.get(app, []) for n in rule[1]] + CORE_TOOLS.get(app, [])
    names = [n for n in dict.fromkeys(names) if n in index.tools]
    return names or index.rank("list get find search create send update delete", {app}, 10) or sorted(index.by_app.get(app, []), key=len)[:10]


def tool_budget(asked: int) -> int:
    """Tokens for tools at the start, by how many apps the message involves"""
    return min(TOOL_TOKENS, (1500, 3500, 5000)[asked] if asked < 3 else TOOL_TOKENS)


def loadable(index: ToolIndex, loaded: Iterable[str], message: str = "") -> str:
    """The names of all the user's other tools, so the model knows what find_tools can load. If there are very many,
    the apps in the message go first and the rest are only counted."""
    asked = relevant_apps(index, message.lower())
    have, lines, left = set(loaded), [], LISTED_NAMES
    many = len(index.tools) - len(have) > LISTED_NAMES  # otherwise always the same order, so it can be cached
    for app, names in sorted(index.by_app.items(), key=lambda a: (many and a[0] not in asked, a[0])):
        rest = sorted(n for n in names if n not in have)
        if app == "COMPOSIO" or not rest:
            continue
        shown = rest[:left]
        left -= len(shown)
        more = len(rest) - len(shown)
        lines.append(f"- {', '.join(shown)}{f', and {more} more: search for them in words' if more and shown else ''}" if shown
                     else f"- {app}: {more} tools, search for them in words")
    return "\n".join(lines)


def abilities(index: ToolIndex, local: Iterable = (), per_app: int = 25) -> str:
    """What the assistant can do for this user, read from the tools they really have: the model only sees the few
    chosen for a message, and would otherwise have to guess at the rest."""
    lines = []
    for app, names in sorted(index.by_app.items()):
        if app == "COMPOSIO" or not names:
            continue
        usual = [n for rule in ACTION_RULES.get(app, []) for n in rule[1] if n in index.tools]
        shown = list(dict.fromkeys(usual + sorted(names, key=lambda n: (len(n), n))))[:per_app]
        actions = [title_of(n).partition(": ")[2] or title_of(n) for n in shown]
        more = f", and {len(names) - len(shown)} more" if len(names) > len(shown) else ""
        lines.append(f"- {title_of(shown[0]).partition(': ')[0]}: {', '.join(actions)}{more}")
    for t in local:
        about = str(_spec(t).get("description") or "").strip().split("\n")[0]
        if about:
            lines.append(f"- {about}")
    return "\n".join(lines)


def is_certain(index: ToolIndex, message: str) -> bool:
    """A short request where the hand-written rules matched: the right tools are loaded, so
    find_tools would only tempt the model into an extra call."""
    text = message.lower()
    apps = relevant_apps(index, text)
    return bool(apps) and len(text.split()) <= 12 and all(
        app in ACTION_RULES and any(_mentions(r[0], text) for r in ACTION_RULES[app]) for app in apps)


def note_used(user_id: str, names: Iterable[str]):
    """Remember what a turn really used, for follow-ups that name no app."""
    names = [n for n in dict.fromkeys(names) if n]
    if names:
        _last_used[user_id] = (time.time(), names[-4:])


def last_used(user_id: str) -> List[str]:
    when, names = _last_used.get(user_id, (0, []))
    return names if time.time() - when < STICKY_SECONDS else []


def make_find_tools(user_id: str, index: ToolIndex, local: Optional[Dict] = None, hints: Optional[Dict[str, str]] = None):
    apps = sorted(a.replace("_", " ").title() for a in index.names)
    listing = ", ".join(apps[:40]) + (f" and {len(apps) - 40} more" if len(apps) > 40 else "") or "none"

    @tool(context=True, description=f"Load more tools, as many and as often as the job needs. Connected apps: {listing}. "
                                    "Give exact names from the list in your instructions, or say what you want to do. Then call what it returns.")
    def find_tools(query: str, tool_context: ToolContext) -> str:
        """
        Args:
            query: One or more exact tool names separated by commas, or the app and action in a few words, e.g. "slack send message".
        """
        registry = tool_context.agent.tool_registry
        exact = [n for n in dict.fromkeys(re.findall(r"[A-Za-z0-9_]+", query.upper())) if n in index.tools]
        if exact:
            for n in exact[:FIND_TOOLS_LIMIT]:
                if n not in registry.registry:
                    registry.register_tool(index.tools[n])
            print(f"find_tools -> {exact[:FIND_TOOLS_LIMIT]}")
            rules = {(hints or {}).get(index.app.get(n)) for n in exact} - {None}
            return "\n".join(["Loaded: " + ", ".join(exact[:FIND_TOOLS_LIMIT]), *sorted(rules)])
        text = query.lower()
        found = [t for n, t in (local or {}).items() if set(_words(n.replace("_", " "))) & set(_words(text))]
        apps_named = relevant_apps(index, text)
        hits = index.rank(text, apps_named or None, FIND_TOOLS_LIMIT) if apps_named else \
            index.rank(text, set(index.names), FIND_TOOLS_LIMIT, need=1.0)
        found = found[:2] + [index.tools[n] for n in hits]
        if not found:
            return ("That app can't do this." if apps_named else "Nothing found. The app may not be connected yet: "
                    "load connect_app to connect it.")
        if all(_name(t) in registry.registry for t in found):
            return f"You already have {', '.join(_name(t) for t in found)}."
        for t in found:
            if _name(t) not in registry.registry:
                registry.register_tool(t)
        print(f"find_tools({query!r}) -> {[_name(t) for t in found]}")
        rules = {(hints or {}).get(index.app.get(_name(t), _name(t))) for t in found} - {None}
        return "\n".join(["Loaded: " + ", ".join(_name(t) for t in found), *sorted(rules)])

    return find_tools


def names_first(picked: List[str], carried: List[str]) -> List[str]:
    """The tools for this message, then those of the last ones"""
    return picked + [n for n in carried if n not in picked]


def select_tools(user_id: str, message: str, index: ToolIndex, only: Optional[Set[str]] = None,
                 local: Optional[Dict] = None, hints: Optional[Dict[str, str]] = None, follow_up: bool = False) -> list:
    """The app tools for one agent call, plus find_tools. `only`: restrict to these apps (specialists).
    `follow_up`: keep the tools of the last few messages too, so "ok, get it from there" can still be acted on."""
    routing = os.getenv("TOOL_ROUTING", "on").strip().lower()
    if routing == "off":
        return [t for n, t in index.tools.items() if not only or index.app[n] in only]
    names = choose(index, message)
    if only is None and routing != "strict":
        # This is only the start: the model can load any other tool itself.
        asked = relevant_apps(index, message.lower())
        when, before = _offered.get(user_id, (0, []))
        carried = before if follow_up and time.time() - when < STICKY_SECONDS else []
        turns = [usual_tools(index, a) for a in sorted(asked)]  # one from each app in turn
        usual = [l[i] for i in range(max(map(len, turns), default=0)) for l in turns if i < len(l)]
        lookups = [n for a in sorted(index.by_app) for n in CORE_TOOLS.get(a, [])[:1]] if not asked else []
        room = tool_budget(max(len(asked), len({index.app[n] for n in carried if n in index.tools})))
        names, used = [], 0
        picked = choose(index, message)
        carried = [n for n in carried if n in index.tools]
        if carried and set(picked) <= set(carried):
            picked, usual, lookups, room = carried, [], [], TOOL_TOKENS  # exactly the last set does: the model has it cached
        for n in dict.fromkeys(names_first(picked, carried) + usual + lookups):
            if n not in index.tools:
                continue
            cost = tokens_of(index.tools[n])
            if len(names) < MAX_TOOLS and (used + cost <= room or not names):
                names.append(n)
                used += cost
        if names:
            _offered[user_id] = (time.time(), list(names))
        names.sort()  # the same order every time lets providers reuse what they have already read
        print(f"{len(names)}/{len(index.tools)} app tools ready, about {used:,} tokens; the rest can be loaded")
        return [index.tools[n] for n in names] + [make_find_tools(user_id, index, local, hints)]
    if only is not None:
        names = [n for n in names if index.app[n] in only] or index.rank(message, only, 4) \
            or [n for a in sorted(only) for n in CORE_TOOLS.get(a, []) if n in index.tools][:3]
    if not names:
        names = [n for n in last_used(user_id) if n in index.tools and (not only or index.app[n] in only)]
    certain = bool(names) and is_certain(index, message)
    if follow_up:
        when, before = _offered.get(user_id, (0, []))
        carried = [n for n in before if n in index.tools and n not in names] if time.time() - when < STICKY_SECONDS else []
        room = TOOL_TOKENS - sum(tokens_of(index.tools[n]) for n in names)
        for n in carried[:MAX_CARRIED]:
            room -= tokens_of(index.tools[n])
            if room < 0 or len(names) >= MAX_TOOLS:
                break
            names = names + [n]
            certain = False
        if names:
            _offered[user_id] = (time.time(), names)
    chosen = [index.tools[n] for n in names]
    print(f"{len(chosen)}/{len(index.tools)} app tools, about {sum(map(tokens_of, chosen)):,} tokens: {', '.join(names) or 'none'}")
    if certain:
        return chosen
    return chosen + [make_find_tools(user_id, index, local, hints)]
