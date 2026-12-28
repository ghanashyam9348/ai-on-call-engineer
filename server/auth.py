import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from server.store import Store

COOKIE = "session"
SESSION = timedelta(hours=12)
MAX_FAILURES = 5  # per user in 15 minutes
MIN_PASSWORD = 12


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)
    return f"{salt.hex()}:{key.hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


NOBODY = hash_password(secrets.token_hex())  # so unknown names take as long as known ones


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def sign_in(store: Store, user: str, password: str) -> str | None:
    """Returns a session token, or None. Raises PermissionError after too many failures."""
    if await store.recent_failures(user) >= MAX_FAILURES:
        raise PermissionError
    stored = await store.password_hash(user)
    if not password_matches(password, stored or NOBODY) or stored is None:
        await store.add_failure(user)
        return None
    token = secrets.token_urlsafe(32)
    await store.add_session(hash_token(token), user, datetime.now(UTC) + SESSION)
    return token
