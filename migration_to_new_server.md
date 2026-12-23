# When Migrating to a New Server (CPAA) - AWS or Azure
 
Runbook for moving CPAA to a fresh Ubuntu VM on **AWS EC2** or **Azure**. It was proven on an Azure VM, and the site went live at **https://cpaa.ganpatikrsah.site**. Steps that differ between the clouds are marked **AWS** and **Azure**. Everything else is identical.
 
**Stack:** FastAPI backend, Next.js frontend, nginx gateway, Redis (local container), Neon Postgres (external), Auth0, Gemini, Mem0, Composio. Traffic reaches the server through a **Cloudflare Tunnel**, so no inbound ports 80/443 are needed on either cloud.
 
## Quick difference table
 
| Topic | AWS EC2 | Azure VM |
|---|---|---|
| Default SSH user | `ubuntu` | `azureuser` (or whatever you set) |
| Firewall | Security Group | Network Security Group (NSG) |
| Fixed public IP | Elastic IP | Public IP set to Static |
| Grow the disk | Modify EBS volume, then `growpart` and `resize2fs` | Resize the managed disk, then `growpart` and `resize2fs` |
| Change size | Stop, Actions → Instance settings → Change instance type, Start | Stop, Size → pick size, Start |
| Bedrock access | IAM role on the instance (no keys needed) | No IAM role, so `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` in `.env` |
| Billing trap | Unassociated Elastic IPs are billed | Unused public IPs and disks are billed |
| Suggested size | t3.small minimum, t3.medium safer | B2s minimum (4 GiB), B2ms safer |
 
The rest of this guide writes `<USER>` for `ubuntu` or `azureuser`.
 
---
 
## 0. Before you touch the new server
 
- [ ] Have these ready: Neon connection string, Auth0 domain / client ID / client secret, Gemini API key, Mem0 key, Composio key (and WhatsApp values if used).
- [ ] Everything you want to keep is **pushed to GitHub** (`deployment` branch). Uncommitted edits on the old VM are lost when it is deleted.
- [ ] Never paste secrets into chats or commit `.env`. Rotate any secret that has been exposed (Neon password, `SECRET_KEY`).
- [ ] If the old server is still reachable, copy anything not in git (for example custom nginx edits, session files if `AGENT_SESSION_TYPE=file`).
 
---
 
## 1. Create the VM
 
Common settings: Ubuntu 22.04 or 24.04, **x86_64**, 30 GB disk or more, and **4 GiB RAM or more recommended**. Pick a region near your users, your Neon database and your AI provider.
 
**AWS**
1. EC2 → Launch instance → Ubuntu Server LTS (x86_64) → t3.small or t3.medium.
2. Create or select a key pair. Save the `.pem` file safely.
3. Storage: change the root volume from 8 GiB to **30 GiB gp3**.
4. Security Group: allow **SSH (22) from My IP** only.
5. Allocate an **Elastic IP** and associate it with the instance, so the address survives stop/start.
 
**Azure**
1. Virtual machines → Create → Ubuntu LTS (x86_64) → B2s or larger.
2. Authentication: SSH public key, user `azureuser`. Download the `.pem`.
3. OS disk: 30 GB or more.
4. Networking: NSG allows **SSH (22) from your IP** only.
5. After creation: Public IP → Configuration → **Static**.
 
With a Cloudflare Tunnel you do **not** need to open ports 80 or 443 on either cloud.
 
Keep the key in `~/.ssh/` with `chmod 400`, and add a laptop entry in `~/.ssh/config` (one `Host` block per server, because the first match wins):
 
```
Host cpaa-vm
    HostName <VM_PUBLIC_IP>
    User <USER>
    IdentityFile ~/.ssh/<your-key>.pem
    ServerAliveInterval 60
    ServerAliveCountMax 10
```
 
Test with `ssh cpaa-vm`.
 
---
 
## 2. Check the server
 
```bash
nproc; free -h; df -h /; lsb_release -d; uname -m
```
 
