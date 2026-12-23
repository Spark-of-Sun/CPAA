"""Composio trigger pipeline: receive -> normalize -> store (encrypted) -> rate -> act.

Modules:
  log        separate trigger log (logs/triggers.log) + one-line backend output
  crypto     Fernet encryption for everything stored in Redis
  config     survey questions, tier limits, per-toolkit profiles
  normalize  turn any toolkit's trigger payload into one common item shape
  store      Redis storage (retention = newest N or last T minutes, whichever keeps more)
  rater      priority rating: Gemini free-tier rotation, Nova Micro fallback
  settings   per-user trigger settings (Postgres, cached in Redis)

The orchestrating service lives in src/services/trigger_service.py.
"""
