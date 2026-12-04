"""
tool_router.py  --  send the model only the tools a message actually needs.

Why: every model call carries the full JSON schema of every tool it is given.
All connected toolkits together are ~320,000 tokens; a whole toolkit like
Google Calendar is ~32,000. Most requests need one or two tools.

How it decides (per message):
  1. Toolkit: a toolkit is relevant when the message contains one of its
     TOOLKIT_KEYWORDS (or the toolkit's own name, e.g. "slack", "notion").
  2. Action rules (option 2): inside a relevant toolkit, ACTION_RULES map verbs
     like "create", "reschedule", "reply" to the few tools that do that job.
     If no rule matches, the toolkit's small CORE set is sent instead.
     Toolkits without rules (Slack, Jira, Notion, ...) get their top-ranked
     tools for the message (see _rank) instead of all of them.
  3. find_tools fallback (option 1): a tiny local tool is always included. The
     model calls it with a description ("slack send message") when it needs a
     tool that wasn't loaded; it searches ALL the user's tools and registers the
     best matches on the running agent, so they are callable on the next step.
  4. Follow-ups: tools sent or found stay on for STICKY_SECONDS, so
     "yes, send it" still has GMAIL_SEND_EMAIL.

Turn routing off with the env var  TOOL_ROUTING=off  (sends every tool).
"""
import json
import os
import re
import time

from strands import tool, ToolContext

# toolkit prefix (first word of the tool name) -> trigger words.
# Matching is "word starts with", so "email" also matches "emails".
TOOLKIT_KEYWORDS = {
    "GMAIL": ["email", "e-mail", "mail", "gmail", "inbox", "draft", "unread", "reply", "forward"],
    "GOOGLECALENDAR": ["calendar", "schedule", "event", "meeting", "appointment",
                       "remind", "agenda", "free slot", "free time", "busy", "invite",
                       "reschedule", "postpone"],
    "GOOGLEDRIVE": ["drive", "file", "folder", "document", "doc", "sheet", "slides", "pdf"],
    "ZOOM": ["zoom", "video call", "recording", "transcript"],
}
EMAIL_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