`uname -m` must print `x86_64` to use the amd64 cloudflared package. If it prints `aarch64` (AWS Graviton or Azure Ampere), use `arm64` packages instead.
 
If `df -h /` shows less than about 20 GB, grow the disk now:
 
- **AWS:** EC2 → Volumes → Modify volume → new size.
- **Azure:** stop the VM, Disks → select the OS disk → Size + performance → new size → start.
 
Then on the VM:
 
```bash
lsblk
sudo apt install -y cloud-guest-utils
sudo growpart /dev/<disk> <partition-number>   # for example /dev/nvme0n1 1 or /dev/sda 1
sudo resize2fs /dev/<root-partition>           # for example /dev/nvme0n1p1 or /dev/sda1
df -h /
```
 
Use the device names that `lsblk` shows. On Azure, the root filesystem is often already grown on first boot, so check `df -h /` first.
 
---
 
## 3. Swap (needed on small-RAM servers)
 
Use 4 GB if RAM is 2 GB or less, 2 GB if it is 4 GB.
 
```bash
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=20' | sudo tee -a /etc/sysctl.conf
sudo sysctl -p
free -h
```
 
Run the `fstab` line only once. If `fallocate` reports holes, use `sudo dd if=/dev/zero of=/swapfile bs=1M count=4096` instead.
 
---
 
## 4. Install Docker
 
```bash
sudo apt update && sudo apt upgrade -y
curl -fsSL https://get.docker.com | sh
```
 
**Do not press Ctrl+C** while it looks frozen. `needrestart` can take a minute or two.
 
Log rotation, so logs never fill the disk:
 
```bash
sudo tee /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
EOF
sudo systemctl restart docker
sudo usermod -aG docker $USER
```
 
**Log out and SSH back in** (type `exit` until the connection closes). `newgrp docker` only fixes one shell, and if you use VS Code Remote-SSH, run *Remote-SSH: Kill VS Code Server on Host* before reconnecting. Then:
 
```bash
docker run --rm hello-world
docker image prune -af
```
 
---
 
## 5. Clone the repo (deployment branch only)
 
```bash
cd ~
git clone -b deployment --single-branch https://github.com/Spark-of-Sun/CPAA.git CPAA
cd CPAA
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```
 
- HTTPS pushes ask for your username and a GitHub **token** (not your password).
- Alternatively use an SSH deploy key: `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""`, add the `.pub` under repo → Settings → Deploy keys (tick write access if you will push), then clone with `git@github.com:Spark-of-Sun/CPAA.git`.
 
---
 
## 6. Create `.env` (one value at a time)
 
```bash
cp .env.production.example .env
chmod 600 .env
grep -n "^\.env" .gitignore || echo ".env" >> .gitignore
```
 
Helper that reads values without echoing them or saving them in shell history:
 
```bash
setenv() {
  local key="$1" val
  read -rs -p "$key: " val; echo
  sed -i "/^${key}=/d" .env
  printf '%s=%s\n' "$key" "$val" >> .env
}
```
 
| Variable | Value |
|---|---|
| `SECRET_KEY` | `sed -i "s/^SECRET_KEY=.*/SECRET_KEY=$(openssl rand -hex 32)/" .env` (fresh on every new server) |
| `FRONTEND_URL` | `https://cpaa.ganpatikrsah.site` |
| `REDIS_URL` | `redis://redis:6379` (container name, only resolves inside Docker) |
| `DATABASE_URL` | Neon string as `postgresql+asyncpg://...?ssl=require` (no `sslmode=`, no `channel_binding`) |
| `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID`, `AUTH0_CLIENT_SECRET` | From the Auth0 app settings (domain is the hostname only, no `https://`) |
| `AUTH0_REDIRECT_URI`, `AUTH0_REDIRECT_URL` | `https://cpaa.ganpatikrsah.site/api/auth/callback` |
| `GEMINI_API_KEY`, `MEM0_API_KEY`, `COMPOSIO_API_KEY` | Your keys |
| `WHATSAPP_*` | Skipped in the last deploy. If the backend crashes on them, set each to `disabled` |
 
