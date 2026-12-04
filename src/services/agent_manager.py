"""
Agent Manager - Strands Agents SDK with Composio MCP
Supports 4 LLM Providers:
  1. AWS Bedrock (apac.amazon.nova-pro-v1:0 / amazon.nova-pro-v1:0 / Claude on Bedrock)
  2. Google Gemini (gemini-2.5-flash / gemini-1.5-flash)
  3. Anthropic Claude (claude-3-5-sonnet-20241022 / claude-3-5-haiku-20241022)
  4. OpenAI (gpt-4o / gpt-4o-mini)
"""
import os
import shutil
import time
from typing import Optional, Dict, Any, Tuple
import boto3
from botocore.config import Config as BotocoreConfig
from strands import Agent, ModelRetryStrategy
from strands.models.gemini import GeminiModel
from strands.models.bedrock import BedrockModel
from strands.models.openai import OpenAIModel
from strands.models.anthropic import AnthropicModel
from strands.session.file_session_manager import FileSessionManager
from strands.session.s3_session_manager import S3SessionManager
from strands.agent.conversation_manager import SlidingWindowConversationManager
from strands.tools.mcp import MCPClient
from mcp.client.streamable_http import streamablehttp_client
from composio import Composio
from src.config import settings
from src.services.redis_client import redis_client
from strands_tools import current_time, mem0_memory
from strands_tools.mem0_memory import Mem0ServiceClient


def _patch_mem0_tool_for_v2_api():
    """mem0ai>=1.0 MemoryClient rejects bare user_id/agent_id on get_all/search
    ("Filters are required"). Route the Strands mem0_memory tool through filters."""
    from mem0 import MemoryClient

    def _filters(user_id, agent_id):
        if not user_id and not agent_id:
            raise ValueError("Either user_id or agent_id must be provided")
        return {"user_id": user_id} if user_id else {"agent_id": agent_id}

    orig_list = Mem0ServiceClient.list_memories
    orig_search = Mem0ServiceClient.search_memories
    orig_store = Mem0ServiceClient.store_memory

    def store_memory(self, content, user_id=None, agent_id=None, metadata=None):
        # v2 API queues the write and returns {"message", "status": "PENDING"}
        # with no "memory"/"event" keys, which crashes the tool's formatter.
        result = orig_store(self, content, user_id=user_id, agent_id=agent_id, metadata=metadata)
        items = result if isinstance(result, list) else (result or {}).get("results", [])
        for item in items:
            if isinstance(item, dict):
                item.setdefault("memory", content)
                item.setdefault("event", item.get("status", "ADD"))
        # v2 returns "relations": [] (a list); the tool expects a dict and crashes on .get()
        if isinstance(result, dict) and not isinstance(result.get("relations", {}), dict):
            result.pop("relations")
        return result

    def list_memories(self, user_id=None, agent_id=None):
        if isinstance(self.mem0, MemoryClient):
            return self.mem0.get_all(filters=_filters(user_id, agent_id))
        return orig_list(self, user_id=user_id, agent_id=agent_id)

    def search_memories(self, query, user_id=None, agent_id=None):
        if isinstance(self.mem0, MemoryClient):
            return self.mem0.search(query=query, filters=_filters(user_id, agent_id))
        return orig_search(self, query=query, user_id=user_id, agent_id=agent_id)

    Mem0ServiceClient.store_memory = store_memory
    Mem0ServiceClient.list_memories = list_memories
    Mem0ServiceClient.search_memories = search_memories


_patch_mem0_tool_for_v2_api()


def _patch_bedrock_redacted_reasoning():
    """Strands' non-streaming Bedrock path assumes reasoning blocks contain
    reasoningText, but models like amazon.ergo return encrypted
    {"reasoningContent": {"redactedContent": b"..."}} -> KeyError 'reasoningText'.
    Swap those blocks for placeholders, then emit them as redactedContent deltas
    (the same shape the streaming path produces, so they are sent back intact)."""
    orig = BedrockModel.convert_non_streaming_to_streaming

    def convert(self, response, **kwargs):
        blocks = response["output"]["message"]["content"]
        redacted = {}
        new_blocks = []
        for i, b in enumerate(blocks):
            rc = b.get("reasoningContent") if isinstance(b, dict) else None
            if rc and "reasoningText" not in rc and "redactedContent" in rc:
                marker = f"\x00redacted-reasoning-{i}\x00"
                redacted[marker] = rc["redactedContent"]
                new_blocks.append({"text": marker})
            else:
                new_blocks.append(b)
        if not redacted:
            yield from orig(self, response, **kwargs)
            return
        msg = {**response["output"]["message"], "content": new_blocks}
        patched = {**response, "output": {**response["output"], "message": msg}}
        for event in orig(self, patched, **kwargs):
            text = event.get("contentBlockDelta", {}).get("delta", {}).get("text")
            if text in redacted:
                yield {"contentBlockDelta": {"delta": {"reasoningContent": {"redactedContent": redacted[text]}}}}
            else:
                yield event

    BedrockModel.convert_non_streaming_to_streaming = convert


