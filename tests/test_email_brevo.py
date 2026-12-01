"""Brevo is used when BREVO_API_KEY is set; failures never raise."""

import httpx

from app.core.config import get_settings
from app.services import email


class _Resp:
    def __init__(self, code: int) -> None:
        self.status_code = code
        self.text = ""


def test_brevo_preferred_and_payload(monkeypatch):
    sent = {}

    def fake_post(url, json, headers, timeout):
        sent.update(url=url, json=json, headers=headers)
        return _Resp(201)

    monkeypatch.setattr(get_settings(), "brevo_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "email_from", "founder@example.com")
    monkeypatch.setattr(httpx, "post", fake_post)
    assert email.send_email_sync("user@example.com", "Hi", "<p>x</p>") is True
    assert sent["url"] == email.BREVO_URL
    assert sent["headers"]["api-key"] == "test-key"
    assert sent["json"]["to"] == [{"email": "user@example.com"}]
    assert sent["json"]["sender"]["email"] == "founder@example.com"


def test_brevo_error_returns_false(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(get_settings(), "brevo_api_key", "test-key")
    monkeypatch.setattr(httpx, "post", boom)
    assert email.send_email_sync("user@example.com", "Hi", "<p>x</p>") is False
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(401))
    assert email.send_email_sync("user@example.com", "Hi", "<p>x</p>") is False
