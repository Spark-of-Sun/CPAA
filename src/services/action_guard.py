"""Approval gate for agent actions that reach other people or destroy data.

The check is in code, not in the prompt, so text inside an email or document can't
talk the model past it:
  1. Before each tool call, needs_approval() decides. A risky call is cancelled and held.
  2. The user is shown the exact held arguments, rendered here rather than by the model.
     Creating a calendar event also triggers a clash check (availability.py).
  3. "yes" runs exactly those arguments (AgentManager._execute_approved). Any other
     message drops the held action.
"""
import threading
import asyncio
import json
import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from strands.hooks import AfterToolCallEvent, BeforeToolCallEvent

from strands.tools.tools import PythonAgentTool

from src.services import availability, metrics
from src.services.redis_client import redis_client
from src.clock import in_words
from src.services.token_saver import compact_result, local_times, plain_email
from src.services.triggers import crypto

PENDING_TTL = 15 * 60
NOTE_TTL = 60 * 60

# Tools that run inside CPAA and only touch the user's own memories and tasks
LOCAL_TOOLS = {"memory", "find_tools", "add_task", "list_tasks", "update_task",
               "search_chat_history", "search_knowledge", "save_knowledge", "check_availability", "connect_app",
               "ask_email_agent", "ask_calendar_agent", "ask_conflict_agent", "ask_extraction_agent", "ask_workspace_agent"}

# Local tools that change something, so a failed turn must not simply be run again
LOCAL_WRITES = {"memory", "add_task", "update_task", "save_knowledge", "connect_app"}

# Any of these makes a tool a write, whatever its first word is (FIND_REPLACE, FIND_OR_CREATE, CREATE_LIST)
_WRITES = {"CREATE", "ADD", "INSERT", "UPDATE", "UPSERT", "PATCH", "DELETE", "REMOVE", "REPLACE", "TRASH", "SEND", "SET",
           "MOVE", "UPLOAD", "EXECUTE", "RUN", "CANCEL", "MERGE", "INVITE", "PUBLISH", "TRANSFER", "REVOKE", "CLEAR"}
_READ_FIRST = {"GET", "GETS", "LIST", "LISTS", "FETCH", "FETCHES", "SEARCH", "SEARCHES", "FIND", "FINDS",
               "RETRIEVE", "RETRIEVES", "QUERY", "READ", "EXPORT", "DOWNLOAD", "CHECK", "COUNT", "LOOKUP"}
_RISKY = re.compile(r"^(SEND|ARCHIV|REPL(Y|IES)|FORWARD|DELET|REMOV|TRASH|CLEAR|EMPTY|INVIT|SHAR(E|ING)|UNSHARE|POST|"
                    r"PUBLISH|CANCEL|PERMISSION|TRANSFER|WIPE|PURGE|REVOKE|EXECUTE|RUN|ACLS?$|COLLABORATOR|MEMBER|REFUND|MERG|REPLAC|"
                    r"PAY(MENT|OUT)?S?$|CHARGE)")
# Meetings that already exist may have other people in them, who aren't named in the call
_AFFECTS_OTHERS = re.compile(r"^(UPDATE|PATCH|MOVE|EVENTS_MOVE|BATCH|END)_.*(EVENTS?|MEETINGS?|WEBINARS?|CONFERENCE)(_|$)|^BATCH_EVENTS|^EVENTS_MOVE|REGISTRANT|^UPDATE_SPACE")
_SQL_WRITE = re.compile(r"\b(insert\s+into|update\s+\S+\s+set|delete\s+from|merge\s+into|drop|alter|truncate|grant|revoke|create|"
                        r"call|execute)\b", re.I)
_PEOPLE_KEY = re.compile(r"attendee|invitee|guest|participant|recipient|forward", re.I)

HELD = "HELD"
HELD_MESSAGE = (
    "HELD FOR APPROVAL: not done yet. The system now shows the user the details and asks yes or no. Don't call it again, "
    "say it was done, or ask for approval yourself. Finish anything else that doesn't depend on it. If it refers to an item "
    "only by ID, say in one line what that item is. If there is nothing else to say, reply with exactly: " + HELD
)

_YES = {"yes", "y", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed", "approve", "approved",
        "go ahead", "do it", "send it", "send", "yes send it", "yes please", "yes go ahead", "yes do it", "yes please send it", "haan", "ha",
        "haan ji", "ha ji", "haan bhej do", "ha bhej do", "bhej do", "haan bhejo", "haan kar do", "ha kar do", "kar do", "theek hai", "thik hai"}
_NO = {"no", "n", "nope", "nah", "cancel", "cancel it", "stop", "don't", "dont", "don't send", "dont send",
       "don't send it", "dont send it", "no thanks", "nahi"}


