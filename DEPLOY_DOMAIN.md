# Putting CPAA on a domain with Cloudflare Tunnel

The complete way from a domain name to a working `https://cpaa.example.com`. The server itself is set up with
[DEPLOY.md](DEPLOY.md); this guide covers everything that involves the domain.

Replace `cpaa.example.com` with your address. This project's own is `cpaa.ganpatikrsah.site`.

```
Browser, WhatsApp, Composio
        │  HTTPS
        v
Cloudflare  (certificate, DNS, protection)
        ^
        │  encrypted tunnel, opened from the server
        │
cloudflared ──> nginx on 127.0.0.1:80 ──┬──> /api/…  backend
                                        └──> /…      dashboard
```

**Why a tunnel:** the server opens the connection to Cloudflare, so no web port is open to the internet, the
server's address stays hidden, and there are no certificates to install or renew.

## What you need

- [ ] A domain you own
- [ ] A free Cloudflare account
- [ ] A server with Docker, with the code in `~/CPAA` and `.env` filled in ([DEPLOY.md](DEPLOY.md), steps 1 to 4)
- [ ] Access to your Auth0, Meta and Composio dashboards

The server must be able to connect **out** on port 7844 (TCP and UDP). AWS and Azure allow this by default.

## 1. Add the domain to Cloudflare

Skip this if the domain is already active there.

1. Cloudflare dashboard: add your domain (`example.com`, without `cpaa.`) and choose the Free plan.
2. Check the DNS records it found. Make sure records for existing websites and **email (MX)** are in the list.
3. Cloudflare shows two nameservers. At the company where you bought the domain, replace the current nameservers with these two.
4. If DNSSEC is on at that company, turn it off before the change.
5. Wait until Cloudflare shows the domain as **Active**. This takes minutes to a day. To check:

   ```bash
   dig +short NS example.com      # must show the two Cloudflare names
   ```

## 2. Tell CPAA its address

On the server:

```bash
cd ~/CPAA
DOMAIN=cpaa.example.com

sed -i "s#FRONTEND_URL=https://.*#FRONTEND_URL=https://$DOMAIN#" docker-compose.yml
sed -i "s#server_name .*;#server_name $DOMAIN localhost _;#" docker/nginx.conf
sed -i "s#^AUTH0_REDIRECT_URI=.*#AUTH0_REDIRECT_URI=https://$DOMAIN/api/auth/callback#" .env

grep -n "FRONTEND_URL" docker-compose.yml; grep -n "server_name" docker/nginx.conf; grep -n "^AUTH0_REDIRECT_URI" .env
```

All three lines must show your domain. If the last command prints nothing, add the line to `.env`.

## 3. Start CPAA and check it locally

```bash
docker compose build backend && docker compose build frontend
docker compose run --rm backend alembic upgrade head
docker compose up -d
docker compose ps

curl -s http://localhost/api/health             # {"status":"healthy",...}
curl -s -o /dev/null -w '%{http_code}\n' http://localhost/      # 200
```

Don't continue until both work. The tunnel can only show what already works here.

## 4. Create the tunnel

1. Cloudflare dashboard: **Networking**, **Tunnels**, **Create a tunnel**. Name it `cpaa`. Menu names change from time to time; older guides say *Zero Trust, Networks, Tunnels*.
2. Choose Debian or Ubuntu and your processor type (`uname -m`: `x86_64` is 64-bit Intel/AMD, `aarch64` is ARM).
3. Run the commands Cloudflare shows on the server. They install `cloudflared` and end with a line like this:

   ```bash
   sudo cloudflared service install <TUNNEL_TOKEN>
   ```

   The token is a password for your address. Don't share it, put it in Git or leave it in a chat.
4. Check that it runs and starts with the server:

   ```bash
   systemctl status cloudflared --no-pager     # active (running)
   systemctl is-enabled cloudflared            # enabled
   ```

5. The dashboard shows the tunnel as **Healthy**. Select **Continue**.

## 5. Connect the domain to the tunnel

1. DNS, Records: **delete any old record** named `cpaa`. It would conflict with the tunnel.
2. **Networking**, **Tunnels**, `cpaa`, **Routes**, **Add route**, **Published application** (older name: *Public hostname*).
3. Fill in:

   | Field | Value |
   |---|---|
   | Subdomain | `cpaa` |
   | Domain | `example.com` |
   | Path | leave empty |
   | Service URL | `http://localhost:80` |

   `http` is right here: this last step stays inside the server. Visitors always use HTTPS.
4. Save. Under DNS there should now be a proxied `cpaa` record pointing to the tunnel. If there isn't, add a CNAME `cpaa` with the target `<tunnel id>.cfargotunnel.com` and the proxy on.

One route is enough. nginx separates the dashboard from `/api`, so don't add a second route for the API.

> Use one level only, like `cpaa.example.com`. An address like `app.cpaa.example.com` isn't covered by the free certificate.

From your own computer:

```bash
curl -i https://cpaa.example.com/api/health      # 200
```

## 6. Cloudflare settings

