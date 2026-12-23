# Code history

Early versions of two central files, kept for reference. They are not used by the app.

| File | Shows | Source |
|---|---|---|
| `fig_1_1_main.py.txt` | Application startup | Exact copy from commit `d9cbc74` (10 September 2026) |
| `fig_1_2_agent_prompt.py.txt` | MCP connection and system prompt | Typed out from the figure; older than this repository |

## Where each part is today

| In the figure | Now | What changed |
|---|---|---|
| Routers, `lifespan`, Redis connection | `src/main.py` | More routers; the same structure |
| `trigger_service.start_listener()` | `trigger_service.start()` in `src/main.py` | Also starts ranking and the daily summary |
| `clear_all_sessions()` at startup | Removed | Conversations now survive a restart; a damaged one is cleared by itself |
| `MCP_SERVER_ID` | `ensure_user_mcp_server()` in `src/services/composio_service.py` | One per user, created automatically |
| `USER_URL_CACHE_TTL` | `src/services/agent_manager.py` | Unchanged: 7 days |
| `BASE_SYSTEM_PROMPT` | `src/services/agent_manager.py` | Same rules, shorter; approvals and safety added |
| `mem0_memory` tool | `memory` tool in `src/services/agent_tools.py` | Always limited to the current user |

## Useful commands

```bash
git show d9cbc74:src/main.py                          # the startup code as committed
git log --oneline -- src/main.py                      # every change to it since
git show d9cbc74:src/services/agent_manager.py        # the oldest agent prompt in Git
```