### AI model: choose by cloud
 
**Gemini (works on both clouds, simplest):**
 
```bash
sed -i 's/^MODEL_PROVIDER=.*/MODEL_PROVIDER=google/' .env
sed -i 's/^MODEL_ID=.*/MODEL_ID=gemini-2.5-flash/' .env
setenv GEMINI_API_KEY
```
 
**Bedrock on AWS (no keys needed):**
1. Enable Nova model access in the Bedrock console in the same region as `AWS_REGION`.
2. Create an IAM role with `bedrock:InvokeModel` and attach it to the EC2 instance.
3. Set `MODEL_PROVIDER=bedrock`, `MODEL_ID=apac.amazon.nova-pro-v1:0` (or `amazon.nova-pro-v1:0` in US regions), `AWS_REGION=ap-south-1`, and **leave `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` empty**.
 
**Bedrock on Azure:** there is no IAM role, so you must put an IAM user's `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in `.env`, and the Azure VM then calls AWS over the internet. Prefer Gemini here unless you need Bedrock.
 
If `AGENT_SESSION_TYPE=s3`, the S3 bucket needs the same AWS credentials. With `file` sessions, history lives on the server disk and is lost when the server is replaced.
 
### Check the file before you build
 
```bash
# Variable names only, never values
awk -F= '/^[A-Za-z_]/ {v=substr($0,index($0,"=")+1); print $1 (length(v)>0 ? "  [set]" : "  [empty]")}' .env
 
# Duplicate keys. The LAST line wins, so an empty duplicate silently breaks the app.
cut -d= -f1 .env | grep -E '^[A-Za-z_]' | sort | uniq -d
```
 
**Gotcha that cost time:** a second, empty `DATABASE_URL=` line overrode the real one and caused `Could not parse SQLAlchemy URL`. Remove duplicates with `sed -i -E '/^DATABASE_URL=(""|'"''"')?$/d' .env`.
 
Quoted values (`KEY="value"`) are fine for Docker Compose and python-dotenv. Comment lines must start with `#`.
 
### Test the database before Docker
 
Needs the `.venv` from step 7.
 
```bash
source .venv/bin/activate
python - <<'EOF'
import asyncio, asyncpg
line = next(l for l in open('.env') if l.startswith('DATABASE_URL='))
url = line.split('=', 1)[1].strip().strip('"').strip("'")
url = url.replace('postgresql+asyncpg://', 'postgresql://').replace('ssl=require', 'sslmode=require')
async def main():
    c = await asyncpg.connect(url)
    print("DB OK:", await c.fetchval("select 1"))
    await c.close()
asyncio.run(main())
EOF
```
 
If you reuse the same Neon database, migrations are already applied. Neon should be in a region close to the new server, for example `ap-south-1` Mumbai for AWS Mumbai or Azure Central India.
 
---
 
## 7. (Optional) Local dev environment for editing
 
Only needed to run or lint code on the server. Production runs in Docker.
 
```bash
# Python 3.12 (Ubuntu 22.04 only ships 3.10, so use deadsnakes; 24.04 can use apt directly)
sudo apt install -y software-properties-common
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3.12-dev build-essential
 
cd ~/CPAA
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install --no-cache-dir -r requirements.txt --no-deps   # same as the Dockerfile
pip check
 
# Node 20 (matches node:20-alpine)
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
cd frontend && NODE_OPTIONS=--max-old-space-size=512 npm ci
```
 
Do not change what `python3` points to. Always type `python3.12`.
 
---
 
## 8. Redis (local container)
 
The `redis` service in `docker-compose.yml`:
 
- image `redis:7-alpine`, on the `cpaa-network` network
- `--maxmemory 64mb --maxmemory-policy allkeys-lru --appendonly no --save ""`
- bound to localhost only: `ports: ["127.0.0.1:6379:6379"]`
- backend has `depends_on: redis: condition: service_healthy`
 
