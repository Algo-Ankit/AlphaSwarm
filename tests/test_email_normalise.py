"""Sign-in emails are case- and whitespace-insensitive (phone keyboards)."""

from app.api.auth import ForgotPasswordRequest, LoginRequest, RegisterRequest


def test_login_email_lowercased_and_trimmed():
    body = LoginRequest(email="  Ankit@Example.COM ", password="x")
    assert body.email == "ankit@example.com"


def test_register_and_forgot_use_same_form():
    reg = RegisterRequest(
        email="Ankit@Example.com", password="12345678", display_name="A", tenant_name="T"
    )
    assert reg.email == ForgotPasswordRequest(email="ANKIT@example.com ").email
