"""Tests must never touch the real database or Twilio account in .env."""
import pytest


@pytest.fixture(autouse=True)
def no_real_services(monkeypatch):
    import phone    # loads .env first, so that it cannot come back later
    for name in ("DATABASE_URL", *phone.SETTINGS):
        monkeypatch.setenv(name, "")
