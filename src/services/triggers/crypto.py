"""AES-256-GCM encryption for stored content: trigger data and held actions in Redis, chat
history and knowledge in PostgreSQL.

The 256-bit data key comes from one of:
  AWS KMS   KMS_DATA_KEY holds a data key that only KMS can unlock (envelope encryption).
            It is unlocked once at startup and kept in memory only.
            Create one:  python -m src.services.triggers.crypto new-kms-key alias/cpaa
            Rotate:      move the old value to KMS_OLD_DATA_KEYS (comma separated), set a new one.
  local     derived from TRIGGER_ENCRYPTION_KEY. Generate one with
            python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Stored form: "v2.<key id>.<base64 nonce+ciphertext>". Older Fernet values stay readable while
TRIGGER_ENCRYPTION_KEY is set. Without the key, stored content can't be read: back it up.
"""
import base64
import hashlib
import json
import os
import sys
from typing import Any, Dict, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src.services.triggers.log import tlog

_CONTEXT = {"app": "cpaa", "purpose": "stored-content"}  # KMS refuses to unlock the key without it
_PLAIN = "plain:"
_keys: Optional[Tuple[str, Dict[str, AESGCM]]] = None  # (current key id, all keys)


def _kms():
    import boto3
    from botocore.config import Config
    return boto3.client("kms", region_name=os.getenv("AWS_REGION", "ap-south-1"),
                        config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3}))


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def has_key() -> bool:
    return bool(_env("KMS_DATA_KEY") or _env("TRIGGER_ENCRYPTION_KEY"))


def _load() -> Tuple[str, Dict[str, AESGCM]]:
    global _keys
    if _keys is None:
        raw = []
        wrapped = [k.strip() for k in [_env("KMS_DATA_KEY"), *_env("KMS_OLD_DATA_KEYS").split(",")] if k.strip()]
        if wrapped:
            kms = _kms()
            raw = [kms.decrypt(CiphertextBlob=base64.b64decode(w), EncryptionContext=_CONTEXT)["Plaintext"] for w in wrapped]
        if _env("TRIGGER_ENCRYPTION_KEY"):
            raw.append(HKDF(hashes.SHA256(), 32, None, b"cpaa stored content v2").derive(
                base64.urlsafe_b64decode(_env("TRIGGER_ENCRYPTION_KEY"))))
        if not raw:
            raise RuntimeError("Set KMS_DATA_KEY or TRIGGER_ENCRYPTION_KEY; content can't be stored encrypted")
        ids = [hashlib.sha256(b"id" + k).hexdigest()[:8] for k in raw]
        _keys = ids[0], {i: AESGCM(k) for i, k in zip(ids, raw)}
    return _keys


def is_configured() -> bool:
    try:
        _load()
        return True
    except Exception as e:
        tlog.error(f"encryption unavailable: {type(e).__name__} {e}")
        return False


def _encrypt(text: str) -> str:
    current, keys = _load()
    nonce = os.urandom(12)
    return f"v2.{current}.{base64.b64encode(nonce + keys[current].encrypt(nonce, text.encode(), None)).decode()}"


def _decrypt(token: str) -> str:
    if token.startswith("v2."):
        _, key_id, data = token.split(".", 2)
        blob = base64.b64decode(data)
        return _load()[1][key_id].decrypt(blob[:12], blob[12:], None).decode()
    return Fernet(_env("TRIGGER_ENCRYPTION_KEY").encode()).decrypt(token.encode()).decode()


_UNREADABLE = (InvalidTag, InvalidToken, KeyError, ValueError, TypeError)


def encrypt(obj: Any) -> str:
    return _encrypt(json.dumps(obj, default=str))


def decrypt(token: str) -> Optional[Any]:
    try:
        return json.loads(_decrypt(token if isinstance(token, str) else token.decode()))
    except _UNREADABLE as e:
        tlog.warning(f"could not decrypt stored item ({type(e).__name__}); dropping it")
        return None


# Long-lived text columns. Without a key (local setups) text is stored as is and marked so.

def seal(text: str) -> str:
    return _encrypt(text) if has_key() else _PLAIN + text


def unseal(stored: str) -> Optional[str]:
    if stored.startswith(_PLAIN):
        return stored[len(_PLAIN):]
    try:
        return _decrypt(stored)
    except _UNREADABLE + (RuntimeError,):
        return None


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(".env")
    if len(sys.argv) == 3 and sys.argv[1] == "new-kms-key":
        res = _kms().generate_data_key_without_plaintext(KeyId=sys.argv[2], KeySpec="AES_256", EncryptionContext=_CONTEXT)
        print("KMS_DATA_KEY=" + base64.b64encode(res["CiphertextBlob"]).decode())
    else:
        print("usage: python -m src.services.triggers.crypto new-kms-key <key id or alias>")
