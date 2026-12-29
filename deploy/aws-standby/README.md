# Standby services

**Off by default and not used in normal operation.** CPAA logs in through Auth0 and receives events
straight from Composio. These are fallbacks that can be switched on if one of those fails.

| Service | Stands in for | When to use it |
|---|---|---|
| Amazon Cognito | Auth0 login | Auth0 is unavailable |
| Lambda + SNS | Direct Composio webhook | The server restarts often or is briefly unreachable; events are retried for about 3 minutes |

## Switching on

```bash
terraform init
terraform apply -var enabled=true -var site_url=https://cpaa.example.com
```

**Login:** put the values from `terraform output cognito_settings` and the client secret (Cognito console)
in the server's `.env`, set `AUTH_PROVIDER=cognito`, and restart. Users register once with the email
address of their existing account; after they verify it, they get their existing data.

**Alerts:** set the Composio webhook URL to `terraform output alert_webhook_url`.

To go back, set `AUTH_PROVIDER=auth0`, restore the webhook URL, and apply with `enabled=false`.

The backup only helps if it exists before the outage, so apply it in advance if you want to rely on it.
