"""Keeps model calls small: shorter tool schemas, compact tool results, trimmed history."""
import json
from datetime import datetime
import os
import re
from typing import Any, Dict, List

from strands.types.tools import AgentTool

from src.clock import in_words

RESULT_CHARS = int(os.getenv("KAI_RESULT_CHARS", "24000"))  # about 6,000 tokens
OLD_RESULT_CHARS = 2000
MAX_OPTIONAL = 6  # further optional parameters that are described; the rest are only named
# Always described in full, even where the app calls them optional: who, what and when. A guessed format fails.
_KEY_PARAM = re.compile(r"recipient|attendee|invitee|guest|participant|(^|_)(to|cc|bcc|subject|title|summary|name|body|text|content|message|"
                        r"channel|start|end|due|date|time|datetime|duration|timezone|query|q)(_|$)", re.I)


# ── tool schemas ────────────────────────────────────────────────────────────

def _short(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return cut[:end + 1] if end > limit // 2 else cut.rsplit(" ", 1)[0] + "…"


def _slim(schema: Any, limit: int, defs: Dict, depth: int = 0) -> Any:
    """Keep what the model needs to call correctly: types, enums, required, short descriptions."""
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        target = defs.get(str(schema["$ref"]).rsplit("/", 1)[-1])
        return _slim(target, limit, defs, depth + 1) if target and depth < 6 else {"type": "object"}
    for key in ("anyOf", "oneOf"):  # Optional[X] is written as anyOf [X, null]
        options = [o for o in schema.get(key) or [] if o.get("type") != "null"]
        if len(options) == 1:
            merged = {**{k: v for k, v in schema.items() if k not in (key, "default")}, **options[0]}
            return _slim({**merged, "description": schema.get("description") or options[0].get("description")}, limit, defs, depth)
    out: Dict[str, Any] = {k: schema[k] for k in ("type", "enum", "format", "const") if k in schema}
    if schema.get("description"):
        out["description"] = _short(schema["description"], limit)
    for key in ("anyOf", "oneOf", "allOf"):
        if schema.get(key):
            out[key] = [_slim(o, limit, defs, depth + 1) for o in schema[key]]
    if "items" in schema:
        out["items"] = _slim(schema["items"], 90, defs, depth + 1)
    if isinstance(schema.get("properties"), dict):
        required = [r for r in schema.get("required") or [] if r in schema["properties"]]
        optional = [k for k in schema["properties"] if k not in required]
        if depth == 0:
            optional.sort(key=lambda k: not _KEY_PARAM.search(k))  # stable: otherwise in the app's order
        shown = MAX_OPTIONAL + (sum(bool(_KEY_PARAM.search(k)) for k in optional) if depth == 0 else 0)
        keep = required + optional[:shown]
        out["properties"] = {k: _slim(schema["properties"][k], (240 if k in required or _KEY_PARAM.search(k) else 110) if depth == 0 else 90, defs, depth + 1) for k in keep}
        if required:
            out["required"] = required
        if optional[shown:]:
            kinds = ((k, schema["properties"][k]) for k in optional[shown:][:25])
            more = "Also accepts: " + ", ".join(f"{k} ({p['type']})" if isinstance(p, dict) and isinstance(p.get("type"), str) else k for k, p in kinds)
            out["description"] = f"{out['description']} {more}" if out.get("description") else more
    return out


class SlimTool(AgentTool):
    """The same tool with a shorter description of itself."""

    def __init__(self, tool: AgentTool):
        super().__init__()
        self._tool = tool
        self.mcp_tool = getattr(tool, "mcp_tool", None)
        spec = tool.tool_spec
        schema = spec["inputSchema"]["json"] if "json" in spec["inputSchema"] else spec["inputSchema"]
        slim = _slim(schema, 280, {**(schema.get("$defs") or {}), **(schema.get("definitions") or {})})
        slim.setdefault("type", "object")
        slim.setdefault("properties", {})
        self.params = set(schema.get("properties") or {})
        self._spec = {"name": spec["name"], "description": _short(spec.get("description"), 350), "inputSchema": {"json": slim}}
        self.tokens = len(json.dumps(self._spec)) // 4
        self.search_text = str(spec.get("description") or "")[:300]

    @property
    def tool_name(self) -> str:
        return self._tool.tool_name

    @property
    def tool_spec(self):
        return self._spec

    @property
    def tool_type(self) -> str:
        return self._tool.tool_type

    async def stream(self, tool_use, invocation_state, **kwargs):
        async for event in self._tool.stream(tool_use, invocation_state, **kwargs):
            yield event


# ── tool results ────────────────────────────────────────────────────────────

_TAGS = re.compile(r"<(script|style|head)\b.*?</\1>|<[^>]{1,2000}>", re.S | re.I)
_BLOB = re.compile(r"[A-Za-z0-9+/_=-]{200,}")
_SIGNED = re.compile(r"[?&](x-amz-|x-goog-|signature|sig|token|access_token|expires|se|key|hash|policy)", re.I)
_LONG_QUERY = re.compile(r"(https?://[^\s\"'<>?]{1,200})\?[^\s\"'<>]{80,}")


def clean_text(text: str) -> str:
    if "<" in text and re.search(r"</?(html|body|div|p|br|table|span|a)\b", text, re.I):
        text = _TAGS.sub(" ", text)
        text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&#39;", "'")
    # Long queries are nearly always tracking, except in signed links, which don't open without them
    signed = [m.group(0) for m in _LONG_QUERY.finditer(text) if _SIGNED.search(m.group(0))]
    text = _LONG_QUERY.sub(lambda m: f"\x00{signed.index(m.group(0))}\x00" if m.group(0) in signed else m.group(1), text)
    text = _BLOB.sub("[data omitted]", text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: signed[int(m.group(1))], text)
    return re.sub(r"[ \t\r\f\v\u200b-\u200f\u034f\u00ad]+", " ", re.sub(r"\s*\n\s*\n\s*", "\n", text)).strip()


def _prune(value: Any, limit: int, items: int) -> Any:
    if isinstance(value, dict):
        kept = {k: _prune(v, limit, items) for k, v in value.items()}
        return {k: v for k, v in kept.items() if v not in (None, "", [], {}, "[data omitted]")}
    if isinstance(value, list):
        out = [_prune(v, limit, items) for v in value[:items]]
        return out + [f"({len(value) - items} more not shown)"] if len(value) > items else out
    if isinstance(value, str):
        text = clean_text(value)
        return text if len(text) <= limit else text[:limit] + "…(cut)"
    return value


def compact_text(text: str, limit: int = RESULT_CHARS) -> str:
    """Drop empty fields, markup and encoded data; shorten the longest texts first, then long lists."""
    try:
        data = json.loads(text)
    except ValueError:
        text = clean_text(text)
        return text if len(text) <= limit else text[:limit] + "…(cut)"
    if not isinstance(data, (dict, list)):
        return text
    for chars, items in ((8000, 100), (4000, 50), (1500, 50), (600, 50), (250, 50), (120, 50), (120, 25), (80, 15), (80, 5)):
        out = json.dumps(_prune(data, chars, items), ensure_ascii=False, separators=(",", ":"), default=str)
        if len(out) <= limit:
            return out
    return out[:limit] + "…(cut)"


def compact_result(result: Dict) -> Dict:
    content = [{"text": compact_text(b["text"])} if isinstance(b, dict) and "text" in b
               else {"text": compact_text(json.dumps(b["json"], default=str))} if isinstance(b, dict) and "json" in b
               else b for b in result.get("content") or []]
    return {"toolUseId": result.get("toolUseId"), "status": result.get("status", "success"), "content": content}


_TIME_FIELD = re.compile(r'(:\s*")(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))"(?:(\s*,\s*"time_?zone"\s*:\s*")[^"]*")?', re.I)


def local_times(text: str, tz) -> str:
    """Times in a result as the user's own clock shows them. Apps often answer in UTC, and "2 PM (UTC)" helps nobody."""
    def fix(m):
        try:
            when = datetime.fromisoformat(m.group(2)).astimezone(tz)
        except (ValueError, OverflowError):
            return m.group(0)
        zone = f'{m.group(3)}{tz.key}"' if m.group(3) else ""
        return f'{m.group(1)}{when.isoformat(timespec="seconds")}"{zone}'
    return _TIME_FIELD.sub(fix, text)


_TIME_IN_TEXT = re.compile(r"\b\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)(?![\w:])")


def times_in_words(text: str, tz) -> str:
    """For texts people read: "at 2026-12-28T14:00:00Z" becomes "at Mon, 28 Dec 2026, 7:30 PM\""""
    def fix(m):
        try:
            return in_words(datetime.fromisoformat(m.group(0)), tz)
        except (ValueError, OverflowError):
            return m.group(0)
    return _TIME_IN_TEXT.sub(fix, text or "")


# ── email text for sending ──────────────────────────────────────────────────

_MARKS = [(re.compile(r"^#{1,6} +", re.M), ""), (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), r"\1"), (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), r"\1"),
          (re.compile(r"^(\s*)\* +", re.M), r"\1- "), (re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])"), r"\1"),
          (re.compile(r"(?<!\w)_(?=[^\s_])([^_\n]+?)(?<=[^\s_])_(?!\w)"), r"\1"), (re.compile(r"`([^`\n]+)`"), r"\1"),
          (re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)"), lambda m: m.group(2) if m.group(1) == m.group(2) else f"{m.group(1)}: {m.group(2)}")]


