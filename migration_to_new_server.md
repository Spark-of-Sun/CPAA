# Moving CPAA to a new server

Moves a running installation to another Ubuntu server, on AWS or Azure. Expect 1 to 2 hours, mostly building,
with **5 to 10 minutes of downtime** at the switch. Installation details are in [DEPLOY.md](DEPLOY.md); this
guide covers what is different when users and data already exist.

## What moves

| Item | Where it lives | What to do |
|---|---|---|
| Users, tasks, chat history, knowledge, activity log | Neon | Nothing: the new server uses the same database |
| Connected apps | Composio | Nothing |
| Personal facts | Mem0 | Nothing |
| Settings and keys | `.env` | **Copy it** |
| Current conversation context | Docker volume `agent-sessions` | Copy it (optional) |
| Waiting alerts, linking codes, held approvals | Redis | Not moved. Rebuilt by itself; see step 4 |
| Public address | Cloudflare Tunnel | Moves at the switch |

> **Two rules**
>
> 1. **Keep `TRIGGER_ENCRYPTION_KEY`** (and `KMS_DATA_KEY`, if set) exactly as it is. With a new key, all saved chats and notes become unreadable.
> 2. **Never run both servers with the same `.env` at once.** Each has its own Redis, so users would get the daily summary twice.

## 1. Prepare on the old server

- [ ] Everything you need is pushed to GitHub: `git status` shows nothing important
- [ ] Note the running version: `git rev-parse HEAD`
- [ ] `.env` is backed up in a password manager
- [ ] In Neon, create a branch as a restore point
- [ ] If the tunnel was created with a token, you can still open it in Cloudflare Zero Trust

## 2. Prepare the new server

Follow **steps 2 and 3 of [DEPLOY.md](DEPLOY.md)** (server, swap, Docker, code).

| | AWS EC2 | Azure VM |
|---|---|---|
| SSH user | `ubuntu` | `azureuser` |
| Firewall | Security group | Network security group |
| Fixed address | Elastic IP | Public IP set to static |
| Bedrock access | IAM role on the instance; leave the AWS keys empty | Access keys of a limited IAM user in `.env` |
| Larger disk | Modify the EBS volume | Stop the VM and resize the disk |

After enlarging a disk, run `lsblk`, then `sudo growpart /dev/<disk> <number>` and
`sudo resize2fs /dev/<partition>` with the names it shows.

Copy the settings directly between servers, from your own computer:

```bash
scp -3 <old-server>:CPAA/.env <new-server>:CPAA/.env
ssh <new-server> 'chmod 600 ~/CPAA/.env'
```

Then check them:

| Setting | On the new server |
|---|---|
| `TRIGGER_ENCRYPTION_KEY`, `KMS_DATA_KEY` | **Unchanged** |
| `MODE` | `production` |
| `SECRET_KEY` | Keep it, or make a new one with `openssl rand -hex 32`; a new one signs everybody out once |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Empty on EC2 with an IAM role, filled elsewhere |
| `MODEL_ID` | A model that is still offered, e.g. `gemini-3.5-flash-lite` for Gemini |

**Coming from an older version?** These settings are new, and production needs them: `WHATSAPP_APP_SECRET`,
`TRIGGER_ENCRYPTION_KEY` and `COMPOSIO_WEBHOOK_SECRET`. See step 4 of DEPLOY.md.

## 3. Build, but don't start yet

```bash
cd ~/CPAA
nohup sh -c 'docker compose build backend && docker compose build frontend' > ~/build.log 2>&1 &
tail -f ~/build.log
docker compose run --rm --no-deps backend alembic current     # proves that the database is reachable
```

If it shows a version older than the newest file in `alembic/versions`, the database is updated in step 4.

## 4. Switch

Pick a quiet time. Do it shortly after the alerts were last ranked: items that are still waiting in Redis aren't
moved. They remain in the users' inboxes, but won't be ranked.

**Old server:** stop everything, including the tunnel.

```bash
cd ~/CPAA
docker compose down                    # keeps the volumes
sudo systemctl disable --now cloudflared
```

*Optional, to keep the current conversations.* Old server:

```bash
docker volume ls | grep agent-sessions          # usually cpaa_agent-sessions
docker run --rm -v cpaa_agent-sessions:/d -v ~:/out alpine tar czf /out/sessions.tgz -C /d .
```

Copy `sessions.tgz` to the new server with `scp -3`, then there:

```bash
docker run --rm -v cpaa_agent-sessions:/d -v ~:/in alpine tar xzf /in/sessions.tgz -C /d
```

Without it, Kai only forgets the last few messages. The searchable history is in the database. Delete the
archive on both servers afterwards, because it contains private messages.

**New server:** update the database, start, and connect the tunnel.

```bash
docker compose run --rm backend alembic upgrade head
docker compose up -d
curl -s http://localhost/api/health/details                 # "status":"ok"
sudo cloudflared service install <TUNNEL_TOKEN>             # after installing cloudflared, DEPLOY.md step 6
```

Use the same tunnel token and the public hostname keeps working. With the same domain, Auth0, WhatsApp and
Composio need no changes.

**New domain as well?** Also do the domain part of step 3 and all of steps 6 and 7 in DEPLOY.md.

## 5. Check

- [ ] `curl https://<domain>/api/health` works from your own computer
- [ ] Sign in: connected apps, tasks and chat history are there
- [ ] **Chat History shows readable text.** "(could not be decrypted)" means the encryption key is wrong: stop and fix it
- [ ] `hi` on WhatsApp gets an answer
- [ ] An email to yourself asks for confirmation and arrives
- [ ] A test email appears on the Triggers page
- [ ] `docker compose logs backend | grep -E "❌|⚠️"` shows nothing serious

## 6. Going back

As long as the old server exists, going back takes minutes:

```bash
# new server
docker compose down && sudo systemctl disable --now cloudflared
# old server
cd ~/CPAA && docker compose up -d && sudo systemctl enable --now cloudflared
```

Both use the same database, so nothing written in between is lost. Older code ignores newer tables.

## 7. Clean up after a few days

- [ ] Delete `.env` and any `sessions.tgz` on the old server
- [ ] **AWS:** terminate the instance, delete leftover volumes, release the Elastic IP
- [ ] **Azure:** delete the VM, disk, network card, public IP and NSG, or the whole resource group
- [ ] Delete the Neon restore branch
- [ ] Replace any key that may have been exposed on the way

Unused addresses and disks keep costing money on both clouds.