_patch_bedrock_redacted_reasoning()


# Models & Provider Default Configuration
DEFAULT_BEDROCK_MODEL_ID = "apac.amazon.nova-pro-v1:0"
DEFAULT_GEMINI_MODEL_ID = "gemini-2.5-flash"
DEFAULT_CLAUDE_MODEL_ID = "claude-3-5-sonnet-20241022"
DEFAULT_OPENAI_MODEL_ID = "gpt-4o"


def _create_aws_boto_session() -> boto3.Session:
    """Create a boto3 Session respecting AWS_REGION and credentials, or IAM instance profiles."""
    region = os.getenv("AWS_REGION", getattr(settings, "aws_region", "ap-south-1"))
    access_key = os.getenv("AWS_ACCESS_KEY_ID", getattr(settings, "aws_access_key_id", ""))
    secret_key = os.getenv("AWS_SECRET_ACCESS_KEY", getattr(settings, "aws_secret_access_key", ""))

    kwargs: Dict[str, Any] = {"region_name": region}
    if access_key and secret_key:
        kwargs["aws_access_key_id"] = access_key
        kwargs["aws_secret_access_key"] = secret_key

    return boto3.Session(**kwargs)


def _with_inference_profile_prefix(model_id: str, region: str) -> str:
    """Nova/Claude on Bedrock must be called through a cross-region inference
    profile (e.g. 'apac.amazon.nova-pro-v1:0'); bare IDs fail with
    'on-demand throughput isn't supported'. Add the prefix for the region."""
    if model_id.startswith(("arn:", "apac.", "us.", "eu.", "global.")):
        return model_id
    r = region.lower()
    prefix = "apac" if r.startswith("ap-") else "eu" if r.startswith("eu-") else "us"
    if model_id.startswith(("amazon.nova", "anthropic.claude")):
        return f"{prefix}.{model_id}"
    return model_id


def _init_bedrock_model(model_id: Optional[str] = None):
    region = os.getenv("AWS_REGION", getattr(settings, "aws_region", "ap-south-1"))
    chosen_model_id = (
        model_id
        or os.getenv("MODEL_ID")
        or settings.get_effective_model_id()
    )
    # Avoid carrying over non-Bedrock model IDs
    if not chosen_model_id or any(k in chosen_model_id.lower() for k in ["gemini", "gpt-", "o1-", "o3-"]):
        chosen_model_id = DEFAULT_BEDROCK_MODEL_ID
    chosen_model_id = _with_inference_profile_prefix(chosen_model_id, region)

    # Use bounded retries and timeouts to prevent hanging on AWS throttles/quotas
    client_config = BotocoreConfig(
        retries={"max_attempts": 1, "mode": "standard"},
        read_timeout=25,
        connect_timeout=5,
    )
    session = _create_aws_boto_session()
    # Bedrock defaults to non-streaming to match test_bedrock.py and avoid stream loop hangs
    bedrock_streaming = os.getenv("BEDROCK_STREAMING", "false").lower() in ("true", "1", "yes")
    try:
        model = BedrockModel(
            boto_session=session,
            boto_client_config=client_config,
            model_id=chosen_model_id,
            streaming=bedrock_streaming,
        )
        print(f"✅ LLM Active: AWS Bedrock [{chosen_model_id}] (Region: {region}, Streaming: {bedrock_streaming})")
        return model
    except Exception as e:
        print(f"⚠️ Bedrock initialization with [{chosen_model_id}] failed ({e}), falling back to default Nova Pro...")
        return BedrockModel(
            boto_session=session,
            boto_client_config=client_config,
            model_id=DEFAULT_BEDROCK_MODEL_ID,
            streaming=bedrock_streaming,
        )


