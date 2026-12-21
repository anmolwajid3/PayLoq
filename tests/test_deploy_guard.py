"""PL-10: a hosted deployment must not run with the demo login or the default secret."""

from __future__ import annotations

from payloq_api.config import Settings


def _settings(**overrides) -> Settings:
    base = dict(
        deployed=True,
        auth_username="owner",
        auth_password="a-long-private-password",
        jwt_secret="a-long-random-secret",
    )
    base.update(overrides)
    return Settings(**base)


def test_local_use_has_no_deploy_problems() -> None:
    assert Settings(deployed=False).deploy_problems() == []


def test_hosted_with_private_values_has_no_problems() -> None:
    assert _settings().deploy_problems() == []


def test_hosted_with_demo_login_is_refused() -> None:
    problems = _settings(auth_username="payloq", auth_password="payloq").deploy_problems()
    assert any("PAYLOQ_AUTH_USERNAME" in p for p in problems)


def test_hosted_with_default_jwt_secret_is_refused() -> None:
    problems = _settings(jwt_secret="payloq-dev-secret-change-me").deploy_problems()
    assert any("PAYLOQ_JWT_SECRET" in p for p in problems)