def plain_email(text: str) -> str:
    """Chat formatting shows up as stray asterisks in an email"""
    for mark, plain in _MARKS:
        text = mark.sub(plain, text)
    return text


# ── history ─────────────────────────────────────────────────────────────────

def drop_reasoning(messages: List[Dict], keep_encrypted: bool = False):
    """A model's private notes from earlier turns mean nothing to another model, which refuses the whole chat over them.
    No model needs them once a turn is finished. keep_encrypted: only for the model that gets its own notes back."""
    for m in messages:
        content = m.get("content") or []
        left = [b for b in content if not (isinstance(b, dict) and "reasoningContent" in b
                                           and not (keep_encrypted and "redactedContent" in b["reasoningContent"]))]
        if len(left) < len(content):
            m["content"] = left or [{"text": "(No answer was given.)"}]  # an empty message is refused too


def repair_history(messages: List[Dict]):
    """Models refuse a history that starts with a tool call, or has a call without its result. Trimming a long
    turn or a restart in the middle of one can leave that behind."""
    def ids(m: Dict, kind: str) -> set:
        return {b[kind].get("toolUseId") for b in m.get("content") or [] if isinstance(b, dict) and kind in b}

    def without(m: Dict, kind: str) -> List[Dict]:
        left = [b for b in m.get("content") or [] if not (isinstance(b, dict) and kind in b)]
        return [{**m, "content": left}] if any("text" in b for b in left) else []

    out: List[Dict] = []
    n = 0
    while n < len(messages):
        m, after = messages[n], messages[n + 1] if n + 1 < len(messages) else {}
        n += 1
        if ids(m, "toolUse"):
            if after.get("role") == "user" and ids(m, "toolUse") == ids(after, "toolResult"):
                new, n = [m, after], n + 1
            else:
                new = without(m, "toolUse")
        elif ids(m, "toolResult"):
            new = without(m, "toolResult")
        else:
            new = [m]
        if new and new[0].get("role") == "assistant" and (not out or (ids(new[0], "toolUse") and out[-1].get("role") == "assistant")):
            out.append({"role": "user", "content": [{"text": "(Earlier messages are left out.)"}]})
        out += new
    if out != messages:
        messages[:] = out


