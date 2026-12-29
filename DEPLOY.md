# Deploying CPAA

Installs CPAA on one Ubuntu server with Docker. Works the same on AWS EC2 and Azure; differences are
marked. For the scaled AWS setup, see [deploy/aws](deploy/aws/README.md). To move a running
installation, start with [migration_to_new_server.md](migration_to_new_server.md).

Replace `cpaa.example.com` with your domain throughout. This project's own is `cpaa.ganpatikrsah.site`.

## 1. Accounts and keys

| Service | Needed for | What to collect |
|---|---|---|
| Neon | Database | Connection string |
| Auth0 | Login | Domain, client ID, client secret |
| Composio | Apps and alerts | API key. Auth config IDs are optional |
| Meta for Developers | WhatsApp | Access token, phone number ID, **app secret** |
| Bedrock or Gemini | AI model | AWS access or a Gemini API key |
| Mem0 | Remembering personal facts (optional) | API key |
| Cloudflare | Public address | The domain on Cloudflare |

Never paste keys into chats, tickets or Git.

## 2. Server

Ubuntu 22.04 or 24.04, x86_64, 30 GB disk, **4 GB RAM** (AWS t3.medium, Azure B2s). 2 GB works with swap,
but builds are slow. Add about 3 GB if you want the ELK logs on the same server.

- **AWS:** 30 GiB gp3 volume, an Elastic IP, and a security group that allows only SSH (22) from your IP.
- **Azure:** SSH key login, static public IP, and an NSG that allows only SSH (22) from your IP.

Ports 80 and 443 stay closed: the Cloudflare Tunnel connects outwards.

Swap (4 GB for a 2 GB server, 2 GB otherwise; run once):

```bash
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Docker, with log rotation:

```bash
sudo apt update && sudo apt upgrade -y
curl -fsSL https://get.docker.com | sh
sudo tee /etc/docker/daemon.json <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
EOF
sudo systemctl restart docker
sudo usermod -aG docker $USER      # then log out completely and back in
```

## 3. Code

```bash
git clone -b deployment --single-branch https://github.com/Spark-of-Sun/CPAA.git ~/CPAA
cd ~/CPAA
```

GitHub asks for your username and a personal access token, not your password.

**Another domain?** Set it as shown in [DEPLOY_DOMAIN.md, step 2](DEPLOY_DOMAIN.md#2-tell-cpaa-its-address).

## 4. Settings

`.env` holds every setting and is never committed. Create it:

```bash
cat > .env <<'EOF'
MODE=production
SECRET_KEY=
DATABASE_URL=
TRIGGER_ENCRYPTION_KEY=

AUTH0_DOMAIN=
AUTH0_CLIENT_ID=
AUTH0_CLIENT_SECRET=
AUTH0_REDIRECT_URI=https://cpaa.example.com/api/auth/callback

WHATSAPP_VERIFY_TOKEN=
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_DISPLAY_NUMBER=
WHATSAPP_APP_SECRET=

COMPOSIO_API_KEY=
COMPOSIO_WEBHOOK_SECRET=
COMPOSIO_AUTH_GMAIL=
COMPOSIO_AUTH_GCAL=
COMPOSIO_AUTH_GMEET=
COMPOSIO_AUTH_SLACK=

MODEL_PROVIDER=bedrock
MODEL_ID=apac.amazon.nova-pro-v1:0
AWS_REGION=ap-south-1
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
GEMINI_API_KEY=
MEM0_API_KEY=
EOF
chmod 600 .env
```

Fill it with `nano .env`, or with this helper, which hides what you type and replaces the old line:

```bash
setenv() { local v; read -rs -p "$1: " v; echo; sed -i "/^$1=/d" .env; printf '%s=%s\n' "$1" "$v" >> .env; }
setenv DATABASE_URL
```

| Setting | Value |
|---|---|
| `SECRET_KEY` | `openssl rand -hex 32`. In production the app doesn't start with the built-in default. |
| `DATABASE_URL` | `postgresql+asyncpg://user:password@host/db?ssl=require`. Remove `channel_binding` and use `ssl=`, not `sslmode=`. |
| `TRIGGER_ENCRYPTION_KEY` | `openssl rand -base64 32 \| tr '+/' '-_'`. **Back it up:** without it, saved chats, notes and alerts can't be read. |
| `AUTH0_DOMAIN` | Host name only, without `https://` |
| `WHATSAPP_VERIFY_TOKEN` | Any random text; the same value goes into the Meta console |
| `WHATSAPP_APP_SECRET` | Meta console, App settings, Basic. Without it, incoming messages are rejected. |
| `COMPOSIO_WEBHOOK_SECRET` | From step 7. Without it, alerts are rejected. |
| `COMPOSIO_AUTH_<APP>` | Optional. Leave it empty and sign-in is set up automatically when a user first connects the app. Fill in an auth config ID to use your own sign-in setup. Apps for which Composio has no ready sign-in need one: create it in the Composio dashboard and they become available. |

**AI model**