Remove the obsolete `version:` line to silence the warning. Verify:
 
```bash
docker compose up -d redis
docker compose exec redis redis-cli ping      # PONG
ss -ltn | grep 6379                           # must show 127.0.0.1, never 0.0.0.0
```
 
---
 
## 9. Frontend Dockerfile settings
 
`NEXT_PUBLIC_*` values are baked in at build time. In the **builder** stage, above `RUN npm run build`:
 
```dockerfile
ARG NEXT_PUBLIC_API_URL=/api
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ENV NODE_OPTIONS="--max-old-space-size=1536"   # use 768 on a VM under 1 GiB RAM
```
 
---
 
## 10. Build and start
 
Run the build in the background so a dropped SSH session does not kill it:
 
```bash
cd ~/CPAA
docker compose config --quiet && echo "compose OK"
nohup sh -c 'docker compose build backend && docker compose build frontend' > ~/build.log 2>&1 &
tail -f ~/build.log          # Ctrl+C stops tail only
```
 
Expect 10-20 minutes on 4 GiB RAM and 30-60 on under 1 GiB. A temporary second swapfile helps on small VMs:
 
```bash
sudo fallocate -l 4G /swapfile2 && sudo chmod 600 /swapfile2 && sudo mkswap /swapfile2 && sudo swapon /swapfile2
```
 
When finished:
 
```bash
grep -nE "ERROR|Killed|heap out of memory" ~/build.log
docker images
```
 
If you see `Killed`, resize the VM for the build (see the table at the top), build, then size back down.
 
Start the stack and migrate:
 
```bash
docker compose up -d
docker compose ps                                   # redis, backend, frontend, gateway
docker compose exec -T backend alembic upgrade head
curl -i http://localhost/api/health
curl -I http://localhost/
```
 
Clean up:
 
```bash
sudo swapoff /swapfile2 && sudo rm /swapfile2   # if you added it
docker builder prune -af
df -h /
```
 
---
 
## 11. nginx exposure
 
nginx publishes `127.0.0.1:80->80`, reachable only from the VM itself. The tunnel connects locally, so nothing on port 80 is exposed to the internet. Make sure `docker/nginx.conf` has `server_name cpaa.ganpatikrsah.site`.
 
---
 
## 12. Cloudflare Tunnel (puts it on the domain; same on both clouds)
 
1. Cloudflare **DNS**: delete the old `cpaa` A record (it points to the old server). Otherwise the tunnel hostname conflicts.
2. **Zero Trust → Networks → Tunnels → Create tunnel → Cloudflared**, name it `cpaa`.
3. On the VM:
 
```bash
curl -L -o cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
sudo dpkg -i cloudflared.deb
sudo cloudflared service install <TOKEN_FROM_DASHBOARD>   # the token is a secret
systemctl status cloudflared --no-pager                   # active (running)
```
 
On ARM servers, download `cloudflared-linux-arm64.deb` instead.
 
4. Public hostname: subdomain `cpaa`, domain `ganpatikrsah.site`, service **HTTP**, URL `localhost:80`.
5. Test from your laptop: `curl -i https://cpaa.ganpatikrsah.site/api/health`
 
**Migrating an existing tunnel:** a tunnel token can run on only one server at a time in practice for this setup. When you move, either create a new tunnel for the new server, or stop and uninstall cloudflared on the old one (`sudo cloudflared service uninstall`) before using the token on the new one.
 
**Fallback if you do not want a tunnel:**
- Change nginx's port mapping in `docker-compose.yml` to `"80:80"`.
- Open port 80 in the Security Group (AWS) or NSG (Azure).
- Add a proxied A record `cpaa` → the server's static IP, and set Cloudflare SSL/TLS mode to **Flexible**.
- This leaves the server IP public and sends Cloudflare-to-server traffic unencrypted. For Full (strict), add a Cloudflare Origin Certificate and a port 443 listener in nginx.
 
---
 
## 13. Auth0 dashboard
 
