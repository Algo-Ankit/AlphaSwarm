"""DEMO_UNLOCK_ALL opens the Quant Tier gate without touching real status checks."""

from app.core.config import get_settings
from app.services import billing


def test_gate_closed_by_default(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_unlock_all", False)
    assert billing.has_quant_access("inactive") is False
    assert billing.has_quant_access("active") is True


def test_demo_unlock_opens_gate(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_unlock_all", True)
    assert billing.has_quant_access("inactive") is True
    assert billing.has_quant_access(None) is True
    # The raw status check stays truthful for webhooks and plan assignment.
    assert billing.is_active_status("inactive") is False