- **Bedrock on AWS:** enable the model in the Bedrock console, attach an IAM role to the server that allows `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream`, and leave both `AWS_…KEY` values empty.
- **Bedrock elsewhere:** use the access keys of an IAM user that has only those permissions.
- **Gemini:** `MODEL_PROVIDER=google` and `GEMINI_API_KEY`. The most reliable free model answers first; if it is overloaded or out of quota, up to six others take over. `MODEL_ID` isn't used.

`GEMINI_API_KEY` also powers alert ranking and knowledge search. Without it, ranking uses the Bedrock fallback
and search uses Bedrock Titan, so those models need to be enabled too.

**Optional settings**

| Setting | Default | Meaning |
|---|---|---|
| `TRIGGER_FALLBACK_MODEL` | empty | Alerts are always rated on Google's free tier (needs `GEMINI_API_KEY`), whatever the chat uses. This Bedrock model steps in only when no Gemini model can answer. Empty: the chat's own model if that is on Bedrock, otherwise none. `off`: never |
| `GEMINI_CHAT_MODELS` | seven free models | Gemini models for the chat, in the order they are tried, separated by commas (at most 7) |
| `TRIGGER_GEMINI_MODELS` | seven free models | Gemini models that rank alerts, in the order they are tried, separated by commas (at most 7) |
| `TRIGGER_BATCH_MINUTES` | 15 | How often waiting emails and messages are ranked |
| `AGENT_MODE` | auto | `auto` or `single` (one agent with the tools of every connected app), or `multi` (a coordinator with specialist agents) |
| `RATE_LIMIT_PER_MINUTE` | 100 | Dashboard and API requests per user |
| `WHATSAPP_RATE_LIMIT_PER_MINUTE` | 30 | Messages per phone number |
| `KAI_MAX_TOOLS`, `KAI_MAX_TOOL_TOKENS`, `KAI_RESULT_CHARS` | 30, 6000, 24000 | Limits on what each model call contains. Too low, and Kai misses details |
| `EMBEDDING_PROVIDER` | auto | Knowledge search: `gemini`, `bedrock` or `off` |
| `AUDIT_RETENTION_DAYS`, `CONVERSATION_RETENTION_DAYS` | 365 | How long records are kept; the activity log never less than a year |
| `KMS_DATA_KEY` | empty | Lock the encryption key with AWS KMS: `python -m src.services.triggers.crypto new-kms-key <key alias>` |
| `GRAFANA_PASSWORD` | empty | Set it before starting monitoring |

Check the file without showing values. The second command must print nothing, because the last duplicate wins:

```bash
awk -F= '/^[A-Z]/ {print $1, (length($0) > length($1)+1 ? "set" : "EMPTY")}' .env
cut -d= -f1 .env | grep -E '^[A-Z]' | sort | uniq -d
```

## 5. Build and start

Build in the background, so a dropped connection doesn't stop it. Allow 10 to 20 minutes on 4 GB.

```bash
nohup sh -c 'docker compose build backend && docker compose build frontend' > ~/build.log 2>&1 &
tail -f ~/build.log        # Ctrl+C only stops watching
```

Update the database, then start. The backend needs its tables, so keep this order:

```bash
docker compose run --rm backend alembic upgrade head
docker compose up -d
docker compose ps                            # all running, backend healthy
curl -s http://localhost/api/health/details  # "status":"ok"
```

### Database on the server (optional, faster)

Neon is reached over the internet, and every request waits for it. `localdb.sh` runs PostgreSQL next to the backend instead and keeps a copy on Neon.

```bash
./localdb.sh setup     # copies everything, compares every table, switches. Kai is away for a minute or two
./localdb.sh status    # what is in use, and the last updates of Neon
./localdb.sh sync      # update Neon now
./localdb.sh undo      # update Neon, then go back to using Neon
```

- Neon is updated every 30 minutes if something changed (`SYNC_MINUTES`), all or nothing. If the server's disk is lost, up to 30 minutes of data are lost with it.
- The copy goes into its own Neon database, `cpaa_backup` (`NEON_BACKUP_DB`). The original is not changed. Anything else that uses the original, such as a development computer, no longer shares data with the server.
- One file a day is kept for 7 days in the `db-backups` volume.
- If setup fails, the site goes back to Neon by itself. The settings from before are in `.env.before-localdb`.
- `docker compose down -v` deletes the database on the server. Leave out `-v`.

## 6. Public address

Follow [DEPLOY_DOMAIN.md](DEPLOY_DOMAIN.md), steps 1 to 6. It connects your domain through a Cloudflare Tunnel, with
HTTPS and without opening any port. Then check from your own computer:

```bash
curl https://cpaa.example.com/api/health
```

## 7. Connect the services

**Auth0** (Regular Web Application)

- Allowed callback URL: `https://cpaa.example.com/api/auth/callback`
- Allowed logout URL and web origin: `https://cpaa.example.com`

**WhatsApp** (Meta console, WhatsApp, Configuration)

- Callback URL: `https://cpaa.example.com/api/webhook`
- Verify token: your `WHATSAPP_VERIFY_TOKEN`
- Subscribe to **messages**. Until the app is live, add each test number to the allowed list.

**Composio alerts.** Register the address. This prints the signing secret, so run it privately:

