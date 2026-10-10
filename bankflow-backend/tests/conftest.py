import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="bankflow-test-")
os.environ["BANKFLOW_DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp}/test.db"
os.environ["BANKFLOW_UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["BANKFLOW_ENVIRONMENT"] = "development"
os.environ["BANKFLOW_SEED_DEMO_USERS"] = "true"
os.environ["BANKFLOW_DEMO_PASSWORD"] = "test-password"
os.environ["BANKFLOW_STAGE_DELAY_SECONDS"] = "0"
os.environ["BANKFLOW_MAX_FILE_SIZE_MB"] = "1"

REPO_ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": "test-password"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client):
    return _login(client, "admin@bankflow.demo")


@pytest.fixture(scope="session")
def operator(client):
    return _login(client, "operator@bankflow.demo")


@pytest.fixture(scope="session")
def viewer(client):
    return _login(client, "viewer@bankflow.demo")
