variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "name" {
  type    = string
  default = "cpaa"
}

variable "domain" {
  description = "Public host name, e.g. cpaa.example.com"
  type        = string
}

variable "certificate_arn" {
  description = "ACM certificate for the domain, in the same region"
  type        = string
}

variable "image_tag" {
  description = "Tag of the backend and frontend images pushed to the ECR repositories"
  type        = string
  default     = "latest"
}

variable "model_provider" {
  type    = string
  default = "bedrock"
}

variable "model_id" {
  type    = string
  default = "global.amazon.ergo-1.0"
}

variable "min_backends" {
  type    = number
  default = 1
}

variable "max_backends" {
  description = "Each backend opens up to 15 database connections. Keep the total under your Neon limit."
  type        = number
  default     = 4
}

variable "secret_names" {
  description = "Settings injected from the secret. Every name listed here must exist in it, or tasks won't start."
  type        = set(string)
  default = [
    "DATABASE_URL", "SECRET_KEY", "AUTH0_CLIENT_ID", "AUTH0_CLIENT_SECRET",
    "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_APP_SECRET",
    "MEM0_API_KEY", "COMPOSIO_API_KEY", "COMPOSIO_WEBHOOK_SECRET", "GEMINI_API_KEY",
    "KMS_DATA_KEY",
  ]
}

variable "settings" {
  description = "Extra non-secret settings: AUTH0_DOMAIN, WHATSAPP_PHONE_NUMBER_ID, COMPOSIO_AUTH_GMAIL, ..."
  type        = map(string)
  default     = {}
}