_EMPTY = {"", "none", "null", "true", "false", "[]", "{}"}  # not an actual person


def _has_people(value: Any) -> bool:
    """True if any attendee/invitee/recipient-like argument is filled in."""
    if isinstance(value, dict):
        return any((_PEOPLE_KEY.search(str(k)) and str(v).lower() not in _EMPTY) or _has_people(v)
                   for k, v in value.items())
    if isinstance(value, list):
        return any(_has_people(v) for v in value)
    return False


def _writes_sql(words: List[str], args: Any) -> bool:
    return bool({"QUERY", "SQL"} & set(words)) and bool(_SQL_WRITE.search(json.dumps(args, default=str)))


def needs_approval(name: str, args: Dict) -> bool:
    if name in LOCAL_TOOLS:
        return False
    words = name.upper().split("_")
    if words[0] == "COMPOSIO":  # helper tools; some of them can run any other tool
        return any(w in ("EXECUTE", "BASH", "WORKBENCH", "REMOTE", "MANAGE") for w in words)
    words = words[1:]
    if _writes_sql(words, args):
        return True
    if is_read_only(name, args):
        return False
    if any(_RISKY.match(w) for w in words):
        return True
    if _AFFECTS_OTHERS.search("_".join(words)):
        return True
    if ("MESSAGE" in words or "COMMENT" in words) and any(w in ("CREATE", "ADD", "SCHEDULE") for w in words):
        return True
    if "DRAFT" in words:  # saving a draft reaches nobody (SEND_DRAFT is caught above)
        return False
    return _has_people(args)