```bash
docker compose exec backend python -c "
import os; from composio import Composio
r = Composio(api_key=os.environ['COMPOSIO_API_KEY']).triggers.set_webhook_subscription(
    webhook_url='https://cpaa.example.com/api/webhook/composio')
print(r.get('secret') or 'Copy the secret from the Composio dashboard')"
setenv COMPOSIO_WEBHOOK_SECRET
docker compose up -d --force-recreate backend
```

There is one alert address per Composio project. Registering a new one replaces the old one.

## 8. Check that it works

1. Open the site and sign in.
2. **WhatsApp** page: link your number.
3. Send `hi` on WhatsApp. An unlinked number gets no answer; that is intended.
4. **Integrations**: connect Gmail and Calendar.
5. Ask for your latest email. Then send an email to yourself: it must ask for confirmation first.
6. **Alerts**: answer the questions and turn on Gmail. A test email appears under recent items, and an urgent one alerts you after the next ranking.
7. Say "remind me to stretch in 5 minutes".

## 9. Updating

```bash
cd ~/CPAA && ./update.sh
```

The site stays up. It pulls the latest commit, builds, updates the database, starts the new version next to the old
one, moves visitors over once it answers, and lets the old one finish its replies. It ends with `OK`. Your `.env` and
domain settings are kept. If a step fails, the old version keeps running.

Two copies need about 600 MB of free memory for a moment. With less, that part restarts the usual way and is away for a
short time; the script says so. Database changes must work with the old version too, because both run for a moment.

**To go back:** `git checkout <previous commit>`, rebuild, and start. New tables can stay; older code ignores them.

## 10. Daily operation

```bash
docker compose ps
docker compose logs -f --tail=50 backend
docker compose logs --tail=500 backend | grep -E "ERROR|WARNING"
docker compose exec backend tail -f logs/triggers.log
docker stats --no-stream; free -h; df -h /
```

| Changed | Do |
|---|---|
| `.env` | `./update.sh` (a plain restart doesn't reload it) |
| Code, `docker/nginx.conf` or a `NEXT_PUBLIC_…` value | `./update.sh` |

**Monitoring:** set `GRAFANA_PASSWORD`, then `docker compose --profile monitoring up -d`. Reply times, tokens,
tool calls, alerts and uptime are in Grafana.

**Logs in Kibana:** `docker compose --profile logging up -d`.

Both are reachable only from the server itself. Open them through SSH, then visit `localhost:3001` (Grafana)
or `localhost:5601` (Kibana):

```bash
ssh -L 3001:localhost:3001 -L 5601:localhost:5601 <user>@<server>
```

**Backups:** the data lives in Neon, which keeps restore points for a limited time depending on your plan. Store
`.env` in a password manager; `TRIGGER_ENCRYPTION_KEY` can't be recreated.

**Disk space:** `docker image prune -f && docker builder prune -af`

## 11. Problems

| What you see | Cause and fix |
|---|---|
| Backend stops with "Set SECRET_KEY" | `SECRET_KEY` is empty or still the default |
| WhatsApp messages answered with 503 | `WHATSAPP_APP_SECRET` is missing |
| WhatsApp messages answered with 401 | `WHATSAPP_APP_SECRET` belongs to another Meta app |
| No reply, log says "unverified number" | The number isn't linked. Send `otp`, or link it on the dashboard |
| No alerts, `triggers.log` says "rejected webhook" | `COMPOSIO_WEBHOOK_SECRET` is wrong. Repeat the Composio part of step 7 |
| "Triggers disabled" | `TRIGGER_ENCRYPTION_KEY` or `COMPOSIO_API_KEY` is missing |
| An app shows "Request" instead of "Connect" | It isn't one of the 500 most used, or Composio has no ready sign-in for it. List requests with `docker compose run --rm backend python -m src.services.integration_requests list`, and open one to everyone with `set <id> added`. If it has no ready sign-in, create an auth config in the Composio dashboard instead |
| `relation "action_items" does not exist` | Run `alembic upgrade head` |
| `Could not parse SQLAlchemy URL` | Empty or duplicate `DATABASE_URL`; the last line wins |
| Bedrock access denied | Model not enabled in that region, or the IAM permission is missing |
| Model "no longer available" (404) | Change `MODEL_ID` |
| Login loop or redirect error | Auth0 URLs don't match the domain exactly |
| Anything about the address, certificate or tunnel | See [DEPLOY_DOMAIN.md, step 10](DEPLOY_DOMAIN.md#10-problems) |
| Build `Killed` | Not enough memory: add swap or use a larger server while building |
| `permission denied … docker.sock` | Log out completely and back in |
| Changed `FRONTEND_URL` has no effect | `docker-compose.yml` overrides it |

## 12. Security checklist

- [ ] `MODE=production`
- [ ] `.env` is `chmod 600` and backed up somewhere safe
- [ ] Only SSH is open, and only from your IP
- [ ] `ss -ltn` shows ports 80 and 6379 on `127.0.0.1` only
- [ ] Any key that was ever shared has been replaced
- [ ] `sudo apt install -y fail2ban unattended-upgrades`