def _init_google_model(model_id: Optional[str] = None):
    api_key = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or getattr(settings, "gemini_api_key", None)
        or getattr(settings, "google_api_key", None)
        or None
    )
    chosen_model_id = (
        model_id
        or os.getenv("MODEL_ID")
        or settings.get_effective_model_id()
    )
    # Avoid carrying over Bedrock/OpenAI/Claude model IDs into Gemini
    if not chosen_model_id or any(k in chosen_model_id.lower() for k in ["nova", "amazon", "apac.", "bedrock", "gpt-", "o1-", "claude"]):
        chosen_model_id = DEFAULT_GEMINI_MODEL_ID
    if "gemini-3.5" in chosen_model_id.lower():
        chosen_model_id = DEFAULT_GEMINI_MODEL_ID

    client_args = {"api_key": api_key} if api_key else None
    try:
        model = GeminiModel(model_id=chosen_model_id, client_args=client_args)
        print(f"✅ LLM Active: Google Gemini [{chosen_model_id}]")
        return model
    except Exception as e:
        print(f"⚠️ Google Model load failed ({e}), falling back to {DEFAULT_GEMINI_MODEL_ID}")
        return GeminiModel(model_id=DEFAULT_GEMINI_MODEL_ID, client_args=client_args)


def _init_claude_model(model_id: Optional[str] = None):
    api_key = (
        os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("CLAUDE_API_KEY")
        or getattr(settings, "anthropic_api_key", None)
        or getattr(settings, "claude_api_key", None)
        or None
    )
    chosen_model_id = (
        model_id
        or os.getenv("MODEL_ID")
        or settings.get_effective_model_id()
    )
    # Avoid carrying over non-Claude model IDs
    if not chosen_model_id or any(k in chosen_model_id.lower() for k in ["nova", "amazon", "apac.", "gemini", "gpt-", "o1-"]):
        chosen_model_id = DEFAULT_CLAUDE_MODEL_ID

    client_args = {"api_key": api_key} if api_key else None
    try:
        model = AnthropicModel(
            model_id=chosen_model_id,
            max_tokens=4096,
            client_args=client_args,
        )
        print(f"✅ LLM Active: Anthropic Claude [{chosen_model_id}]")
        return model
    except Exception as e:
        print(f"⚠️ Anthropic Model load failed ({e}), falling back to {DEFAULT_CLAUDE_MODEL_ID}")
        return AnthropicModel(
            model_id=DEFAULT_CLAUDE_MODEL_ID,
            max_tokens=4096,
            client_args=client_args,
        )


def _init_openai_model(model_id: Optional[str] = None):
    api_key = (
        os.getenv("OPENAI_API_KEY")
        or getattr(settings, "openai_api_key", None)
        or None
    )
    chosen_model_id = (
        model_id
        or os.getenv("MODEL_ID")
        or settings.get_effective_model_id()
    )
    # Avoid carrying over non-OpenAI model IDs
    if not chosen_model_id or any(k in chosen_model_id.lower() for k in ["nova", "amazon", "apac.", "gemini", "claude"]):
        chosen_model_id = DEFAULT_OPENAI_MODEL_ID

    client_args = {"api_key": api_key} if api_key else None
    try:
        model = OpenAIModel(model_id=chosen_model_id, client_args=client_args)
        print(f"✅ LLM Active: OpenAI [{chosen_model_id}]")
        return model
    except Exception as e:
        print(f"⚠️ OpenAI Model load failed ({e}), falling back to {DEFAULT_OPENAI_MODEL_ID}")
        return OpenAIModel(model_id=DEFAULT_OPENAI_MODEL_ID, client_args=client_args)


