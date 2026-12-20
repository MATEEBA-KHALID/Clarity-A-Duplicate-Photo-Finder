import hashlib
import os
import tempfile

os.environ.update(
    CLARITY_ENV="development",
    CLARITY_DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/test.db",
    CLARITY_RATE_AUTH_PER_MIN="1000",
    CLARITY_ADMIN_KEY_SHA256=hashlib.sha256(b"admin-key-for-tests").hexdigest(),
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
