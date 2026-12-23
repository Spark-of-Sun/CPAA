# Standby services. Nothing here is used in normal operation, and nothing is created until
# enabled = true. See README.md.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.6"
    }
  }
}

variable "enabled" {
  description = "Create the standby services"
  type        = bool
  default     = false
}

variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "name" {
  type    = string
  default = "cpaa-standby"
}

variable "site_url" {
  description = "Public address of the app, e.g. https://cpaa.example.com"
  type        = string
}

provider "aws" {
  region = var.region
  default_tags { tags = { Project = var.name } }
}

locals {
  n = var.enabled ? 1 : 0
}

# ── backup login: Amazon Cognito ─────────────────────────────────────────────

resource "random_id" "login" {
  count       = local.n
  byte_length = 4
}

resource "aws_cognito_user_pool" "this" {
  count                    = local.n
  name                     = var.name
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_numbers   = true
    require_symbols   = false
    require_uppercase = true
  }
  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"] # accounts are matched by email
  }
}

resource "aws_cognito_user_pool_domain" "this" {
  count        = local.n
  domain       = "${var.name}-${random_id.login[0].hex}"
  user_pool_id = aws_cognito_user_pool.this[0].id
}

resource "aws_cognito_user_pool_client" "this" {
  count                                = local.n
  name                                 = "web"
  user_pool_id                         = aws_cognito_user_pool.this[0].id
  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["${var.site_url}/api/auth/callback"]
  logout_urls                          = [var.site_url]
}

# ── backup alert route: Lambda -> SNS -> Lambda ──────────────────────────────

data "archive_file" "relay" {
  type        = "zip"
  source_file = "${path.module}/relay.py"
  output_path = "${path.module}/.terraform/relay.zip"
}

resource "aws_sns_topic" "events" {
  count             = local.n
  name              = "${var.name}-events"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sqs_queue" "failed" {
  count                     = local.n
  name                      = "${var.name}-failed"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "relay" {
  count              = local.n
  name               = "${var.name}-relay"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  count      = local.n
  role       = aws_iam_role.relay[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "relay" {
  count = local.n
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.events[0].arn]
  }
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.failed[0].arn]
  }
}

resource "aws_iam_role_policy" "relay" {
  count  = local.n
  role   = aws_iam_role.relay[0].id
  policy = data.aws_iam_policy_document.relay[0].json
}

resource "aws_lambda_function" "relay" {
  for_each         = var.enabled ? toset(["receive", "deliver"]) : toset([])
  function_name    = "${var.name}-${each.value}"
  role             = aws_iam_role.relay[0].arn
  runtime          = "python3.13"
  handler          = "relay.${each.value}"
  filename         = data.archive_file.relay.output_path
  source_code_hash = data.archive_file.relay.output_base64sha256
  timeout          = 30
  environment {
    variables = {
      TOPIC_ARN   = aws_sns_topic.events[0].arn
      BACKEND_URL = "${var.site_url}/api/webhook/composio"
    }
  }
}

resource "aws_lambda_function_event_invoke_config" "deliver" {
  count                        = local.n
  function_name                = aws_lambda_function.relay["deliver"].function_name
  maximum_retry_attempts       = 2
  maximum_event_age_in_seconds = 300 # the signature is only accepted for a few minutes
  destination_config {
    on_failure { destination = aws_sqs_queue.failed[0].arn }
  }
}

# Public on purpose: Composio can't sign AWS requests. Unsigned calls are refused, and the server
# verifies the signature itself.
resource "aws_lambda_function_url" "receive" {
  count              = local.n
  function_name      = aws_lambda_function.relay["receive"].function_name
  authorization_type = "NONE"
}

resource "aws_lambda_permission" "sns" {
  count         = local.n
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.relay["deliver"].function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.events[0].arn
}

resource "aws_sns_topic_subscription" "deliver" {
  count     = local.n
  topic_arn = aws_sns_topic.events[0].arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.relay["deliver"].arn
}

output "cognito_settings" {
  description = "Values for the server's .env. Read the client secret in the Cognito console."
  value = var.enabled ? {
    COGNITO_REGION       = var.region
    COGNITO_USER_POOL_ID = aws_cognito_user_pool.this[0].id
    COGNITO_DOMAIN       = "${aws_cognito_user_pool_domain.this[0].domain}.auth.${var.region}.amazoncognito.com"
    COGNITO_CLIENT_ID    = aws_cognito_user_pool_client.this[0].id
  } : null
}

output "alert_webhook_url" {
  description = "Use this as the Composio webhook URL to send events through the standby route"
  value       = var.enabled ? aws_lambda_function_url.receive[0].function_url : null
}
