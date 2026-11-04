"""Request safety (app/security.py and its wiring in main.py): rate limits, the Origin check,
security headers, interview ownership, sign out everywhere and the secure cookie default."""
import mongomock
import pytest
from fastapi.testclient import TestClient

from app.auth import LoginLimiter
from app.db import memory_repos
from app.llm import FakeLLM
from app.main import create_app
from app.security import MemoryHitStore, MongoHitStore, RateLimiter, origin_allowed

from conftest import FakeClock, grades

PASSWORD = "longenough"
REPORT = {
    "pillars": {p: {"lacked": False, "reason": "Solid."} for p in ("trustworthiness", "clarity", "correctness", "depth")},
    "topics_to_improve": ["Hash maps"],
}
START = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"}

pytestmark = pytest.mark.filterwarnings("ignore:datetime.datetime.utcnow:DeprecationWarning")


def factory(_settings):
    return (FakeLLM(["Hello Asha!", "Next question?", "Thanks, goodbye."] * 3),
            FakeLLM([grades(5)] * 9), FakeLLM([REPORT] * 3))


def make_app(settings, bank, clock, **kw):
    kw.setdefault("repos", memory_repos())
    return create_app(settings, bank=bank, llm_factory=factory, clock=clock,
                      journey_llm=FakeLLM([{"labels": {}}] * 10), **kw)


def signup(client, email="asha@example.com"):
    return client.post("/api/auth/signup", json={"email": email, "password": PASSWORD})


# ---- Origin check ---------------------------------------------------------------

@pytest.mark.parametrize("method,origin,site,host,ok", [
    ("GET", "https://evil.test", "cross-site", "app.test", True),          # reads are fine
    ("POST", None, None, "app.test", True),                                 # not a browser
    ("POST", None, "cross-site", "app.test", False),
    ("POST", "https://app.test", "same-origin", "app.test", True),          # same site
    ("POST", "https://APP.test", "same-origin", "app.test", True),
    ("POST", "http://localhost:5173", None, "127.0.0.1:8001", True),       # a listed origin
    ("POST", "http://localhost:4180", "same-origin", "127.0.0.1:8766", True),  # behind a proxy
    ("POST", "http://localhost:4180", None, "127.0.0.1:8766", False),      # old browser, unlisted
    ("POST", "https://evil.test", "cross-site", "app.test", False),
    ("PUT", "https://other.app.test", "same-site", "app.test", False),     # a sibling subdomain
    ("POST", "null", "cross-site", "null", False),
    ("POST", "https://evil.test", None, None, False),
])
def test_origin_allowed(method, origin, site, host, ok):
    assert origin_allowed(method, origin, site, host, ["http://localhost:5173"]) is ok


def test_cross_site_posts_are_refused(settings, bank, clock):
    client = TestClient(make_app(settings, bank, clock))
    r = client.post("/api/sessions", json=START, headers={"origin": "https://evil.test"})
    assert r.status_code == 403
    r = client.post("/api/sessions", json=START, headers={"origin": "http://testserver"})
    assert r.status_code == 200


# ---- headers and docs -------------------------------------------------------------

def test_security_headers_and_no_docs(settings, bank, clock):
    client = TestClient(make_app(settings, bank, clock))
    r = client.get("/api/companies")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    for path in ("/docs", "/api/docs", "/openapi.json", "/api/openapi.json", "/redoc"):
        assert client.get(path).status_code == 404


def test_docs_can_be_turned_on_for_local_work(settings, bank, clock):
    settings.api_docs = True
    client = TestClient(make_app(settings, bank, clock))
    assert client.get("/api/openapi.json").status_code == 200


def test_cors_lists_only_needed_methods_and_headers(settings, bank, clock):
    client = TestClient(make_app(settings, bank, clock))
    pre = {"origin": "http://localhost:5173", "access-control-request-method": "DELETE"}
    assert client.options("/api/sessions", headers=pre).status_code == 400


# ---- rate limits ---------------------------------------------------------------

def test_rate_limit_per_ip(settings, bank, clock):
    rate = RateLimiter(MemoryHitStore(), clock=FakeClock(), limits={**_all(100), "start": (2, 60)})
    client = TestClient(make_app(settings, bank, clock, rate_limiter=rate))
    assert client.post("/api/sessions", json=START).status_code == 200
    assert client.post("/api/sessions", json=START).status_code == 200
    r = client.post("/api/sessions", json=START)
    assert r.status_code == 429 and "Too many requests" in r.json()["detail"]
    rate.clock.advance(61)
    assert client.post("/api/sessions", json=START).status_code == 200


def test_signup_is_rate_limited(settings, bank, clock):
    rate = RateLimiter(MemoryHitStore(), clock=FakeClock(), limits={**_all(100), "signup": (2, 3600)})
    client = TestClient(make_app(settings, bank, clock, rate_limiter=rate))
    assert signup(client, "a@x.co").status_code == 201
    assert signup(client, "b@x.co").status_code == 201
    assert signup(client, "c@x.co").status_code == 429


def test_proxy_headers_are_ignored_unless_trusted(settings, bank, clock):
    """Off Vercel a faked X-Forwarded-For must not give a fresh allowance."""
    rate = RateLimiter(MemoryHitStore(), clock=FakeClock(), limits={**_all(100), "start": (1, 60)})
    client = TestClient(make_app(settings, bank, clock, rate_limiter=rate))
    assert client.post("/api/sessions", json=START, headers={"x-forwarded-for": "1.1.1.1"}).status_code == 200
    assert client.post("/api/sessions", json=START, headers={"x-forwarded-for": "2.2.2.2"}).status_code == 429