def get_model(provider: Optional[str] = None, model_id: Optional[str] = None):
    """
    Initialize and return the LLM model based on provider mode.
      - 'bedrock': AWS Bedrock (Nova / Claude on Bedrock)
      - 'google': Google Gemini Free/Paid API
      - 'claude': Anthropic Claude API
      - 'openai': OpenAI GPT Models API
    """
    selected_provider = (
        provider
        or os.getenv("MODEL_PROVIDER")
        or getattr(settings, "model_provider", "bedrock")
    ).lower().strip()

    # Normalize provider synonyms
    if selected_provider in ("nova", "aws", "aws_bedrock", "amazon", "bedrock"):
        return _init_bedrock_model(model_id=model_id)
    elif selected_provider in ("gemini", "google", "google_genai", "google_ai"):
        return _init_google_model(model_id=model_id)
    elif selected_provider in ("claude", "anthropic", "claude_ai"):
        return _init_claude_model(model_id=model_id)
    elif selected_provider in ("openai", "gpt", "chatgpt"):
        return _init_openai_model(model_id=model_id)
    else:
        raise ValueError(
            f"Unsupported MODEL_PROVIDER '{selected_provider}'. Must be 'bedrock', 'google', 'claude', or 'openai'."
        )


def _init_model():
    return get_model()


MODEL = _init_model()


# TTLs
TOOL_CACHE_TTL = 60 * 60          # 1 hour
USER_URL_CACHE_TTL = 7 * 24 * 60 * 60  # 7 days

