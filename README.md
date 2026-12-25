# CPAA: Configurable Personal AI Agent

A personal assistant on WhatsApp. You write in plain language; it works with your email, calendar,
chat and other apps, keeps your tasks, and alerts you when something urgent arrives. The assistant
is called **Kai**.

> **You:** Email priya@example.com that the review moved to Thursday
> **Kai:** Please confirm: *Gmail: send email* … Reply *yes* to go ahead, or *no* to cancel.
> **You:** yes
> **Kai:** Sent!

| Guide | For |
|---|---|
| This file | What it does, how it works, running it locally |
| [DEPLOY.md](DEPLOY.md) | Installing and updating it on a server |
| [DEPLOY_DOMAIN.md](DEPLOY_DOMAIN.md) | Putting it on a domain with Cloudflare Tunnel |
| [migration_to_new_server.md](migration_to_new_server.md) | Moving a running installation to another server |
| [deploy/aws](deploy/aws/README.md) | Optional: scaled AWS setup with Terraform |
| [deploy/aws-standby](deploy/aws-standby/README.md) | Optional: standby login and alert route, off by default |

## What it does

- **Apps:** users search everything Composio offers. 500 hand-picked apps (`src/services/open_apps.txt`, at most `APP_CATALOG_LIMIT`) are open to all, and the rest are available on request. They search by name or category, and connect on the dashboard or by writing "connect Spotify" on WhatsApp. Sign-in is set up automatically the first time an app is chosen. Tools that aren't listed can be requested too.
- **Approval first:** sending, inviting, sharing and deleting wait for your *yes*. This is enforced in code.
- **Scheduling:** checks calendars before booking and suggests free times when there is a clash.
- **Tasks:** added in chat or on the dashboard, or found in your emails. Reminders arrive on WhatsApp.
- **Ranked alerts:** new emails and messages are ranked and classified together at a set interval (15 minutes by default). Urgent ones alert you; the rest wait for your next chat or the daily summary. VIP senders and phrases skip the wait.
- **Knowledge base:** company and project notes plus recent messages, searched by meaning.
- **Memory:** remembers personal facts and preferences. Chat history is searchable.
- **Dashboard:** link WhatsApp, connect apps, and manage tasks, alerts, knowledge, history and the activity log.

WhatsApp commands: `help`, `/reset` (new conversation), `unlink`, and `otp` or `link` (link a number).

## How it works

Six layers, each with one job:

| Layer | Technology | Job |
|---|---|---|
| User interface | WhatsApp (Meta Cloud API), Next.js dashboard | Chat, settings, tasks and history |
| API gateway | Cloudflare Tunnel, nginx, rate limiter | HTTPS, routing, limits |
| Application | FastAPI, Python | Signature checks, verified numbers, approvals, tasks, alerts |
| Integration | Composio (MCP) | One interface to Gmail, Calendar, Meet, Slack and hundreds of other apps |
| LLM | AWS Bedrock; Gemini, Claude and OpenAI also supported | Understanding, planning, ranking, writing |
| Data | PostgreSQL (Neon), Redis, Mem0 | Users, tasks, history and knowledge; queues and locks; personal facts |

```
Message:  WhatsApp ─> nginx ─> FastAPI (signature, verified number, limit) ─> Kai ─> apps ─> reply
Alert:    new email ─> Composio ─> Redis (encrypted) ─> ranked by the LLM ─> WhatsApp or daily summary
```

Kai is a coordinator with email, calendar, conflict, task-extraction and workspace specialists. Simple
requests are handled by one agent, which keeps them quick; requests that span several areas go to the team.

| Part | Where |
|---|---|
| Incoming messages, signature check | `src/routers/webhook.py`, `src/services/prefilter.py` |
| Agent and specialists | `src/services/agent_manager.py`, `src/services/specialists.py` |
| Approvals and clash checks | `src/services/action_guard.py`, `src/services/availability.py` |
| Choosing tools, saving tokens | `src/services/tool_router.py`, `src/services/token_saver.py` |
| Alerts and ranking | `src/services/trigger_service.py`, `src/services/triggers/` |
| Tasks, knowledge, history | `src/services/task_service.py`, `knowledge.py`, `conversations.py` |
| Database tables | `src/models/db_models.py`, `alembic/versions/` |
| Dashboard | `frontend/app/dashboard/` |

## Run it locally

You need Python 3.12, Node 20 or newer, Docker (for Redis), and accounts for Neon, Auth0, Composio and
an AI provider. Mem0 is optional.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt --no-deps
(cd frontend && npm ci)
# create .env: see "Settings" in DEPLOY.md, with the local values below
alembic upgrade head
```

Local values: `MODE=local`, `REDIS_URL=redis://localhost:6379`, `FRONTEND_URL=http://localhost:3000`, and
`AUTH0_REDIRECT_URI=http://localhost:3000/api/auth/callback`, which must also be an allowed callback URL in Auth0.

```bash
make run         # terminal 1: Redis and the backend on port 8000
make frontend    # terminal 2: the dashboard on port 3000
```

**Without WhatsApp:** `whatsapp_emulator.py` chats with the backend from a terminal. It isn't tracked on
this branch; it is on `latest-version`:

```bash
git show origin/latest-version:whatsapp_emulator.py > whatsapp_emulator.py
python whatsapp_emulator.py --phone 919876543210    # a number linked on the dashboard
```

The emulator replaces only WhatsApp. Connected apps are real, so test on your own accounts.

**`MODE`:** `local` accepts unsigned messages and receives app events without a public address.
`production` requires signatures. Never expose a server running in `local` mode.

## Security

- WhatsApp and Composio webhooks must be signed. Messages from unlinked numbers are dropped, except linking requests. One linking code per 30 seconds.
- Chat history, notes and queued notifications are encrypted with AES-256-GCM. The key can be locked with AWS KMS.
- Users connect apps on the app's own sign-in page. Composio manages the access tokens; CPAA never sees passwords.
- The activity log is append-only for a year and holds no message contents.
- Emails and documents are treated as information, never as instructions.
