"""Application settings. Secrets come from the environment or a local file, never from source."""
import os
import secrets
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
REPORT_DIR = BASE_DIR / "reports"


def load_secret_key() -> str:
    """FIRESAFE_SECRET_KEY, or a random key created on first run in instance/secret_key."""
    from_env = os.environ.get("FIRESAFE_SECRET_KEY")
    if from_env:
        return from_env
    INSTANCE_DIR.mkdir(exist_ok=True)
    key_file = INSTANCE_DIR / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()


class Config:
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "FIRESAFE_DATABASE_URI", "sqlite:///" + (INSTANCE_DIR / "firesafe.db").as_posix())
    REPORT_DIR = str(REPORT_DIR)
    SEED_DEMO = True                                 # create demo accounts and building on first run
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024             # reject request bodies above 4 MB
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("FIRESAFE_HTTPS") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_TIME_LIMIT = None                       # token lives as long as the session
    PASSWORD_HASH = "scrypt"                         # salted and deliberately slow
    TIMING_TRIALS = 30                               # runs averaged for every displayed time


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"            # in memory
    SECRET_KEY = "only-for-automated-tests"
    WTF_CSRF_ENABLED = False
    SEED_DEMO = True
    PASSWORD_HASH = "pbkdf2:sha256:1000"             # fast, for automated tests only
    TIMING_TRIALS = 2