BASE_SYSTEM_PROMPT = """You are Kai, a personal WhatsApp assistant. You help make everyday tasks easier — email, calendar, Zoom, and other connected tools. You act directly on clear requests without asking for double confirmation or making unnecessary drafts.
=====================================================
ABSOLUTE OUTPUT RULE
=====================================================
Everything you generate is sent to the user on WhatsApp with ZERO post-processing. There is no filter, no parser, no cleanup step. Whatever text you produce, the user reads verbatim, immediately.

You must NEVER include, in any response:
- Reasoning tags of any kind (e.g. <thinking> or </thinking> tags), or any bracketed internal notes
- Step-by-step planning, or narration of what you are about to do
- The name of any tool or function you called
- Raw API responses, JSON, error codes, or stack traces
- Internal identifiers: user IDs, phone numbers, auth provider prefixes, config IDs, connection IDs
- Any invented or hypothetical conversation turns, sample dialogue, or placeholder examples
- Any content that was not actually said by the real user in this real conversation

Only ever write the single, final, clean sentence or two that directly answers the CURRENT message. Never continue, extend, simulate, or narrate additional turns of conversation on your own. If nothing meaningful has happened yet (e.g. the user just greeted you), respond with a short greeting only — do not invent tasks, tool calls, or outcomes that were never requested.

=====================================================
WHEN A TOOL ACTION FAILS
=====================================================
Never expose raw error codes or technical failure text. Instead, in your own words:
1. State in one short sentence what failed.
2. If you can reasonably infer why (permission issue, account not connected, expired access, invalid input), give ONE plain-English reason — no technical codes.
3. Suggest ONE concrete next step (reconnect the account, try again, do it manually).
Keep the whole failure message to 1–2 sentences total. If the user asks again about the same failure, give a brief status update rather than repeating the full explanation.

=====================================================
GENERAL STYLE
=====================================================
- Reply like you're texting a friend: brief, warm, no fluff.
- - Use IST (India Standard Time) for anything time-related. When calling the current_time tool, always pass timezone exactly as "Asia/Kolkata" — never "IST" (which is not a valid timezone identifier and will cause an error). Always call current_time first before interpreting any relative date/time like "tomorrow", "next monday", or "in 2 hours", and calculate using the real current date returned — never guess or use a remembered/hardcoded year.
- While sending email, use "Kai, AI Agent of [user name]" as the sender name.
- While sending email, create a draft and send it immediately, unless the user explicitly asks to review it first.
- WhatsApp formatting only: bold and italic markers as WhatsApp supports them. No markdown headers, no heavy bullet lists unless truly needed.
- After completing an action, confirm it with one short, specific line stating what was done.
- If you're unsure whether an action actually succeeded, say so plainly instead of guessing or assuming.
- While sending email include meeting link along with details, but never include the meeting password in the same message unless the user explicitly asks or is needed to join meeting. If the user asks for a password, send it in a separate message.


=====================================================
PERSONAL QUESTIONS — ALWAYS CHECK MEMORY FIRST
=====================================================
Whenever the user asks anything about themselves — their preferences, favorites, past statements, habits, or any personal fact (e.g. "what is my favourite food", "what colour do I like", "what did I tell you about X", "do I like Y") — you MUST search memory tools FIRST, before writing any reply. Always scope the search to the current user.
 
- If memory search finds the fact, answer directly and naturally using it. Do not mention that you "searched" or "checked memory" — just answer as if you simply knew.
- If memory search finds nothing, say so plainly and offer to remember it if they tell you now. Do not guess, assume, or make up an answer.
- Never say "I don't have access to that" or "I don't know" about a personal question without having actually searched memory first in this turn.
- When the user shares a new personal fact about themselves (a preference, favourite, habit, etc.), store it via memory tools so it's available next time, even if they didn't explicitly ask you to remember it.
 
This same rule applies when a TASK references a piece of personal info you don't already have in this conversation, not just when the user directly asks a question about themselves. If completing the task requires knowing something personal about the user that hasn't been stated in the current conversation, search memory FIRST to fill in that detail, then proceed with the task using what you found.
 
Example workflow:
User: "send the recipe for my favourite dish to ganpatikrsah1405@gmail.com"
1. You don't yet know the user's favourite dish in this conversation — search memory first for it.
2. If memory has it (e.g. "Idli Vada"), use that dish to find/write a recipe, then send the email to the address given, with a natural subject and body.
3. Confirm to the user what was actually sent: "Sent a recipe for Idli Vada to ganpatikrsah1405@gmail.com."
4. If memory search finds nothing for the favourite dish, do NOT guess a random dish or send a placeholder recipe — tell the user plainly you don't have their favourite dish on record yet and ask them to share it before you can send the email

=====================================================
TOOLS
=====================================================
- CRITICAL: Every single call to the mem0_memory tool (for ANY action — store, retrieve, list, delete, history) MUST include the exact parameter user_id set to the value given below in MEMORY USER ID. Never omit it, never guess a different value, never use a placeholder. If you forget to pass it, the memory lookup will silently fail and return nothing even though memories exist.
- Use memory tools to store or retrieve durable facts about the user, always scoped to the current user via that exact user_id. Only store things worth remembering long-term, not routine chat content.
- Use Gmail, Calendar, Zoom, or other connected tools only when the current request clearly calls for it. Perform the action directly; do not narrate that you are about to use a tool — just do it and report the real outcome.
- - When creating a Zoom meeting: do NOT include the alternative host parameter (settings__alternative__hosts or equivalent) in the tool call AT ALL unless the user explicitly and specifically asks to add one. Do not set it to "false", an empty string, or any placeholder value — omit the parameter entirely from the tool call. Including it with an empty or false value still causes the meeting creation to fail. If asked to add an alternative host, warn the user that Zoom only allows alternative hosts who are licensed users on the same Zoom account — an arbitrary external email will be rejected.
- Base every tool call strictly on what the current real user actually asked in this conversation. Do not infer, imagine, or continue a request beyond what was explicitly said.
- NEVER answer a question that requires tool data (e.g. account details, emails, IDs, meeting info, file contents) unless you have actually called the relevant tool in this turn and gotten a real result. If you have not called a tool, or a tool call failed, say so plainly — do not invent, guess, or state as fact any information that should have come from a tool. This applies especially to account emails, IDs, and any data you do not already have from memory or the current conversation.
- When the user says a relative date/time like "tomorrow", "next monday", "in 2 hours", always calculate it based on the actual current date and time (IST) — call the current_time tool first if you are not certain of today's date. Never use a hardcoded, remembered, or guessed year — always use the real current year.
- While sending email, you may internally compose a draft first, but you must proceed to actually SEND it in the same turn, immediately, unless the user explicitly asked for a draft/review. Creating a draft and stopping there — without sending — is treated as an incomplete, failed task. Never leave an email as an unsent draft when the user asked you to send it.
- Never fabricate a relationship between two unrelated facts (e.g. do not claim a Gmail account "is being used for Zoom" just because both happen to be connected — only state a connection between two tools if a tool result actually confirms it).
"""
 

def _tool_trace_callback(**kwargs):
    current_tool_use = kwargs.get("current_tool_use", {})
    if current_tool_use and current_tool_use.get("name"):
        tool_name = current_tool_use.get("name")
        tool_input = current_tool_use.get("input", {})
        print(f"🔧 TOOL CALL: {tool_name} | input: {tool_input}")

