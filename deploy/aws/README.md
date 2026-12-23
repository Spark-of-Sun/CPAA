# CPAA on AWS

Terraform for the scaled setup: a private network, ECS Fargate with auto-scaling, a TLS 1.3 load
balancer, Redis, KMS encryption, and secrets injected by ECS. PostgreSQL stays on Neon.

`docker-compose.yml` remains the simple, cheap option for a single EC2 server. Use one or the other.

**This creates paid resources.** The NAT gateway, load balancer, Redis and containers are billed
even with no users. Check the AWS Pricing Calculator for your region before applying.

## First deployment

1. Request an ACM certificate for the domain in the same region and validate it.
2. Create `terraform.tfvars` (no secrets in it):

   ```hcl
   domain          = "cpaa.example.com"
   certificate_arn = "arn:aws:acm:..."
   settings = {
     AUTH0_DOMAIN             = "your-tenant.auth0.com"
     WHATSAPP_PHONE_NUMBER_ID = "..."
     COMPOSIO_AUTH_GMAIL      = "ac_..."
     COMPOSIO_AUTH_GCAL       = "ac_..."
   }
   ```

3. `terraform init && terraform apply`. The backend can't start until steps 4 to 6 are done.
4. Create the data key: `python -m src.services.triggers.crypto new-kms-key alias/cpaa`. It prints a
   `KMS_DATA_KEY=...` line. The value is locked by KMS, but losing it still makes stored chats unreadable.
5. In the AWS console, open the secret `cpaa/production` and add every name from `secret_names` in
   `variables.tf` as key/value pairs. Moving existing data from another server? Also add its
   `TRIGGER_ENCRYPTION_KEY` to the secret and to `secret_names`, so older content stays readable.
6. Build and push both images to the repositories shown by `terraform output repositories`.
7. Create the tables with the command from `terraform output -raw migration_command`.
8. Point the domain at `terraform output load_balancer`.
9. Set the Meta webhook to `https://<domain>/api/webhook` and the Composio one to
   `https://<domain>/api/webhook/composio`.

## Notes

- **Secrets:** ECS reads them when a container starts. After changing one, redeploy the backend service.
- **Database connections:** each backend uses up to 15. `max_backends = 4` means up to 60.
- **Logs:** container output goes to CloudWatch. The ELK setup is part of `docker-compose.yml`.
- **State:** store Terraform state in an encrypted S3 backend if more than one person deploys.
