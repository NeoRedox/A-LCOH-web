"""Helper para bloquear operaciones destructivas en HML/PROD.

Importar al boot en `app/main.py` ANTES de configurar SQLAlchemy o Alembic.
Cumple §4.3 del spec del pipeline.

Spec: /srv/docker/admin/docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §4.3

# Cyclomatic complexity: por función.
"""
from __future__ import annotations

import os
from typing import Literal

Environment = Literal["dev", "hml", "prod"]


def get_environment() -> Environment:
    """Lee ENVIRONMENT (acepta LCOH_ENVIRONMENT como fallback) y valida.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    val = (os.environ.get("ENVIRONMENT") or os.environ.get("LCOH_ENVIRONMENT") or "").lower()
    if val not in ("dev", "hml", "prod"):
        raise RuntimeError(
            f"ENVIRONMENT inválido o ausente: {val!r}. "
            "Debe ser 'dev', 'hml' o 'prod'."
        )
    return val  # type: ignore[return-value]


def assert_dev_only(operation: str) -> None:
    """Aborta si la operación se intenta fuera de DEV.

    Para usar en código que ejecuta drop_all, downgrade, truncate, flushdb,
    etc. — cualquier cosa irreversible. Si el operador realmente necesita
    ejecutar la operación en HML/PROD, debe hacerlo manualmente con
    autorización explícita según CLAUDE.md.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    env = get_environment()
    if env != "dev":
        raise RuntimeError(
            f"OPERACIÓN BLOQUEADA: '{operation}' solo permitida en ENVIRONMENT=dev "
            f"(actual: {env!r}). Si realmente necesitas hacerlo en {env}, "
            "ejecutarlo manualmente con autorización explícita según CLAUDE.md."
        )


def install_sqlalchemy_guard(metadata) -> None:
    """Monkey-patchea Base.metadata.drop_all para bloquear fuera de dev.

    Llamar UNA vez al boot (típicamente en app/main.py) pasando Base.metadata.
    Cualquier llamada posterior a metadata.drop_all() en HML/PROD aborta antes
    de tocar la DB.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    original_drop_all = metadata.drop_all

    def guarded_drop_all(*args, **kwargs):
        """# Cyclomatic complexity: 1"""
        assert_dev_only("Base.metadata.drop_all")
        return original_drop_all(*args, **kwargs)

    metadata.drop_all = guarded_drop_all  # type: ignore[method-assign]