# toolkit -> [(action trigger words, tool names[, WEAK])]. Every matching rule adds its
# tools. WEAK rules (generic read words like "what", "tomorrow") only apply when no
# other rule in that toolkit matched, so "create event tomorrow" doesn't pull list tools.
WEAK = "weak"
ACTION_RULES = {
    "GOOGLECALENDAR": [
        (["create", "add", "schedule", "book", "set up", "setup", "new", "plan", "put"],
         ["GOOGLECALENDAR_CREATE_EVENT"]),
        (["list", "show", "what", "upcoming", "agenda", "today", "tomorrow", "week", "check", "any"],
         ["GOOGLECALENDAR_EVENTS_LIST", "GOOGLECALENDAR_FIND_EVENT"], WEAK),
        (["find", "search", "when", "look"], ["GOOGLECALENDAR_FIND_EVENT"]),
        (["update", "change", "edit", "reschedule", "move", "postpone", "shift", "rename", "extend"],
         ["GOOGLECALENDAR_FIND_EVENT", "GOOGLECALENDAR_PATCH_EVENT"]),
        (["delete", "cancel", "remove", "clear"],
         ["GOOGLECALENDAR_FIND_EVENT", "GOOGLECALENDAR_DELETE_EVENT"], WEAK),
        (["free", "busy", "available", "availability", "slot", "open"],
         ["GOOGLECALENDAR_FIND_FREE_SLOTS"]),
        (["attendee", "guest", "invitee", "participant", "invite"],
         ["GOOGLECALENDAR_FIND_EVENT", "GOOGLECALENDAR_PATCH_EVENT", "GOOGLECALENDAR_REMOVE_ATTENDEE"]),
    ],
    "GMAIL": [
        (["send", "write", "compose", "mail to", "email to", "details to", "tell"],
         ["GMAIL_SEND_EMAIL"]),
        (["draft"], ["GMAIL_CREATE_EMAIL_DRAFT", "GMAIL_LIST_DRAFTS", "GMAIL_SEND_DRAFT"]),
        (["reply", "respond"], ["GMAIL_FETCH_EMAILS", "GMAIL_REPLY_TO_THREAD"]),
        (["forward"], ["GMAIL_FETCH_EMAILS", "GMAIL_FORWARD_MESSAGE"]),
        (["read", "check", "inbox", "unread", "latest", "last", "recent", "new", "show",
          "search", "find", "any", "summar"],
         ["GMAIL_FETCH_EMAILS", "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID"], WEAK),
        (["attachment"], ["GMAIL_FETCH_EMAILS", "GMAIL_GET_ATTACHMENT"]),
        (["delete", "trash", "remove"], ["GMAIL_FETCH_EMAILS", "GMAIL_MOVE_TO_TRASH"]),
        (["contact", "address of", "email of", "email id of"], ["GMAIL_SEARCH_PEOPLE"]),
    ],
    "ZOOM": [
        (["create", "schedule", "set up", "setup", "new", "start", "book"], ["ZOOM_CREATE_A_MEETING"]),
        (["list", "upcoming", "show", "my meetings", "link", "details", "join", "password"],
         ["ZOOM_LIST_MEETINGS", "ZOOM_GET_A_MEETING"]),
        (["update", "change", "edit", "reschedule", "move", "postpone"],
         ["ZOOM_LIST_MEETINGS", "ZOOM_UPDATE_A_MEETING"]),
        (["delete", "cancel", "remove"], ["ZOOM_LIST_MEETINGS", "ZOOM_DELETE_A_MEETING"]),
        (["recording", "transcript", "summary", "notes"],
         ["ZOOM_LIST_ALL_RECORDINGS", "ZOOM_GET_MEETING_TRANSCRIPT", "ZOOM_GET_A_MEETING_SUMMARY"]),
    ],
    "GOOGLEDRIVE": [
        (["find", "search", "list", "where", "show", "look"],
         ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_FIND_FOLDER"]),
        (["create", "upload", "save", "write", "new", "make"],
         ["GOOGLEDRIVE_CREATE_FILE_FROM_TEXT", "GOOGLEDRIVE_CREATE_FOLDER"]),
        (["share", "access", "permission"], ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_CREATE_PERMISSION"]),
        (["read", "open", "download", "content", "summar"],
         ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_DOWNLOAD_FILE", "GOOGLEDRIVE_EXPORT_GOOGLE_WORKSPACE_FILE"]),
        (["delete", "remove", "trash"],
         ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_GOOGLE_DRIVE_DELETE_FOLDER_OR_FILE_ACTION"]),
    ],
}

# Sent when a toolkit is relevant but no action rule matched.
CORE_TOOLS = {
    "GOOGLECALENDAR": ["GOOGLECALENDAR_EVENTS_LIST", "GOOGLECALENDAR_FIND_EVENT"],
    "GMAIL": ["GMAIL_FETCH_EMAILS", "GMAIL_SEND_EMAIL"],
    "ZOOM": ["ZOOM_LIST_MEETINGS", "ZOOM_GET_A_MEETING"],
    "GOOGLEDRIVE": ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_FIND_FOLDER"],
}

RANKED_PER_TOOLKIT = 6   # toolkits without rules: send this many best matches
FIND_TOOLS_LIMIT = 5     # find_tools: register this many best matches
STICKY_SECONDS = 10 * 60

# Appended to the system prompt.
PROMPT_NOTE = (
    "\n\nTOOL LOADING: Only the tools for the current request are loaded. If you need an "
    "action that none of your loaded tools can do (any connected app: Gmail, Google Calendar, "
    "Zoom, Google Drive, Slack, Notion, Jira, Discord, ...), call find_tools first with a short "
    "description such as 'calendar delete event' or 'slack send message', then call the tool "
    "it returns. Never tell the user you can't do something before trying find_tools."
)

_recent = {}          # user_id -> {tool_name: expires_at}
_printed_breakdown = False

_STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "into", "about", "please",
              "can", "you", "your", "my", "me", "to", "a", "an", "of", "on", "in", "at", "is",
              "it", "be", "will", "tool", "tools", "using", "use"}


def _name(t):
    return getattr(t, "tool_name", None) or getattr(t, "name", None) or str(t)


def _prefix(t):
    return _name(t).split("_", 1)[0].upper()


def _spec(t):
    try:
        return t.tool_spec
    except Exception:
        return {}


def _tokens(tools):
    """Rough token estimate (4 chars per token) of the tool schemas."""
    try:
        return sum(len(json.dumps(_spec(t), default=str)) for t in tools) // 4
    except Exception:
        return sum(len(str(t)) for t in tools) // 4


def _mentions(words, text):
    return any(re.search(r"\b" + re.escape(w), text) for w in words)


def _words(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOPWORDS]


def _match(a, b):
    """Loose word match: equal, or one is a prefix of the other (min 4 chars)."""
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def _rank(tools, query, limit, ignore=()):
    """Score tools by query words found in the tool name (x3) and description (x1).
    Words in `ignore` (app names) don't count, so only the action words decide."""
    q = [w for w in _words(query) if not any(_match(w, i) for i in ignore)]
    if not q:
        return []
    scored = []
    for t in tools:
        name_words = _name(t).lower().split("_")[1:]  # drop the app prefix
        desc_words = _words(str(_spec(t).get("description", ""))[:600])
        score = sum(3 for w in q if any(_match(w, n) for n in name_words))
        score += sum(1 for w in q if any(_match(w, d) for d in desc_words))
        # small penalty per name word the query didn't ask for: JIRA_CREATE_ISSUE beats
        # JIRA_CREATE_ISSUE_LINK_TYPE for "jira create issue"
        score -= 0.5 * sum(1 for n in name_words if not any(_match(w, n) for w in q))
        if score > 0:
            # prefer short, focused tools when scores tie
            scored.append((score, -len(json.dumps(_spec(t), default=str)), _name(t), t))
    scored.sort(key=lambda s: (-s[0], -s[1], s[2]))
    return [s[3] for s in scored[:limit]]


def _make_find_tools(user_id, all_tools):
    """Local search tool: finds tools among ALL the user's tools and registers
    them on the running agent (Strands re-reads the tool list every model call)."""

    @tool(context=True)
    def find_tools(query: str, tool_context: ToolContext) -> str:
        """Find and enable tools for connected apps (Gmail, Google Calendar, Zoom, Google Drive,
        Slack, Notion, Jira, Discord, ...) that are not loaded yet. Describe the action in a few
        words, e.g. 'calendar delete event', 'slack send message', 'notion create page'.
        The returned tools become callable on your next step.

        Args:
            query: A few words naming the app and the action you need.
        """
        # If the query names an app ("discord ..."), search only that app's tools
        prefixes = {_prefix(t) for t in all_tools}
        named = {p for p in prefixes if p != "COMPOSIO"
                 and _mentions(TOOLKIT_KEYWORDS.get(p, []) + [p.lower()], query.lower())}
        pool = [t for t in all_tools if _prefix(t) in named] if named else all_tools
        app_words = [w for p in named for w in TOOLKIT_KEYWORDS.get(p, []) + [p.lower()]]
        hits = _rank(pool, query, FIND_TOOLS_LIMIT, ignore=app_words)
        if not hits:
            if named:
                return (f"The connected {', '.join(sorted(named)).title()} tools can't do that. "
                        "Tell the user this action isn't supported for that app.")
            return "No matching tools found. The app may not be connected; ask the user to connect it on the dashboard."
        registry = tool_context.agent.tool_registry
        expiry = _recent.setdefault(user_id, {})
        now = time.time()
        lines = []
        for t in hits:
            if _name(t) not in registry.registry:
                registry.register_tool(t)
            expiry[_name(t)] = now + STICKY_SECONDS
            desc = str(_spec(t).get("description", "")).strip().split("\n")[0][:160]
            lines.append(f"- {_name(t)}: {desc}")
        print(f"🔎 find_tools({query!r}) -> {[_name(t) for t in hits]}")
        return "These tools are now available. Call the one that fits:\n" + "\n".join(lines)

    return find_tools


def select_tools(user_id, message, tools):
    """Return only the tools this message needs, plus the find_tools fallback."""
    global _printed_breakdown

    if os.getenv("TOOL_ROUTING", "on").strip().lower() == "off":
        return tools

    by_prefix = {}
    for t in tools:
        by_prefix.setdefault(_prefix(t), []).append(t)
    by_name = {_name(t): t for t in tools}

    if not _printed_breakdown:  # once per server start: who costs what
        _printed_breakdown = True
        print("🧮 Tool cost by toolkit (rough tokens per model call if all were sent):")
        for p, ts in sorted(by_prefix.items(), key=lambda kv: -_tokens(kv[1])):
            print(f"     {p:<18} {len(ts):>4} tools  ≈ {_tokens(ts):>8,}")

    text = (message or "").lower()
    now = time.time()
    expiry = _recent.setdefault(user_id, {})

    # 1. which toolkits does the message talk about?
    toolkits = {p for p in by_prefix if p != "COMPOSIO"
                and _mentions(TOOLKIT_KEYWORDS.get(p, [p.lower()]), text)}
    # "zoom meeting" is Zoom, not Calendar, unless Calendar words other than "meeting" appear
    if "ZOOM" in toolkits and "GOOGLECALENDAR" in toolkits:
        cal_words = [w for w in TOOLKIT_KEYWORDS["GOOGLECALENDAR"] if w != "meeting"]
        if not _mentions(cal_words, text):
            toolkits.discard("GOOGLECALENDAR")
    # "send the details to bob@x.com" needs Gmail even without the word "email"
    if EMAIL_ADDRESS.search(text) and "GMAIL" in by_prefix and _mentions(["send", "share", "tell", "details"], text):
        toolkits.add("GMAIL")

    # 2. pick tools inside each toolkit
    picked = []
    for p in sorted(toolkits):
        rules = ACTION_RULES.get(p)
        if rules:
            hits = [r for r in rules if _mentions(r[0], text)]
            strong = [r for r in hits if len(r) < 3]
            names = [n for r in (strong or hits) for n in r[1]]
            names = names or CORE_TOOLS.get(p, [])
            picked += [n for n in names if n in by_name]
        else:
            picked += [_name(t) for t in _rank(by_prefix[p], text, RANKED_PER_TOOLKIT)]

    # 3. follow-ups: keep recently sent/found tools
    picked += [n for n, exp in expiry.items() if exp > now and n in by_name]

    names = list(dict.fromkeys(picked))  # de-dupe, keep order
    for n in names:
        expiry[n] = now + STICKY_SECONDS
    selected = [by_name[n] for n in names]

    print(f"🧮 Sending {len(selected)}/{len(tools)} tools "
          f"≈ {_tokens(selected):,} of ≈ {_tokens(tools):,} tokens "
          f"| {names or 'none'} (+find_tools)")
    return selected + [_make_find_tools(user_id, tools)]
