"""Tests del helper app/safety.py — guards de operaciones destructivas.

Tests genuinamente unit: no usan DB, no red, solo ENVIRONMENT vía monkeypatch.

# Cyclomatic complexity: por test
"""
from __future__ import annotations

import pytest


def test_get_environment_valida_dev(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "dev")
    from app.safety import get_environment
    assert get_environment() == "dev"


def test_get_environment_valida_hml(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "hml")
    from app.safety import get_environment
    assert get_environment() == "hml"


def test_get_environment_valida_prod(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "prod")
    from app.safety import get_environment
    assert get_environment() == "prod"


def test_get_environment_invalido(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "noexiste")
    from app.safety import get_environment
    with pytest.raises(RuntimeError, match="ENVIRONMENT"):
        get_environment()


def test_get_environment_ausente(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("LCOH_ENVIRONMENT", raising=False)
    from app.safety import get_environment
    with pytest.raises(RuntimeError):
        get_environment()


def test_get_environment_lcoh_fallback(monkeypatch):
    """LCOH_ENVIRONMENT funciona como fallback de ENVIRONMENT.

    # Cyclomatic complexity: 1
    """
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setenv("LCOH_ENVIRONMENT", "dev")
    from app.safety import get_environment
    assert get_environment() == "dev"


def test_assert_dev_only_pasa_en_dev(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "dev")
    from app.safety import assert_dev_only
    assert_dev_only("test_op")  # no debe lanzar


def test_assert_dev_only_bloquea_en_hml(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "hml")
    from app.safety import assert_dev_only
    with pytest.raises(RuntimeError, match="OPERACIÓN BLOQUEADA"):
        assert_dev_only("Base.metadata.drop_all")


def test_assert_dev_only_bloquea_en_prod(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "prod")
    from app.safety import assert_dev_only
    with pytest.raises(RuntimeError, match="OPERACIÓN BLOQUEADA"):
        assert_dev_only("alembic downgrade")


def test_install_sqlalchemy_guard_bloquea_drop_all_en_hml(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "hml")
    from app.safety import install_sqlalchemy_guard

    class FakeMetadata:
        def drop_all(self, *a, **kw):
            return "DROPPED"

    md = FakeMetadata()
    install_sqlalchemy_guard(md)
    with pytest.raises(RuntimeError, match="OPERACIÓN BLOQUEADA"):
        md.drop_all()


def test_install_sqlalchemy_guard_permite_drop_all_en_dev(monkeypatch):
    """# Cyclomatic complexity: 1"""
    monkeypatch.setenv("ENVIRONMENT", "dev")
    from app.safety import install_sqlalchemy_guard

    class FakeMetadata:
        def drop_all(self, *a, **kw):
            return "DROPPED"

    md = FakeMetadata()
    install_sqlalchemy_guard(md)
    assert md.drop_all() == "DROPPED"
