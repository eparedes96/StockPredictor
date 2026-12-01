"""La especificación de entrada es coherente y los umbrales preregistrados coinciden (ADR 0062)."""

from __future__ import annotations

from pathlib import Path

import yaml

from stockpredictor.quality import input_spec as sp

CONFIG = Path(__file__).resolve().parents[2] / "configs"


def test_profiles_are_cumulative() -> None:
    assert set(sp.PROFILE_TABLES["P-TECH"]) < set(sp.PROFILE_TABLES["P-FUND"])
    assert set(sp.PROFILE_TABLES["P-FUND"]) < set(sp.PROFILE_TABLES["P-VAL"])
    for tables in sp.PROFILE_TABLES.values():
        assert all(t in sp.TABLES for t in tables)


def test_table_keys_are_columns_and_levels_valid() -> None:
    for t in sp.TABLES.values():
        names = {c.name for c in t.columns}
        assert set(t.key) <= names, t.name
        assert t.level in sp.LEVELS
        assert all(c.level in sp.LEVELS for c in t.columns)
        assert len(names) == len(t.columns), f"columnas duplicadas en {t.name}"


def test_preregistered_thresholds_match_preregistered_yaml() -> None:
    pre = yaml.safe_load((CONFIG / "preregistered.yaml").read_text(encoding="utf8"))
    cfg = yaml.safe_load((CONFIG / "input_profiles.yaml").read_text(encoding="utf8"))
    checked = 0
    for name, item in cfg["thresholds"].items():
        assert item["origin"] in sp.ORIGINS, name
        if item["origin"] != "preregistered":
            continue
        node = pre
        for part in item["key"].split("."):
            node = node[part]
        assert node == item["value"], name
        checked += 1
    assert checked >= 9


def test_load_thresholds_returns_values() -> None:
    th = sp.load_thresholds()
    assert th["min_train_years"] == 8
    assert 0 < th["min_members_with_prices"] <= 1


def test_contract_doc_is_up_to_date() -> None:
    """``docs/contratos_entrada.md`` menciona todas las tablas y columnas de la especificación."""
    doc = (CONFIG.parent / "docs" / "contratos_entrada.md").read_text(encoding="utf8")
    assert f"versión {sp.INPUT_SCHEMA_VERSION}" in doc
    for t in sp.TABLES.values():
        assert f"## `{t.name}`" in doc
        for c in t.columns:
            assert f"| `{c.name}` |" in doc
