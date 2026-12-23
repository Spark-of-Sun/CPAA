"""Prometheus metrics, served at /metrics (kept private by nginx). No user data in labels."""
from prometheus_client import Counter, Histogram

REPLY_SECONDS = Histogram("cpaa_reply_seconds", "Time from picking up a chat message to having the reply",
                          ["outcome"], buckets=(0.5, 1, 1.5, 2, 3, 5, 8, 13, 20, 30, 60))
TOOL_CALLS = Counter("cpaa_tool_calls_total", "Agent tool calls", ["app", "outcome"])
TOOL_CACHE = Counter("cpaa_tool_result_cache_total", "Read-only tool calls answered from cache or not", ["result"])
TRIGGER_ITEMS = Counter("cpaa_trigger_items_total", "Trigger items after rating", ["app", "priority"])
RATER_CALLS = Counter("cpaa_rater_calls_total", "Batches sent to the rating model", ["outcome"])
ALERT_SECONDS = Histogram("cpaa_alert_seconds", "Time from an email or message being created to its urgent alert",
                          buckets=(10, 20, 30, 45, 60, 75, 90, 120, 180, 300, 600))
TOKENS = Counter("cpaa_tokens_total", "Model tokens used for chat replies", ["kind"])
TOKENS_PER_REPLY = Histogram("cpaa_tokens_per_reply", "Input tokens per chat reply, all model calls together",
                             buckets=(500, 1000, 2000, 3000, 5000, 8000, 12000, 20000, 40000, 80000))
DROPPED = Counter("cpaa_unverified_messages_total", "WhatsApp messages dropped from unverified numbers")