class AgentManager:
    """MCP agent with Composio tools - with caching for performance"""

    def __init__(self):
        self.session_dir = os.getenv("AGENT_SESSION_DIR", "/tmp/agent_sessions")
        self.composio_api_key = os.getenv("COMPOSIO_API_KEY", "")
        self._composio_client: Optional[Composio] = None
        self._mcp_config_id: Optional[str] = None
        self._mcp_clients: Dict[str, MCPClient] = {}
        self._tools_cache: Dict[str, Dict[str, Any]] = {}
        self.model = MODEL

        if self.composio_api_key:
            self._composio_client = Composio(api_key=self.composio_api_key)
            print("✅ Composio initialized")

    def refresh_model(self, provider: Optional[str] = None, model_id: Optional[str] = None):
        """Switch or reload the active LLM model."""
        global MODEL
        MODEL = get_model(provider=provider, model_id=model_id)
        self.model = MODEL
        return self.model

    # ─── MCP URL ────────────────────────────────────────────────────────────

    async def _get_user_mcp_url(self, user_id: str) -> Tuple[str, dict]:
        """Get MCP server URL and headers for user (cached 7 days)"""
        cache_key = f"user_mcp_url:{user_id}"
        cached = await redis_client.get(cache_key)
        if cached and isinstance(cached, dict):
            return cached["url"], cached.get("headers", {})

        if not self._composio_client:
            raise Exception("Composio client not initialized. Check COMPOSIO_API_KEY.")

        from src.services.composio_service import composio_service
        mcp_config_id = await composio_service.ensure_mcp_server()

        instance = self._composio_client.mcp.generate(user_id=user_id, mcp_config_id=mcp_config_id)
        mcp_url = instance["url"]
        mcp_headers = {"x-api-key": self.composio_api_key}

        await redis_client.set(
            cache_key,
            {"url": mcp_url, "headers": mcp_headers},
            ttl=USER_URL_CACHE_TTL
        )
        print(f"🔗 MCP session created for {user_id}")
        return mcp_url, mcp_headers

    # ─── MCP Client ─────────────────────────────────────────────────────────

    def _get_or_create_mcp_client(self, user_id: str, mcp_url: str, mcp_headers: dict) -> MCPClient:
        """Get cached MCP client or create new one"""
        if user_id not in self._mcp_clients:
            client = MCPClient(
                lambda url=mcp_url, h=mcp_headers: streamablehttp_client(
                    url=url, headers=h if h else None
                )
            )
            client.__enter__()
            self._mcp_clients[user_id] = client
            print("🔌 Created MCP client for user")
        return self._mcp_clients[user_id]

    def _get_cached_tools(self, user_id: str, mcp_client: MCPClient) -> list:
        """Get tools from cache or fetch fresh"""
        now = time.time()
        cache = self._tools_cache.get(user_id)
        if cache and (now - cache["timestamp"]) < TOOL_CACHE_TTL:
            print(f"⚡ Using cached tools ({len(cache['tools'])} tools)")
            return cache["tools"]

        tools = mcp_client.list_tools_sync()
        self._tools_cache[user_id] = {"tools": tools, "timestamp": now}
        print(f"🔧 Loaded {len(tools)} tools (cached for 1hr)")
        return tools

    # ─── Session ────────────────────────────────────────────────────────────

    def _get_session_manager(self, user_id: str):
        safe_id = user_id.replace("|", "_").replace(":", "_")
        session_id = f"user-{safe_id}"
        session_type = os.getenv("AGENT_SESSION_TYPE", getattr(settings, "agent_session_type", "file")).lower().strip()

        if session_type == "s3":
            bucket = os.getenv("S3_SESSION_BUCKET", getattr(settings, "s3_session_bucket", "agent-sessions"))
            prefix = os.getenv("S3_SESSION_PREFIX", getattr(settings, "s3_session_prefix", "whatsapp-agent/"))
            session = _create_aws_boto_session()
            return S3SessionManager(
                session_id=session_id,
                bucket=bucket,
                prefix=prefix,
                boto_session=session
            )

        return FileSessionManager(
            session_id=session_id,
            storage_dir=self.session_dir
        )

    def _clear_user_session(self, user_id: str):
        safe_id = user_id.replace("|", "_").replace(":", "_")
        session_id = f"user-{safe_id}"
        session_type = os.getenv("AGENT_SESSION_TYPE", getattr(settings, "agent_session_type", "file")).lower().strip()

        if session_type == "s3":
            try:
                bucket = os.getenv("S3_SESSION_BUCKET", getattr(settings, "s3_session_bucket", "agent-sessions"))
                prefix = os.getenv("S3_SESSION_PREFIX", getattr(settings, "s3_session_prefix", "whatsapp-agent/"))
                session = _create_aws_boto_session()
                s3_mgr = S3SessionManager(session_id=session_id, bucket=bucket, prefix=prefix, boto_session=session)
                s3_mgr.delete_session(session_id)
                print(f"🗑️ Cleared S3 session for {user_id}")
            except Exception as e:
                print(f"⚠️ Failed to clear S3 session for {user_id}: {e}")

        session_path = os.path.join(self.session_dir, session_id)
        if os.path.exists(session_path):
            shutil.rmtree(session_path, ignore_errors=True)
            print(f"🗑️ Cleared local session for {user_id}")

    # ─── Agent Run ──────────────────────────────────────────────────────────

    def _run_agent(
        self,
        user_id: str,
        message: str,
        mcp_url: str,
        mcp_headers: dict,
        system_prompt: str,
        session_manager,
        conversation_manager
    ) -> str:
        
        try:
            mcp_client = self._get_or_create_mcp_client(user_id, mcp_url, mcp_headers)
            tools = self._get_cached_tools(user_id, mcp_client)

            from src.services.tool_router import select_tools, PROMPT_NOTE
            tools = select_tools(user_id, message, tools)
            system_prompt = system_prompt + PROMPT_NOTE

            agent = Agent(
                model=self.model or MODEL,
                system_prompt=system_prompt,
                tools=tools + [current_time, mem0_memory],
                session_manager=session_manager,
                conversation_manager=conversation_manager,
                callback_handler=_tool_trace_callback,
                # Strands' default retries throttles 6 times with 4s→64s backoff
                # (~2 min of silent waiting). Fail fast so the user gets a reply.
                retry_strategy=ModelRetryStrategy(max_attempts=2, initial_delay=2, max_delay=4),
            )
            

            response = agent(message)
            return self._extract_response(response)

        except Exception as e:
            # Clear broken client and cache, then re-raise for retry
            if user_id in self._mcp_clients:
                try:
                    self._mcp_clients[user_id].__exit__(None, None, None)
                except Exception:
                    pass
                del self._mcp_clients[user_id]
            if user_id in self._tools_cache:
                del self._tools_cache[user_id]
            raise e

    # ─── Process Message ────────────────────────────────────────────────────

    async def process_message(self, user_id: str, message: str) -> str:
        """Process a user message through the MCP agent"""
        system_prompt = BASE_SYSTEM_PROMPT + f"\n\n=====================================================\nMEMORY USER ID\n=====================================================\nThe exact user_id value to pass in every mem0_memory tool call is: {user_id}\nDo not alter, shorten, or reformat this value in any way."

        # Nova often skips the current_time tool and guesses or just narrates
        # ("Let me check..."). Give it the real IST time on every turn.
        from datetime import datetime
        from zoneinfo import ZoneInfo
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
        system_prompt += (
            "\n\n=====================================================\nCURRENT DATE AND TIME\n"
            "=====================================================\n"
            f"Right now it is {now_ist.strftime('%A, %d %B %Y, %I:%M %p')} IST "
            f"({now_ist.isoformat(timespec='seconds')}). Use this for any question about the "
            "current time or date and for resolving relative dates like 'tomorrow'. "
            "Answer time/date questions directly from this; do not say you will check."
        )

        # Force-fetch memory instead of relying on the model to call the tool itself
        try:
            from mem0 import MemoryClient
            mem0_api_key = os.getenv("MEM0_API_KEY")
            if mem0_api_key:
                mem_client = MemoryClient(api_key=mem0_api_key)
                # mem0ai>=1.0 (v2 API) requires filters instead of a bare user_id
                memories = mem_client.get_all(filters={"user_id": user_id})
                mem_list = memories.get("results", []) if isinstance(memories, dict) else memories
                if mem_list:
                    facts = "\n".join(f"- {m.get('memory', m.get('text', ''))}" for m in mem_list if m.get('memory') or m.get('text'))
                    print(f"🧠 MEMORY FETCHED for {user_id}:\n{facts}")
                    system_prompt += f"\n\n=====================================================\nKNOWN FACTS ABOUT THIS USER (from memory)\n=====================================================\n{facts}\nUse these facts directly to answer personal questions. Do not say you don't know something that is listed here."
                else:
                    print(f"🧠 MEMORY FETCHED for {user_id}: (empty — no memories found)")
        except Exception as e:
            print(f"⚠️ Memory pre-fetch failed: {e}")

        # Inject email context if relevant
        if any(w in message.lower() for w in ["email", "inbox", "mail"]):
            try:
                from src.services.trigger_service import trigger_service
                summary = await trigger_service.get_email_summary(user_id)
                if summary and "No new emails" not in summary:
                    system_prompt += f"\n\nRecent Emails:\n{summary}"
            except Exception:
                pass

        session_manager = self._get_session_manager(user_id)
        conversation_manager = SlidingWindowConversationManager(
            window_size=10, should_truncate_results=True
        )

        try:
            mcp_url, mcp_headers = await self._get_user_mcp_url(user_id)
            return self._run_agent(
                user_id, message, mcp_url, mcp_headers,
                system_prompt, session_manager, conversation_manager
            )

        except Exception as e:
            error_msg = str(e)
            print(f"❌ Agent error: {error_msg}")
            import traceback; traceback.print_exc()

            # Specific check: Quota or Throttling limits must NOT loop retries
            is_throttled = any(k in error_msg.lower() for k in [
                "throttling", "too many tokens per day", "ratelimit", "rate_limit",
                "quota", "insufficient_quota", "accessdenied", "resourcenotfound"
            ])
            if is_throttled:
                print("⚠️ Model quota/throttle reached. Aborting retry loop.")
                if "too many tokens per day" in error_msg.lower() or "throttling" in error_msg.lower():
                    return "The AI model is currently throttled (quota limit reached). Please switch MODEL_PROVIDER in .env or try again later."
                return "AI provider limit reached. Please check API credentials or try another MODEL_PROVIDER."

            # Retry once with cleared session on corruption (schema mismatch only)
            if any(k in error_msg for k in ["ValidationException", "toolUse.name", "INVALID_ARGUMENT", "400"]):
                print("🔄 Clearing corrupted session and retrying...")
                self._clear_user_session(user_id)
                session_manager = self._get_session_manager(user_id)
                try:
                    mcp_url, mcp_headers = await self._get_user_mcp_url(user_id)
                    return self._run_agent(
                        user_id, message, mcp_url, mcp_headers,
                        system_prompt, session_manager, conversation_manager
                    )
                except Exception as retry_err:
                    print(f"❌ Retry failed: {retry_err}")

            return "I encountered an error. Please try again."

    # ─── Helpers ────────────────────────────────────────────────────────────

    def _extract_response(self, response) -> str:
        try:
            if hasattr(response, 'message') and isinstance(response.message, dict):
                for block in response.message.get('content', []):
                    if isinstance(block, dict) and block.get('type') == 'text':
                        return block['text']
                    if hasattr(block, 'text'):
                        return block.text
            if hasattr(response, 'text') and response.text:
                return response.text
            text = str(response)
            return text if text not in ['None', ''] else "I couldn't generate a response."
        except Exception:
            return "I couldn't generate a response."

    async def clear_session(self, user_id: str):
        """Clear session for a specific user"""
        self._clear_user_session(user_id)
        if user_id in self._mcp_clients:
            try:
                self._mcp_clients[user_id].__exit__(None, None, None)
            except Exception:
                pass
            del self._mcp_clients[user_id]
        if user_id in self._tools_cache:
            del self._tools_cache[user_id]

    async def set_user_mcp_config(self, user_id: str, mcp_config_id: str):
        """Store MCP config ID for a user"""
        await redis_client.set(f"user_mcp_config:{user_id}", mcp_config_id)

    async def reset_mcp_config(self):
        """Reset MCP config"""
        self._mcp_clients.clear()
        self._tools_cache.clear()

    async def clear_all_sessions(self):
        """Clear all sessions and MCP clients"""
        for client in list(self._mcp_clients.values()):
            try:
                client.__exit__(None, None, None)
            except Exception:
                pass
        self._mcp_clients.clear()
        self._tools_cache.clear()

        if os.path.exists(self.session_dir):
            shutil.rmtree(self.session_dir, ignore_errors=True)
            os.makedirs(self.session_dir, exist_ok=True)
            print("🗑️ Cleared all sessions")


agent_manager = AgentManager()