| Setting | Value | Why |
|---|---|---|
| SSL/TLS, Edge Certificates: **Always Use HTTPS** | On | No unencrypted visits |
| SSL/TLS, Edge Certificates: **Minimum TLS Version** | 1.2 | 1.3 only is stricter, but can lock out older clients |
| SSL/TLS, Edge Certificates: **TLS 1.3** | On | Used wherever the client supports it |
| Security settings: **Bot Fight Mode** | **Off** | See below |
| Caching | No "cache everything" rule | It could show one user's data to another |
| Cloudflare Access | Not on `/api/webhook` | WhatsApp and Composio can't sign in |

**Bot Fight Mode must be off.** It can block the servers of WhatsApp and Composio, because they are automated.
On the free plan it can't be limited with exceptions: skip rules have no effect on it. CPAA protects these
addresses itself, by checking the signature of every message.

## 7. Enter the address in the other services

**Auth0:** Applications, your application, Settings

| Field | Value |
|---|---|
| Allowed Callback URLs | `https://cpaa.example.com/api/auth/callback` |
| Allowed Logout URLs | `https://cpaa.example.com` |
| Allowed Web Origins | `https://cpaa.example.com` |

Separate several addresses with commas. Save at the bottom of the page.

**WhatsApp:** Meta for Developers, your app, WhatsApp, Configuration

1. Callback URL: `https://cpaa.example.com/api/webhook`
2. Verify token: the value of `WHATSAPP_VERIFY_TOKEN` in `.env`
3. **Verify and save**, then subscribe to the **messages** field.

To see what Meta sees, run this with your own token. It must print `12345`:

```bash
curl "https://cpaa.example.com/api/webhook?hub.mode=subscribe&hub.verify_token=<YOUR_TOKEN>&hub.challenge=12345"
```

**Composio:** register `https://cpaa.example.com/api/webhook/composio` and store the signing secret, as in
[DEPLOY.md, step 7](DEPLOY.md#7-connect-the-services).

Apply any change to `.env`:

```bash
docker compose up -d --force-recreate backend
```

## 8. Final check

- [ ] `https://cpaa.example.com` opens with a valid certificate
- [ ] `http://cpaa.example.com` switches to HTTPS
- [ ] Signing in and out works
- [ ] The **Status** page shows everything working
- [ ] `hi` from a linked number gets an answer
- [ ] `curl -s -o /dev/null -w '%{http_code}\n' -X POST https://cpaa.example.com/api/webhook -d '{}'` prints **401**: unsigned messages are refused
- [ ] `curl -s -o /dev/null -w '%{http_code}\n' https://cpaa.example.com/api/metrics` prints **404**: internal figures stay private
- [ ] After `sudo reboot`, the site comes back by itself within a few minutes

On the server, nothing but SSH may listen on a public address:

```bash
sudo ss -ltnp | grep -vE '127\.0\.0\.|\[::1\]'
```

Then remove any rules for ports 80 and 443 from the AWS security group or Azure NSG.

## 9. Looking after the tunnel

```bash
sudo journalctl -u cloudflared -f            # live log
sudo systemctl restart cloudflared
sudo apt update && sudo apt install --only-upgrade cloudflared     # if installed from Cloudflare's package source
```

Turn on tunnel health notifications under **Notifications** in Cloudflare to get an email when the tunnel goes down.

**Token leaked?** Replace it in the tunnel's settings, then on the server run
`sudo cloudflared service uninstall` and the new install command.

**Moving to another server?** Follow [migration_to_new_server.md](migration_to_new_server.md). The same token works
there. Stop the old server first: with two connected, Cloudflare sends visitors to both.

**Changing the domain?** Repeat steps 2, 5 and 7, then recreate the containers with `docker compose up -d --force-recreate`.
Users don't need to link WhatsApp or connect their apps again.

## 10. Problems

| What you see | Cause and fix |
|---|---|
| `DNS_PROBE_FINISHED_NXDOMAIN` | No DNS record yet (step 5), or the nameservers haven't changed over (step 1) |
| Error 1033 | The tunnel isn't connected: `sudo systemctl restart cloudflared`, then read its log |
| Error 502 | The tunnel works, but nothing answers: check `docker compose ps` and that the Service URL is `http://localhost:80` |
| Tunnel never becomes healthy | Outgoing port 7844 is blocked, or the token was copied incompletely |
| Too many redirects | The Service URL starts with `https://`, or a redirect rule repeats what "Always Use HTTPS" does |
| Certificate warning | Address with two levels, or the domain was added minutes ago and the certificate isn't ready |
| Old site still appears | An old DNS record or your browser's cache |
| Auth0 "Callback URL mismatch" | The address in Auth0 differs, often by a final `/` or `http` instead of `https` |
| After login you land on the wrong address | `FRONTEND_URL` in `docker-compose.yml` is old: change it and recreate the backend |
| Meta: "callback URL couldn't be validated" | Wrong verify token, or Bot Fight Mode is on. Try the `curl` from step 7 |
| Verification works, but no messages arrive | The **messages** field isn't subscribed, or the number isn't on Meta's list of test recipients |
| 401 in the log for real WhatsApp messages | `WHATSAPP_APP_SECRET` is from another app |
| 403 with a Cloudflare page | A security feature blocked it: look under Security, Events |
| 429 | Rate limit, normally only for scripts. Wait a minute |
