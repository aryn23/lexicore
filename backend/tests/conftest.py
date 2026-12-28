import os, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv import dotenv_values
# Each run gets a private schema and folder, so test files can run side by side and never touch real data.
SCHEMA = f"t{os.getpid()}"
base = dotenv_values(ROOT / ".env")["DATABASE_URL"].rsplit("/", 1)[0] + "/lexicore_test"
TMP = tempfile.mkdtemp(prefix="lexicore-test-")
os.environ.update(DATABASE_URL=f"{base}?options=-csearch_path%3D{SCHEMA}", JWT_SECRET="test-secret-" + "x" * 40, AI_MODE="demo", GEMINI_API_KEY="", STORAGE_DIR=TMP + "/files", CHROMA_DIR=TMP + "/chroma", HF_HOME=str(ROOT / ".models"))
import pytest
from sqlalchemy import create_engine, text


@pytest.fixture(scope="session", autouse=True)
def database():
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(ROOT / "alembic.ini")); cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")
    yield
    from app.db import engine
    engine.dispose()
    with admin.connect() as c:
        c.execute(text(f"DROP SCHEMA {SCHEMA} CASCADE"))
    shutil.rmtree(TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def app():
    from app.main import app
    return app


class Api:
    def __init__(self, app, token=None, user=None):
        from fastapi.testclient import TestClient
        self.http, self.user = TestClient(app), user
        if token: self.http.headers["Authorization"] = "Bearer " + token

    def __getattr__(self, name):
        return getattr(self.http, name)

    def upload(self, name, content, **form):
        r = self.http.post("/api/documents", files=[("files", (name, content if isinstance(content, bytes) else content.encode()))], data=form)
        assert r.status_code == 201, r.text
        return r.json()


PW = "Correct-horse-9"
_n = [0]


def firm(app):
    _n[0] += 1
    r = Api(app).post("/api/auth/register", json={"firm_name": f"Firm {_n[0]}", "full_name": "Head Admin", "email": f"admin{_n[0]}@firm{_n[0]}.example.com", "password": PW})
    assert r.status_code == 201, r.text
    return Api(app, r.json()["access_token"], r.json()["user"])


def member(app, admin, role):
    _n[0] += 1
    email = f"{role}{_n[0]}@firm.example.com"
    u = admin.post("/api/users", json={"full_name": f"{role} {_n[0]}", "email": email, "role": role, "password": PW}); assert u.status_code == 201, u.text
    r = Api(app).post("/api/auth/login", json={"email": email, "password": PW})
    return Api(app, r.json()["access_token"], r.json()["user"])


@pytest.fixture
def two_firms(app):
    return firm(app), firm(app)
