import os

os.environ["MODE"] = "mock"
os.environ["GEMINI_API_KEY"] = ""
os.environ.pop("DEMO_PASSCODE", None)
os.environ.pop("STORE", None)
os.environ.pop("K_SERVICE", None)
os.environ["READ_CACHE_TTL"] = "0"  # console read cache off by default; test_hardening turns it on
os.environ["DEMO_HISTORY"] = "0"  # seed without the demo call history (activity_seed); test_overview turns it on

import pytest  # noqa: E402

from categorydesk import clock, db, gate, readcache, seed  # noqa: E402
from categorydesk.store import set_store  # noqa: E402
from categorydesk.store.firestore import FirestoreStore  # noqa: E402
from categorydesk.store.sqlite import SQLiteStore  # noqa: E402

from .fake_firestore import FakeClient  # noqa: E402


@pytest.fixture(autouse=True, params=["sqlite", "firestore"])
def fresh_db(request, tmp_path):
    """Every test runs on both stores: real SQLite, and FirestoreStore over an in-memory fake client."""
    db.set_path(tmp_path / "test.db")
    if request.param == "firestore":
        set_store(FirestoreStore(client=FakeClient()))
    else:
        set_store(SQLiteStore(db.get_path))
    seed.reset()
    clock.reset()
    gate.reset_limits()
    readcache.clear()
    yield request.param
    clock.reset()
    set_store(None)
    db.set_path(None)
