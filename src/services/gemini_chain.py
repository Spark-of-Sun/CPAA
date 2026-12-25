"""Gemini with backups: when a model is overloaded, out of free quota or silent, the next one answers.

The switch happens inside one model call, before any of its answer is used. Tools that already ran in this turn are
not run again: the next model gets the same conversation, results included."""
import asyncio
import os
import re
import time
from typing import Any, Dict, List

from google.genai import errors
from strands.models.gemini import GeminiModel
from strands.types.exceptions import ModelThrottledException

# Free-tier models that can use tools, the most reliable first (measured 2026-12-25: the first three always answered
# within 10 seconds, the others often didn't); among equals the more capable one. GEMINI_CHAT_MODELS replaces the list.
FREE_MODELS = ("gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-helium,gemini-4-hydrogen,"
               "gemini-3.8-flash,gemini-3.6-flash")
MAX_MODELS = 7
FIRST_WORD_SECONDS = float(os.getenv("GEMINI_FIRST_WORD_SECONDS", "10"))  # silent for longer: try the next model
LAST_WAIT_SECONDS = 30   # nobody left after this one, so give it time
REST, LONG_REST, GONE = 300, 3600, 24 * 3600

_resting: Dict[str, float] = {}  # model -> when it may be tried again
_failures: Dict[str, int] = {}   # in a row


def chat_models(first: str = "") -> List[str]:
    names = [first] + (os.getenv("GEMINI_CHAT_MODELS", "").strip() or FREE_MODELS).split(",")
    return list(dict.fromkeys(n.strip() for n in names if n.strip()))[:MAX_MODELS]


def _status(error: Exception) -> int:
    cause = error.__cause__ if isinstance(error, ModelThrottledException) else error
    return int(getattr(cause, "code", 0) or (429 if isinstance(error, ModelThrottledException) else 0))


def _rest(model: str, error: Exception) -> str:
    """How long to leave a model alone, and why"""
    status = _status(error)
    details = str(error.__cause__ or error)
    _failures[model] = _failures.get(model, 0) + 1
    if status == 400:  # about this request, not the model
        return "refused the request"
    if status in (401, 403, 404):
        seconds, why = GONE, f"not available ({status})"
    elif status == 429:
        daily = re.search(r"per ?day", details, re.I)
        seconds, why = (LONG_REST, "today's free quota is used up") if daily else (60, "too many requests this minute")
    else:
        seconds = min(REST * 2 ** (_failures[model] - 1), LONG_REST)
        why = "no answer in time" if isinstance(error, (asyncio.TimeoutError, TimeoutError)) else f"busy ({status or type(error).__name__})"
    _resting[model] = time.time() + seconds
    return why


class GeminiChain(GeminiModel):
    def __init__(self, models: List[str], client_args: Any = None):
        super().__init__(model_id=models[0], client_args=client_args)
        self.models = models
        self._each = {m: GeminiModel(model_id=m, client_args=client_args) for m in models}

    def _order(self) -> List[str]:
        now = time.time()
        ready = [m for m in self.models if _resting.get(m, 0) <= now]
        return ready or sorted(self.models, key=lambda m: _resting[m])  # all resting: the one due back first

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
        order, refused, last = self._order(), None, None
        while order:
            model = order.pop(0)
            chunks = self._each[model].stream(messages, tool_specs, system_prompt, **kwargs)
            held: List[Any] = []
            try:
                # "message start" comes before the model has said anything, so wait for the chunk after it
                async with asyncio.timeout(FIRST_WORD_SECONDS if order else LAST_WAIT_SECONDS):
                    while len(held) < 2:
                        held.append(await anext(chunks))
            except (errors.APIError, ModelThrottledException, asyncio.TimeoutError, OSError) as e:
                why = _rest(model, e)
                refused, last = (e if _status(e) == 400 else refused), e
                print(f"{model}: {why}" + (f"; trying {order[0]}" if order else ""))
                continue
            except Exception as e:
                if not type(e).__module__.startswith(("httpx", "httpcore", "aiohttp")):  # connection trouble only
                    raise
                print(f"{model}: {_rest(model, e)}" + (f"; trying {order[0]}" if order else ""))
                last = e
                continue
            finally:
                if len(held) < 2:
                    await chunks.aclose()
            _failures.pop(model, None)
            _resting.pop(model, None)
            print(f"Answered by {model}")
            for chunk in held:
                yield chunk
            async for chunk in chunks:
                yield chunk
            return
        if refused:
            raise refused
        # Not a "throttled" error: Strands would wait and go through the whole list again
        raise RuntimeError(f"No Gemini model could answer (quota or overload): {last}") from last
