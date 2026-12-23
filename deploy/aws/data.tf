data "aws_caller_identity" "this" {}

resource "aws_kms_key" "this" {
  description             = "${var.name}: chat history, knowledge, sessions and secrets"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  lifecycle { prevent_destroy = true } # without this key, stored content can't be read
}

resource "aws_kms_alias" "this" {
  name          = "alias/${var.name}"
  target_key_id = aws_kms_key.this.key_id
}

# Created empty. You fill in the values yourself, so they never pass through Terraform or its state.
resource "aws_secretsmanager_secret" "app" {
  name       = "${var.name}/production"
  kms_key_id = aws_kms_key.this.arn
}

# Conversation context, shared by all backends
resource "aws_s3_bucket" "sessions" {
  bucket = "${var.name}-sessions-${data.aws_caller_identity.this.account_id}"
}

resource "aws_s3_bucket_public_access_block" "sessions" {
  bucket                  = aws_s3_bucket.sessions.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "sessions" {
  bucket = aws_s3_bucket.sessions.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.this.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "sessions" {
  bucket = aws_s3_bucket.sessions.id
  rule {
    id     = "expire-old-context"
    status = "Enabled"
    filter {}
    expiration { days = 90 }
  }
}

resource "aws_elasticache_subnet_group" "this" {
  name       = var.name
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_elasticache_replication_group" "this" {
  replication_group_id       = var.name
  description                = "${var.name} queues, cache and locks"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 1
  subnet_group_name          = aws_elasticache_subnet_group.this.name
  security_group_ids         = [aws_security_group.redis.id]
  transit_encryption_enabled = true
  at_rest_encryption_enabled = true
  snapshot_retention_limit   = 1
}

resource "aws_ecr_repository" "this" {
  for_each = toset(["backend", "frontend"])
  name     = "${var.name}-${each.value}"
  image_scanning_configuration { scan_on_push = true }
}
