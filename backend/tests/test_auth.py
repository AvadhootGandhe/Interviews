"""Accounts helpers (app/auth.py): password hashing, email checks and the login limiter."""
from app.auth import LoginLimiter, hash_password, normalise_email, valid_email, verify_password

from conftest import FakeClock


def test_hash_and_verify():
    h = hash_password("correct horse")
    assert h != "correct horse" and h.startswith("$argon2")
    assert verify_password(h, "correct horse")
    assert not verify_password(h, "wrong horse")


def test_verify_handles_missing_or_broken_hashes():
    assert not verify_password(None, "anything")
    assert not verify_password(None, "not-a-real-password")  # the dummy hash's own password
    assert not verify_password("not-a-hash", "anything")


def test_email_rules():
    assert normalise_email("  Asha@Example.COM ") == "asha@example.com"
    assert valid_email("asha@example.com")
    for bad in ("", "asha", "asha@", "@example.com", "asha@example", "a b@example.com", "x" * 250 + "@a.co"):
        assert not valid_email(bad), bad


def test_limiter_blocks_after_five_failures_and_forgets_after_the_window():
    clock = FakeClock()
    limiter = LoginLimiter(clock)
    for _ in range(4):
        limiter.fail("a@x.co")
    assert not limiter.blocked("a@x.co")
    limiter.fail("a@x.co")
    assert limiter.blocked("a@x.co")
    assert not limiter.blocked("b@x.co")  # per email
    clock.advance(15 * 60)
    assert not limiter.blocked("a@x.co")


def test_limiter_window_slides_and_reset_clears():
    clock = FakeClock()
    limiter = LoginLimiter(clock)
    for _ in range(4):
        limiter.fail("a@x.co")
        clock.advance(60)
    clock.advance(11 * 60 + 1)  # the first failure is now older than 15 minutes
    limiter.fail("a@x.co")
    assert not limiter.blocked("a@x.co")
    limiter.fail("a@x.co")
    assert limiter.blocked("a@x.co")
    limiter.reset("a@x.co")
    assert not limiter.blocked("a@x.co")