Application settings (Regular Web Application):
 
- Allowed Callback URLs: `https://cpaa.ganpatikrsah.site/api/auth/callback`
- Allowed Logout URLs: `https://cpaa.ganpatikrsah.site`
- Allowed Web Origins: `https://cpaa.ganpatikrsah.site`
 
Then test login in the browser. The domain stays the same across migrations, so these usually need no change.
 
---
 
## 14. Day-to-day commands
 
```bash
cd ~/CPAA
docker compose ps
docker compose logs -f --tail=50 -t backend        # live logs
docker compose logs -f --tail=0 -t frontend nginx
docker compose logs --tail=300 backend | grep -iE "error|exception|traceback"
docker stats --no-stream
free -h && df -h /
```
 
**Changed `.env`?** No rebuild needed. A plain `restart` does **not** reload `.env`, so recreate:
 
```bash
docker compose up -d --force-recreate backend
```
 
**Changed code or a Dockerfile?**
 
```bash
docker compose build backend      # or frontend
docker compose up -d
```
 
**Changed a `NEXT_PUBLIC_*` value?** Rebuild the frontend image, then `docker compose up -d frontend`.
 
**Disk cleanup:**
 
```bash
docker image prune -f
docker builder prune -af
```
 
---
 
## 15. Gotchas learned the hard way
 
| Problem | Cause and fix |
|---|---|
| `permission denied ... docker.sock` | Group change not applied. Fully log out and back in. |
| `E: Unable to locate package python3.12` | Ubuntu 22.04 lacks it. Use the deadsnakes PPA. |
| `Could not parse SQLAlchemy URL` | Duplicate or empty `DATABASE_URL` line. The last one wins. |
| `Could not resolve hostname` in VS Code or SSH | Duplicate or broken `Host` block in `~/.ssh/config`. Keep one entry per host. |
| `Permission denied (publickey)` | Wrong user (`ubuntu` on AWS, `azureuser` on Azure) or wrong key. |
| SSH connection timed out | Security Group / NSG lacks port 22 from your current IP. |
| `FRONTEND_URL` change ignored | It is hardcoded in the `environment:` block of `docker-compose.yml` and overrides `.env`. |
| Redis hostname not found when running `python3 run.py` | `redis` only resolves inside Docker. Use `REDIS_URL=redis://localhost:6379 python3 run.py`. |
| Next.js build `Killed` | Not enough RAM. Add swap, lower `max-old-space-size`, or resize the VM. |
| Bedrock access denied on Azure | No IAM role exists there. Use access keys, or switch to Gemini. |
| `deploy.sh` not found | It is not on the `deployment` branch. Use the manual steps above. |
| `.github/workflows` is empty | There is no CI. Images are built on the server. |
| Cloudflare 502 / 1033 | Tunnel not connected, or the hostname URL is not `localhost:80`. |
| Login loop or redirect errors | Auth0 URL mismatch. |
 
---
 
## 16. Security and cleanup checklist
 
- [ ] Rotate the Neon password and any secret that was pasted anywhere.
- [ ] Generate a new `SECRET_KEY` on every new server.
- [ ] `.env` is `chmod 600` and git-ignored.
- [ ] Redis bound to `127.0.0.1` only.
- [ ] Security Group / NSG allows only SSH (from your IP). Remove any 80/443 rules once the tunnel works.
- [ ] Uninstall the tunnel service on the old server, then delete its resources:
  - **AWS:** terminate the instance, delete leftover EBS volumes, and **release the Elastic IP** (unassociated ones are billed).
  - **Azure:** delete the VM, its OS disk, NIC, public IP, and NSG (or delete the whole resource group).
- [ ] Optional hardening: `sudo apt install -y fail2ban unattended-upgrades`.
 
---
 
## 17. Final verification
 
```bash
docker compose ps                                  # all healthy
curl -i https://cpaa.ganpatikrsah.site/api/health  # 200
```
 
Open https://cpaa.ganpatikrsah.site and log in through Auth0.
 