def _fix_newlines(value: Any) -> Any:
    """Some models double-escape line breaks, which would put a literal \\n in an email."""
    if isinstance(value, dict):
        return {k: _fix_newlines(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_fix_newlines(v) for v in value]
    if isinstance(value, str) and "\n" not in value:
        return value.replace("\\r\\n", "\n").replace("\\n", "\n")
    return value


_EVENT_TOOLS = {"GOOGLECALENDAR_CREATE_EVENT", "ZOOM_CREATE_A_MEETING"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _emails(text: str) -> set:
    return {e.lower().rstrip(".") for e in _EMAIL.findall(text)}


def _people(args: Any) -> set:
    """Addresses in attendee/recipient-like arguments only"""
    if isinstance(args, dict):
        return set().union(*[_emails(str(v)) if _PEOPLE_KEY.search(str(k)) else _people(v) for k, v in args.items()], set())
    if isinstance(args, list):
        return set().union(*[_people(v) for v in args], set())
    return set()


_TARGET_KEY = re.compile(r"(^|_)(ids?|to|cc|bcc|channel|chat|phone|start|repo|owner|path|file|folder|page|database|calendar)(_|$)|"
                         r"attendee|invitee|recipient|Id$|start_?(date|time)", re.I)


def _target(args: Any, key: str = "") -> set:
    """What an action is aimed at: who, where and when, without the wording"""
    if isinstance(args, dict):
        return set().union(*[_target(v, str(k)) for k, v in args.items()], set())
    if isinstance(args, list):
        return set().union(*[_target(v, key) for v in args], set())
    return {f"{key}={args}".lower()} if _TARGET_KEY.search(key) and str(args).lower() not in _EMPTY else set()


_CLAIM = re.compile(r"\b(sent|booked|scheduled|created|deleted|cancell?ed|removed|invited|shared|done|set up)\b", re.I)
_NOT_A_CLAIM = re.compile(r"\bnot\b|n't|\bunable\b|\bbusy\b|clash|conflict|\btaken\b|approv|confirm|waiting|pending|\bonce\b|\bready (to|for)\b", re.I)


_I_DID = re.compile(r"\bI(?:['\u2019]ve| have)? (?:just |now |already |successfully )*(sent|booked|scheduled|rescheduled|created|deleted|cancell?ed|removed|"
                    r"invited|shared|moved|updated|changed|added|set up)\b", re.I)


def says_i_did(text: str) -> bool:
    """"I have scheduled it, pending your approval": misleading while nothing has been done yet"""
    return bool(_I_DID.search(text))


def claims_done(text: str) -> bool:
    return bool(_CLAIM.search(text)) and not _NOT_A_CLAIM.search(text)


_SAYS_HELD = re.compile(r"\bI(?:['\u2019]ve| have)\b.*\b(?:waiting for|held for|awaiting|pending|needs?|ready for) your (?:approval|confirmation|yes|go-ahead)", re.I | re.S)


# Asking for a yes in words: "Please confirm that I can proceed with sending this email"
_ASKS_YES = re.compile(r"\b(?:please|kindly|just|could you|can you)\s+(?:\w+\s+)?(?:confirm|approve)\b|\b(?:shall|should|may|can) I (?:go ahead|proceed|send (?:it|this|the))\b|"
                       r"\blet me know if (?:I (?:can|should)|you(?:'d| would) like me to) (?:go ahead|proceed|send)", re.I)
_TYPED_EMAIL = re.compile(r"^\W*subject\W*:.*\S", re.I | re.M)
_WANTS_TEXT = re.compile(r"\b(?:draft|drafts|write me|template|sample|example|wording|suggest|show me|don'?t send|do not send|without sending)\b", re.I)


def claims_held(text: str, message: str = "") -> bool:
    """Says an action was prepared and waits for the user, or types out an email and asks whether to send it.
    Only the tool call prepares anything: without one there is nothing the user could approve."""
    return bool(_SAYS_HELD.search(text)) or bool(
        _TYPED_EMAIL.search(text) and _ASKS_YES.search(text) and not _WANTS_TEXT.search(re.sub(r"\S+@\S+", "", message)))


def uses_model_name(text: str, model_id: str) -> bool:
    """"I'm Ergo": the assistant introduces itself with the name of the model it runs on, read from the model's id"""
    names = [w for w in re.split(r"[^a-z]+", model_id.lower()) if len(w) > 3 and w not in ("global", "amazon", "anthropic", "google", "openai", "lite", "flash", "model")]
    return bool(names) and bool(re.search(rf"\b(?:I['\u2019]m|I am|my name is|this is|call me)\W{{1,4}}(?:amazon |google )?(?:{'|'.join(names)})\b", text, re.I))


def is_internal(text: str) -> bool:
    """Tool instructions meant for the model, repeated in its reply"""
    return any(k in text for k in ("HELD FOR APPROVAL", "WRONG FORMAT:", "NOT BOOKED:", "ALREADY DONE:"))


_EMAIL_TEXT = {"subject", "body", "message_body", "comment"}
_LOOSE_TIME = re.compile(r"^\s*(\d{4}-\d\d-\d\dT[\d:.]*\d(?:Z|[+-]\d\d:?\d\d)?)[\s,;.]+$")  # a time with stray punctuation after it
_UTC_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|\+00:?00)")


def utc_times(args: Dict, tz) -> List[str]:
    """What marks a time as UTC, or the time zone itself: "5 pm" would be booked hours off, and it can't be told which was meant."""
    if not datetime.now(tz).utcoffset():
        return []  # the user's own time is UTC
    out = []
    for k, v in args.items():
        if isinstance(v, str) and _UTC_TIME.fullmatch(v):
            out.append(f"{k} is in UTC: give the user's local time, without Z or an offset")
        elif isinstance(v, str) and re.sub(r"[^a-z]", "", k.lower()) == "timezone" and v.lower() in ("utc", "gmt", "etc/utc", "etc/gmt", "z"):
            out.append(f"{k} must be {tz.key}, the user's time zone")
    return out


def local_search(args: Dict, tz) -> Dict:
    """Searches for "from now" or "that day" get the user's own time zone. Models often mark their local clock or
    midnight as UTC, which would leave out events. A time that was really converted to UTC stays as it is."""
    now, out = datetime.now(tz), dict(args)
    for k, v in args.items():
        if not (isinstance(v, str) and _UTC_TIME.fullmatch(v)):
            continue
        clock = datetime.fromisoformat(v).replace(tzinfo=tz)
        if (clock.hour, clock.minute) in ((0, 0), (23, 59)) or abs((clock - now).total_seconds()) <= 600:
            out[k] = clock.isoformat(timespec="seconds")
    return out


def is_read_only(name: str, args: Any = None) -> bool:
    words = name.upper().split("_")
    if words[0] == "COMPOSIO":
        return False
    words = words[1:]
    if not words or _WRITES & set(words) or _writes_sql(words, args):
        return False
    return words[0] in _READ_FIRST or (words[-1] == "LIST" and not any(_RISKY.match(w) for w in words))


def _types(prop: Any) -> set:
    if not isinstance(prop, dict):
        return set()
    own = prop.get("type")
    found = {own} if isinstance(own, str) else set(own or [])
    for key in ("anyOf", "oneOf"):
        for option in prop.get(key) or []:
            found |= _types(option) or {"any"}
    return found - {"null"}


def fit_args(args: Dict, schema: Any) -> tuple:
    """(arguments in the format the app expects, names of those that don't fit). Only the wrapping is changed, never the value."""
    props = (schema or {}).get("properties") or {} if isinstance(schema, dict) else {}
    out, wrong = {}, []
    for k, v in args.items():
        types = _types(props.get(k))
        if types == {"string"}:
            if isinstance(v, list) and len(v) == 1:
                v = v[0]
            if v is None or v == []:
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                v = str(v)
            if not isinstance(v, str):
                wrong.append(f"{k} must be one plain text value")
        elif types and types <= {"integer", "number"} and isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
            v = float(v) if "." in v else int(v)
        elif types == {"boolean"} and isinstance(v, str) and v.lower() in ("true", "false"):
            v = v.lower() == "true"
        elif types == {"array"} and isinstance(v, str):
            several = _EMAIL.findall(v)
            v = several if len(several) > 1 else [v] if v.strip() else []
        out[k] = v
    return out, wrong


class ToolResultCache:
    """Answers a repeated read-only call from memory for a short time. Any write by the
    same user empties their cache, so a change is always visible straight away."""
    TTL = 60
    MAX_ENTRIES = 50
    MAX_CHARS = 100_000

    def __init__(self):
        self._users: Dict[str, Dict[str, tuple]] = {}
        self._versions: Dict[str, Optional[str]] = {}

    @staticmethod
    def _key(name: str, args: Any) -> str:
        return name + json.dumps(args, sort_keys=True, default=str)

    def get(self, user_id: str, name: str, args: Any) -> Optional[list]:
        hit = self._users.get(user_id, {}).get(self._key(name, args))
        return hit[1] if hit and time.time() - hit[0] < self.TTL else None

    def put(self, user_id: str, name: str, args: Any, result: Dict):
        if len(result_text(result)) > self.MAX_CHARS:
            return
        mine = self._users.setdefault(user_id, {})
        now = time.time()
        for k in [k for k, v in mine.items() if now - v[0] >= self.TTL]:
            del mine[k]
        if len(mine) < self.MAX_ENTRIES:
            mine[self._key(name, args)] = (now, result.get("content") or [])

    def clear(self, user_id: str):
        self._users.pop(user_id, None)

    def sync(self, user_id: str, version: Optional[str]):
        """Drop this server's copy if another one has written something since."""
        if self._versions.get(user_id) != version:
            self.clear(user_id)
            self._versions[user_id] = version


result_cache = ToolResultCache()


_SAVED = {"memory": "Memory updated", "add_task": "Task added", "update_task": "Task updated", "save_knowledge": "Note saved",
          "connect_app": "Integration set up"}


class Stop:
    """The user's Stop button for one reply. Once pressed no further tool runs; what already went through is reported."""

    def __init__(self):
        self.pressed = threading.Event()  # read by the agent's worker thread
        self.now = asyncio.Event()        # waited for by the server
        self.started = False              # false while queued behind another message
        self.agent = None
        self.did: List[str] = []
        self.unsure: List[str] = []
        self.running: Dict[str, str] = {}  # actions sent to an app and not answered yet

    def press(self):
        self.pressed.set()
        self.now.set()
        if self.agent:
            self.agent.cancel()

    def watch(self, agent):
        self.agent = agent
        if self.pressed.is_set():
            agent.cancel()

    def text(self) -> str:
        unsure = list(dict.fromkeys(self.unsure + list(self.running.values())))
        parts = ["Stopped."]
        if self.did:
            parts.append(f"This was already done: {', '.join(dict.fromkeys(self.did))}.")
        if unsure:
            parts.append(f"This had already started, so please check whether it went through: {', '.join(unsure)}.")
        return " ".join(parts) if len(parts) > 1 else "Stopped. Nothing was sent or changed."


class ActionGuard:
    """Strands hook provider for one agent run."""

    def __init__(self, user_id: str, tz: ZoneInfo, message: str = "", already_done: Optional[List[Dict]] = None, conv: str = "",
                 stop: Optional[Stop] = None):
        self.stop = stop or Stop()
        self.conv = conv or user_id  # clashes the user was told about belong to one conversation
        self.user_id, self.tz, self.message = user_id, tz, message
        self.already_done = already_done or []  # approved actions that ran just before this turn
        self.clash_text = ""                    # what to tell the user if a booking was stopped
        self._asked_about_people = False
        self.free_slots: Optional[Callable[[Dict], str]] = None  # set when Google Calendar is connected
        self._cached: set = set()
        self.used: List[str] = []   # app tools called or held, for follow-ups
        self.usage: Dict[str, int] = {}
        self._clashes: Dict[str, float] = {}
        self._told: Dict[str, float] = {}  # clashes the user already knows about
        self._wrote = False
        self.changed = False  # something was done that must not be repeated by running the turn again
        self._zone_asked: set = set()
        self.timing: Dict[str, float] = {}
        self.cache_apart = False
        self.loadable: Dict[str, Any] = {}  # every tool the user has, by name, loaded into the model or not
        self.names: Dict[str, str] = {}  # id -> name, from what was looked up in this turn
        self.held: List[Dict] = []     # {"tool", "mcp_name", "args"}
        self.actions: List[Dict] = []  # {"tool", "outcome"} for the audit log

    def register_hooks(self, registry, **kwargs):
        registry.add_callback(BeforeToolCallEvent, self._before)
        registry.add_callback(AfterToolCallEvent, self._after)

    def add_usage(self, usage: Dict):
        for k, v in dict(usage or {}).items():
            if isinstance(v, int):
                self.usage[k] = self.usage.get(k, 0) + v
        self.usage["runs"] = self.usage.get("runs", 0) + 1

    def add_time(self, seconds: float, tools: float, calls: int):
        """One agent run: its length, how much of that was spent in tools, and how often the model was asked"""
        tools = min(tools, seconds)
        for k, v in (("model", seconds - tools), ("tools", tools), ("calls", calls)):
            self.timing[k] = self.timing.get(k, 0) + v

    def report_usage(self):
        u = self.usage
        if not u.get("inputTokens"):
            return
        cached = u.get("cacheReadInputTokens", 0)
        if self.cache_apart:  # Bedrock counts cached tokens separately; the others include them
            u["inputTokens"] += cached + u.get("cacheWriteInputTokens", 0)
        for kind, n in (("input", u["inputTokens"]), ("output", u.get("outputTokens", 0)), ("cached", cached)):
            metrics.TOKENS.labels(kind).inc(n)
        metrics.TOKENS_PER_REPLY.observe(u["inputTokens"])
        print(f"{u['inputTokens']:,} tokens in, {u.get('outputTokens', 0):,} out" + (f", {cached:,} from cache" if cached else "")
              + (f", {u['cacheWriteInputTokens']:,} saved to cache" if u.get("cacheWriteInputTokens") else ""))

    def _load(self, event: BeforeToolCallEvent, name: str) -> str:
        """The model only knows most tools by name and may call one without loading it first. Load it here. Returns
        what to tell the model if the call can't run yet: it has not seen the tool's fields, so it may have guessed."""
        tool = self.loadable.get(name)
        if not tool:
            return f"There is no tool called {name}. Use find_tools to search for one that can do this. Nothing was done."
        registry = event.agent.tool_registry
        if name not in registry.registry:
            registry.register_tool(tool)
            print(f"{name} was called without being loaded; loaded it now")
        event.selected_tool = tool
        args = event.tool_use.get("input") or {}
        schema = tool.tool_spec["inputSchema"]
        schema = schema.get("json", schema)
        fields = schema.get("properties") or {}
        fits = isinstance(args, dict) and set(args) <= set(fields) | getattr(tool, "params", set()) and set(schema.get("required") or []) <= set(args)
        if fits and is_read_only(name, args):
            return ""
        return f"{name} is loaded now, but this call was made before you could see its fields. Nothing was done. Call it again with the right ones."

    def _before(self, event: BeforeToolCallEvent):
        if self.stop.pressed.is_set():
            event.cancel_tool = "STOPPED: the user pressed Stop. Don't call any more tools."
            return
        name = event.tool_use.get("name", "")
        if event.selected_tool is None:
            not_yet = self._load(event, name)
            if not_yet:
                event.cancel_tool = not_yet
                return
        self.used.append(name)
        args = event.tool_use.get("input") or {}
        if not isinstance(args, dict):
            args = {"input": args}
        if name not in LOCAL_TOOLS:
            args = {k: _LOOSE_TIME.sub(r"\1", v) if isinstance(v, str) else v for k, v in args.items()}
            args, wrong = fit_args(args, getattr(getattr(event.selected_tool, "mcp_tool", None), "inputSchema", None))
            if wrong:
                event.cancel_tool = f"WRONG FORMAT: {'; '.join(wrong)}. Nothing was done. Call this tool again with that corrected."
                return
            if name.startswith(("GMAIL_", "OUTLOOK_")) and not args.get("is_html"):
                args = {k: plain_email(v) if k in _EMAIL_TEXT and isinstance(v, str) else v for k, v in args.items()}
            event.tool_use["input"] = args
        if is_read_only(name, args):
            if name not in LOCAL_TOOLS:
                args = event.tool_use["input"] = local_search(args, self.tz)
            self._from_cache(event, name, args)
            return
        mixed = utc_times(args, self.tz) if name not in LOCAL_TOOLS and name not in self._zone_asked else []
        if mixed:
            self._zone_asked.add(name)  # once: a tool that only takes UTC must still be usable
            event.cancel_tool = f"WRONG FORMAT: {'; '.join(mixed)}. Nothing was done. Call this tool again with that corrected."
            return
        if any(d["tool"] == name and _target(d["args"]) == _target(args) for d in self.already_done):
            event.cancel_tool = "ALREADY DONE: this was just carried out after the user approved it. Don't repeat it."
            return
        if name.upper() in _EVENT_TOOLS and not self._asked_about_people:
            missing = sorted(_emails(f"{self.message} {args}") - _people(args))
            if missing:
                self._asked_about_people = True
                event.cancel_tool = (f"NOT BOOKED: {', '.join(missing)} would not be invited, because they are not in this call's "
                                     "attendee list. If they should attend, call this tool again with them as attendees. If the user "
                                     "clearly doesn't want them invited, call it again unchanged.")
                return
        note = ""
        if name.upper() == "GOOGLECALENDAR_CREATE_EVENT" and self.free_slots:
            clash, note = self._check_slot(args)
            if clash:
                event.cancel_tool = clash
                return
        if not needs_approval(name, args):
            if name in LOCAL_WRITES or name not in LOCAL_TOOLS:
                self.stop.running[str(event.tool_use.get("toolUseId"))] = _SAVED.get(name) or title_of(name)
            return
        args = _fix_newlines(args)
        event.cancel_tool = HELD_MESSAGE
        entry = {"tool": name, "args": args, "note": note, "tz": self.tz.key,
                 "mcp_name": getattr(getattr(event.selected_tool, "mcp_tool", None), "name", name)}
        about = list(dict.fromkeys(self.names[str(v)] for v in args.values() if isinstance(v, (str, int)) and str(v) in self.names))
        if about:
            entry["about"] = ", ".join(about)
        if entry not in self.held:
            self.held.append(entry)

    def _after(self, event: AfterToolCallEvent):
        name = event.tool_use.get("name", "")
        doing = self.stop.running.pop(str(event.tool_use.get("toolUseId")), None)
        if doing and not event.cancel_message:
            if not result_failed(event.result):
                self.stop.did.append(doing)
            elif self.stop.pressed.is_set():  # interrupted: the app may have done it all the same
                self.stop.unsure.append(doing)
        if event.cancel_message or event.retry:
            return
        args = event.tool_use.get("input") or {}
        if name in LOCAL_WRITES or (name not in LOCAL_TOOLS and not is_read_only(name, args)):
            self.changed = True
        if name in LOCAL_TOOLS:
            return
        failed = result_failed(event.result)
        try:
            self.names.update(names_by_id(json.loads(result_text(event.result))))
        except ValueError:
            pass
        event.result = compact_result(event.result)
        for block in event.result["content"]:
            if isinstance(block, dict) and block.get("text"):
                block["text"] = local_times(block["text"], self.tz)
        metrics.TOOL_CALLS.labels(name.split("_")[0].lower(), "failed" if failed else "success").inc()
        if is_read_only(name, args):
            if event.tool_use.get("toolUseId") in self._cached:
                return  # nothing was really called
            if not failed:
                result_cache.put(self.user_id, name, event.tool_use.get("input") or {}, event.result)
        else:
            result_cache.clear(self.user_id)
            self._wrote = True
        self.actions.append({"tool": name, "outcome": "failed" if failed else "success"})

    def _from_cache(self, event: BeforeToolCallEvent, name: str, args: Dict):
        content = result_cache.get(self.user_id, name, args)
        metrics.TOOL_CACHE.labels("hit" if content is not None else "miss").inc()
        if content is None or event.selected_tool is None:
            return
        self._cached.add(event.tool_use.get("toolUseId"))
        event.selected_tool = PythonAgentTool(
            name, event.selected_tool.tool_spec,
            lambda tool_use, **_: {"toolUseId": tool_use["toolUseId"], "status": "success", "content": content})

    def _check_slot(self, args: Dict) -> tuple:
        """(reason not to book, note for the approval message)"""
        slot = availability.event_slot(args, self.tz)
        if not slot:
            return "", ""
        res = availability.check(self.free_slots, slot, availability.people(args), self.tz)
        key = slot[0].isoformat()
        if res["busy"] and key not in self._told:
            self._clashes[key] = time.time()
            self.clash_text = availability.for_user(res, slot)
            return ("NOT BOOKED: " + availability.describe(res, slot) + " Tell the user, offer the free times, and ask which "
                    "they want. If they still want the original time, call this tool again with it."), ""
        notes = []
        if res["busy"]:
            notes.append(f"clashes for {availability.names(res['busy'])}")
        others = [u for u in res["unknown"] if u != "primary"]
        if others:
            notes.append(f"couldn't see the calendar of {', '.join(others)}")
        return "", "; ".join(notes)

    # Shared through Redis, because the user's next message may reach another server

    async def begin(self):
        try:
            await redis_client._ensure_connected()
            told, version = await redis_client.client.mget(f"act:{self.conv}:clashes", f"act:{self.user_id}:writes")
            self._told = json.loads(told) if told else {}
            result_cache.sync(self.user_id, version)
        except Exception as e:
            print(f"WARNING: Could not load action state: {type(e).__name__}")

    async def finish(self):
        """Clashes found now may be overridden from the user's next message on, not by the model."""
        try:
            await redis_client._ensure_connected()
            if self._clashes:
                await redis_client.client.set(f"act:{self.conv}:clashes", json.dumps({**self._told, **self._clashes}), ex=PENDING_TTL)
            if self._wrote:
                await note_write(self.user_id)
        except Exception as e:
            print(f"WARNING: Could not save action state: {type(e).__name__}")


async def note_write(user_id: str):
    """Something was changed: cached results are outdated on every server."""
    result_cache.clear(user_id)
    await redis_client._ensure_connected()
    version = await redis_client.client.incr(f"act:{user_id}:writes")
    await redis_client.client.expire(f"act:{user_id}:writes", 24 * 3600)
    result_cache.sync(user_id, str(version))


def result_text(result: Any) -> str:
    parts = []
    for block in (result or {}).get("content") or []:
        if isinstance(block, dict):
            parts.append(block["text"] if "text" in block else json.dumps(block.get("json", ""), default=str))
    return "\n".join(parts)


def failure_reason(result: Any) -> str:
    """For the log: what the app answered, without addresses"""
    text = result_text(result)
    found = re.search(r'"(?:error|message)"\s*:\s*"((?:[^"\\]|\\.){3,300})', text)
    return _EMAIL.sub("<address>", " ".join((found.group(1) if found else text[:300]).replace("\\n", " ").split()))


def names_by_id(value: Any, found: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Names of the files, events and meetings in a result, so an approval can say what an id stands for"""
    found = {} if found is None else found
    if isinstance(value, list):
        for v in value:
            names_by_id(v, found)
    elif isinstance(value, dict):
        name = next((value[k] for k in ("name", "summary", "topic", "subject", "title") if isinstance(value.get(k), str) and value[k].strip()), None)
        for k in ("id", "fileId", "event_id", "eventId", "messageId", "threadId", "uuid"):
            if name and isinstance(value.get(k), (str, int)) and not isinstance(value[k], bool):
                found[str(value[k])] = " ".join(name.split())[:120]
        for v in value.values():
            names_by_id(v, found)
    return found


def result_failed(result: Any) -> bool:
    """Composio reports many failures as a normal result containing "successful": false."""
    if not isinstance(result, dict) or result.get("status") == "error":
        return True
    return bool(re.search(r'"successful"\s*:\s*false', result_text(result)[:20000], re.I))


# ── what the user sees ──────────────────────────────────────────────────────

def title_of(tool: str) -> str:
    app, _, action = tool.partition("_")
    names = {"GOOGLECALENDAR": "Google Calendar", "GOOGLEDRIVE": "Google Drive", "GMAIL": "Gmail"}
    name = names.get(app.upper(), app.title())
    action = action.replace("_", " ").lower().removeprefix(name.lower() + " ").removesuffix(" action")
    return f"{name}: {action}"


# Read like an email or an invitation, whatever order the model filled the fields in
_FIRST = ["recipient_email", "to", "extra_recipients", "cc", "bcc", "subject", "summary", "title", "name", "start_datetime", "end_datetime",
          "attendees", "location", "channel"]
_LAST = ["description", "body", "message_body", "message", "text", "markdown_text", "content"]  # the text itself, under everything else
_LABELS = {"start_time": "Starts", "end_time": "Ends", "create_meeting_room": "Google Meet link", "fileId": "File id", "file_id": "File id",
           "emailAddress": "Email address", "recipient_email": "To", "extra_recipients": "Also to", "summary": "Title", "start_datetime": "Starts", "end_datetime": "Ends", "body": "Message",
           "message_body": "Message", "markdown_text": "Message", "text": "Message"}
_LOCAL_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?")


def _in_order(args: Dict) -> List[tuple]:
    def place(k: str) -> int:
        return _FIRST.index(k) if k in _FIRST else 200 + _LAST.index(k) if k in _LAST else 100
    return sorted(args.items(), key=lambda kv: place(kv[0]))


def _show(value: Any, tz: str = "") -> str:
    if isinstance(value, str) and _LOCAL_TIME.fullmatch(value):
        try:
            return in_words(datetime.fromisoformat(value), None)
        except ValueError:
            return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.0+)?)?(Z|[+-]\d\d:\d\d)", value):
        try:
            when = datetime.fromisoformat(value)
            return in_words(when, ZoneInfo(tz)) if tz else f"{in_words(when.replace(tzinfo=None), None)} ({when.tzname()})"
        except ValueError:
            return value
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list) and value and all(isinstance(v, dict) and set(v) == {"email"} for v in value):
        return ", ".join(str(v["email"]) for v in value)
    if isinstance(value, list) and all(not isinstance(v, (dict, list)) for v in value):
        return ", ".join(map(str, value))
    return json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (dict, list)) else str(value)


def render(held: List[Dict]) -> str:
    """Every filled-in argument is shown, so nothing (a bcc, an extra attendee) goes unseen."""
    out = []
    for n, h in enumerate(held, 1):
        head = f"*{n}. {title_of(h['tool'])}*" if len(held) > 1 else f"*{title_of(h['tool'])}*"
        lines = [head] + ([f"Item: {h['about']}"] if h.get("about") else [])
        for k, v in _in_order(h["args"]):
            if v in (None, "", [], {}) or (k, v) in (("user_id", "me"), ("calendar_id", "primary"), ("is_html", False), ("supportsAllDrives", True)):
                continue
            label, text = _LABELS.get(k) or " ".join(k.replace("_", " ").split()).capitalize(), _show(v, h.get("tz") or "")
            lines.append(f"\n{label}:\n{text}" if k in _LAST and (len(text) > 60 or "\n" in text) else f"{label}: {text}")
        if h.get("note"):
            lines.append(f"⚠️ {h['note'][0].upper()}{h['note'][1:]}")
        out.append("\n".join(lines))
    ask = "Reply *yes* to do all of these, or *no* to cancel." if len(held) > 1 else "Reply *yes* to go ahead, or *no* to cancel."
    return "✋ Please confirm:\n\n" + "\n\n".join(out) + f"\n\n{ask}"


def parse_answer(text: str) -> Optional[str]:
    """'yes', 'no', or None for anything else. A thumbs-up is not a yes: it is too easy to send by habit."""
    t = re.sub(r"[.!,\s]+", " ", (text or "").lower().replace("’", "'")).strip()
    return "yes" if t in _YES else "no" if t in _NO else None


# ── storage between the question and the answer ─────────────────────────────

def _dump(obj: Any) -> str:
    return crypto.encrypt(obj) if crypto.has_key() else json.dumps(obj, default=str)


def _load(raw: Optional[str]) -> Any:
    if not raw:
        return None
    if crypto.has_key():
        return crypto.decrypt(raw)
    try:
        return json.loads(raw)
    except ValueError:
        return None


# conv: the user id for WhatsApp, agent_manager.web_conv() for a web chat. A "yes" only counts in its own conversation.

async def save_pending(conv: str, held: List[Dict], asked_at: Optional[float] = None):
    """asked_at: when the user was shown these. Only a later "yes" counts."""
    await redis_client._ensure_connected()
    await redis_client.client.set(f"act:{conv}:pending", _dump({"held": held, "asked_at": asked_at or time.time()}), ex=PENDING_TTL)


async def take_pending(conv: str) -> tuple:
    """(held actions, when they were shown). Read and removed in one step, so each can run at most once."""
    await redis_client._ensure_connected()
    async with redis_client.client.pipeline(transaction=True) as p:
        p.get(f"act:{conv}:pending")
        p.delete(f"act:{conv}:pending")
        raw, _ = await p.execute()
    data = _load(raw) or {}
    if isinstance(data, list):  # saved by the previous version
        return data, 0.0
    return data.get("held") or [], data.get("asked_at") or 0.0


async def has_pending(conv: str) -> bool:
    """Is something waiting for a yes or no? Leaves it in place."""
    await redis_client._ensure_connected()
    return bool(await redis_client.client.exists(f"act:{conv}:pending"))


async def set_note(conv: str, note: str):
    """Something the model should know on its next turn (e.g. the user cancelled)."""
    await redis_client._ensure_connected()
    await redis_client.client.set(f"act:{conv}:note", _dump(note), ex=NOTE_TTL)


async def take_note(conv: str) -> str:
    await redis_client._ensure_connected()
    async with redis_client.client.pipeline(transaction=True) as p:
        p.get(f"act:{conv}:note")
        p.delete(f"act:{conv}:note")
        raw, _ = await p.execute()
    return _load(raw) or ""