def trim_history(messages: List[Dict]):
    """Earlier turns' tool results were already answered: keep only their beginning (with the ids)."""
    for m in messages:
        for block in m.get("content") or []:
            result = block.get("toolResult") if isinstance(block, dict) else None
            for part in (result or {}).get("content") or []:
                if isinstance(part, dict) and len(part.get("text") or "") > OLD_RESULT_CHARS:
                    part["text"] = part["text"][:OLD_RESULT_CHARS] + "…(older result, cut)"


# ── email text for ranking ──────────────────────────────────────────────────

_QUOTED = re.compile(r"\n\s*(On .{5,120} wrote:|-{2,} ?(Original|Forwarded) message ?-{2,}|From: .{3,120}\n(Sent|Date): |_{10,}).*", re.S | re.I)
_FOOTER = re.compile(r"(unsubscribe|view (this email )?in (your )?browser|privacy policy|©|all rights reserved|sent from my \w+).*", re.S | re.I)


def essential_text(text: str, limit: int) -> str:
    """The new part of an email: no quoted replies, footers, links or markup."""
    text = clean_text(_QUOTED.sub("", text or ""))
    footer = _FOOTER.search(text, min(len(text), 200))
    if footer:
        text = text[:footer.start()]
    text = " ".join(re.sub(r"https?://\S+", "", text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"