def test_on_vercel_the_forwarded_ip_counts(settings, bank, clock):
    settings.vercel = True
    rate = RateLimiter(MemoryHitStore(), clock=FakeClock(), limits={**_all(100), "start": (1, 60)})
    client = TestClient(make_app(settings, bank, clock, rate_limiter=rate))
    assert client.post("/api/sessions", json=START, headers={"x-real-ip": "1.1.1.1"}).status_code == 200
    assert client.post("/api/sessions", json=START, headers={"x-real-ip": "2.2.2.2"}).status_code == 200
    assert client.post("/api/sessions", json=START, headers={"x-real-ip": "1.1.1.1"}).status_code == 429


def _all(n):
    from app.security import LIMITS
    return {k: (n, 60) for k in LIMITS}


# ---- login limiter -------------------------------------------------------------

def test_login_limiter_blocks_one_ip_trying_many_emails():
    limiter = LoginLimiter(FakeClock(), max_ip_failures=3)
    for i in range(3):
        limiter.fail(f"user{i}@x.co", ip="9.9.9.9")
    assert limiter.blocked("fresh@x.co", ip="9.9.9.9")
    assert not limiter.blocked("fresh@x.co", ip="8.8.8.8")


def test_checking_unknown_emails_stores_nothing():
    store = MemoryHitStore()
    limiter = LoginLimiter(FakeClock(), store=store)
    for i in range(500):
        limiter.blocked(f"nobody{i}@x.co", ip="9.9.9.9")
    assert len(store) == 0


def test_memory_store_sweeps_idle_keys():
    store = MemoryHitStore()
    store.SWEEP_EVERY = 10
    for i in range(9):
        store.add(f"k{i}", 0.0, 5.0, 5)
    store.add("late", 100.0, 5.0, 5)  # the 10th add sweeps keys idle for longer than their window
    assert len(store) == 1


def test_mongo_hit_store_shares_counts():
    import time
    database = mongomock.MongoClient()["ai_interview_test"]
    store = MongoHitStore(database["rate_limits"])
    store.ensure_indexes()
    other = MongoHitStore(database["rate_limits"])  # a second server instance
    t0 = time.time()  # mongomock applies the TTL index against the real clock
    assert store.add("k", t0, 60.0, 3) == 1
    assert other.add("k", t0 + 10, 60.0, 3) == 2
    assert store.count("k", t0 + 20, 60.0) == 2
    assert store.count("k", t0 + 65, 60.0) == 1  # the first hit left the window
    for dt in (70, 71, 72):
        store.add("k", t0 + dt, 60.0, 3)
    assert len(database["rate_limits"].find_one({"_id": "k"})["t"]) == 3  # capped
    store.clear("k")
    assert store.count("k", t0 + 72, 60.0) == 0


def test_login_limiter_on_mongo():
    database = mongomock.MongoClient()["ai_interview_test"]
    import time
    clock = FakeClock(time.time())
    limiter = LoginLimiter(clock, store=MongoHitStore(database["rate_limits"]))
    for _ in range(5):
        limiter.fail("a@x.co")
    assert limiter.blocked("a@x.co")
    clock.advance(15 * 60)
    assert not limiter.blocked("a@x.co")


# ---- interview ownership ---------------------------------------------------------

def test_a_signed_in_interview_opens_only_for_its_owner(settings, bank, clock):
    app = make_app(settings, bank, clock)
    owner, stranger, guest = TestClient(app), TestClient(app), TestClient(app)
    signup(owner)
    signup(stranger, "other@example.com")
    sid = owner.post("/api/sessions", json=START).json()["session_id"]
    for client in (stranger, guest):
        assert client.post(f"/api/sessions/{sid}/answer", json={"text": "hi"}).status_code == 404
        assert client.post(f"/api/sessions/{sid}/end").status_code == 404
        assert client.get(f"/api/sessions/{sid}/report").status_code == 404
    assert owner.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."}).status_code == 200


def test_a_guest_interview_works_by_its_id(settings, bank, clock):
    app = make_app(settings, bank, clock)
    sid = TestClient(app).post("/api/sessions", json=START).json()["session_id"]
    assert TestClient(app).post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."}).status_code == 200


# ---- sign out everywhere ---------------------------------------------------------

def test_logout_all_ends_every_sign_in(settings, bank, clock):
    app = make_app(settings, bank, clock)
    laptop, phone = TestClient(app), TestClient(app)
    signup(laptop)
    phone.post("/api/auth/login", json={"email": "asha@example.com", "password": PASSWORD})
    assert phone.get("/api/auth/me").json()["user"] is not None
    assert laptop.post("/api/auth/logout-all").status_code == 204
    assert laptop.get("/api/auth/me").json() == {"user": None}
    assert phone.get("/api/auth/me").json() == {"user": None}
    assert laptop.post("/api/auth/logout-all").status_code == 401


# ---- secure cookie default ---------------------------------------------------------

@pytest.mark.parametrize("base_url,secure", [
    ("http://localhost:8001", False),       # local development over http
    ("http://127.0.0.1:8001", False),
    ("https://app.example.com", True),
    ("http://app.example.com", True),        # anywhere else: Secure, even if misconfigured
])
def test_cookie_is_secure_except_on_localhost(settings, bank, clock, base_url, secure):
    settings.cookie_secure = None
    client = TestClient(make_app(settings, bank, clock), base_url=base_url)
    cookie = signup(client).headers["set-cookie"]
    assert ("Secure" in cookie) is secure
