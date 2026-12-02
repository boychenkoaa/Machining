"""Схема SQLite — пустая БД, данные через Excel."""

import sqlite3
import sys
from pathlib import Path


def _base_dir() -> Path:
    """Корень проекта: рядом с кодом (исходники) или рядом с exe (собранный)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent


def _data_dir() -> Path:
    """Папка данных: data/ рядом с проектом. В exe — вне dist/desktop,
    чтобы PyInstaller при пересборке её не стирал."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent.parent / "data"
    return Path(__file__).parent.parent / "data"


DB_PATH = _data_dir() / "turning.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS materials (
    id        INTEGER PRIMARY KEY,
    name      TEXT UNIQUE NOT NULL,
    sigma     REAL NOT NULL,
    m         REAL NOT NULL,

    Kmp_x     REAL NOT NULL,
    Kmp_y     REAL NOT NULL,
    Kmp_z     REAL NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS material_pairs (
    id                      INTEGER PRIMARY KEY,
    tool_material_name      TEXT NOT NULL REFERENCES tool_materials(name) ON UPDATE CASCADE ON DELETE CASCADE,
    workpiece_material_name TEXT NOT NULL REFERENCES materials(name) ON UPDATE CASCADE ON DELETE CASCADE,
    Cp_x REAL NOT NULL, Cp_y REAL NOT NULL, Cp_z REAL NOT NULL,
    x_x  REAL NOT NULL, x_y  REAL NOT NULL, x_z  REAL NOT NULL,
    y_x  REAL NOT NULL, y_y  REAL NOT NULL, y_z  REAL NOT NULL,
    n_x  REAL NOT NULL, n_y  REAL NOT NULL, n_z  REAL NOT NULL,
    UNIQUE(tool_material_name, workpiece_material_name)
) STRICT;

CREATE TABLE IF NOT EXISTS tool_materials (
    id   INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS tools (
    id        INTEGER PRIMARY KEY,
    name      TEXT UNIQUE NOT NULL,
    tool_material_name TEXT NOT NULL DEFAULT '' REFERENCES tool_materials(name) ON UPDATE CASCADE ON DELETE SET DEFAULT,
    phi_deg   REAL NOT NULL,
    gamma_deg REAL NOT NULL,
    lambda_deg REAL NOT NULL,
    r_mm      REAL NOT NULL,
    h3_mm     REAL NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS kp_geom_values (
    id                 INTEGER PRIMARY KEY,
    tool_material_name TEXT NOT NULL REFERENCES tool_materials(name) ON UPDATE CASCADE ON DELETE CASCADE,
    factor_type        TEXT NOT NULL,
    key_value          REAL NOT NULL,
    Px                 REAL NOT NULL,
    Py                 REAL NOT NULL,
    Pz                 REAL NOT NULL,
    UNIQUE(tool_material_name, factor_type, key_value)
) STRICT;

CREATE TABLE IF NOT EXISTS regimes (
    id      INTEGER PRIMARY KEY,
    name    TEXT UNIQUE NOT NULL,
    T_mm    REAL NOT NULL,
    S_mm    REAL NOT NULL,
    V_m_min REAL NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS combinations (
    id            INTEGER PRIMARY KEY,
    name          TEXT UNIQUE NOT NULL,
    tool_name     TEXT NOT NULL REFERENCES tools(name) ON UPDATE CASCADE,
    material_name TEXT NOT NULL REFERENCES materials(name) ON UPDATE CASCADE,
    regime_name   TEXT NOT NULL REFERENCES regimes(name) ON UPDATE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS sweep_defaults (
    id              INTEGER PRIMARY KEY,
    combination_name TEXT NOT NULL REFERENCES combinations(name) ON UPDATE CASCADE ON DELETE CASCADE,
    param           TEXT NOT NULL,
    v_min           REAL NOT NULL,
    v_max           REAL NOT NULL,
    step            REAL NOT NULL,
    UNIQUE(combination_name, param)
) STRICT;
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = _connect()
    conn.executescript(SCHEMA)
    conn.close()


def _migrate_hb_to_sigma(conn) -> bool:
    """Перенести старую твёрдость HB в предел прочности sigma, МПа."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info('materials')")}
    if "HB" not in columns:
        return False
    with conn:
        conn.execute("ALTER TABLE materials RENAME COLUMN HB TO sigma")
        conn.execute("UPDATE materials SET sigma = sigma * 3.5")
        conn.execute(
            "UPDATE sweep_defaults SET param = 'sigma' WHERE param = 'HB'"
        )
    return True


def _migrate_derived_i0(conn) -> None:
    """Убрать сохранённый i₀ и настройки его перебора: теперь это результат."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info('materials')")}
    has_sweeps = conn.execute("PRAGMA table_info('sweep_defaults')").fetchone() is not None
    with conn:
        if has_sweeps:
            conn.execute("DELETE FROM sweep_defaults WHERE param = 'i0_deg'")
        if "i0_deg" in columns:
            conn.execute("ALTER TABLE materials DROP COLUMN i0_deg")


def ensure_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not DB_PATH.exists():
        init_db()
        return
    conn = _connect()
    try:
        _migrate_hb_to_sigma(conn)
        _migrate_derived_i0(conn)
        _migrate_to_strict(conn)
    finally:
        conn.close()


_TABLE_INSERT_ORDER = [
    "materials",
    "tool_materials",
    "regimes",
    "tools",
    "material_pairs",
    "kp_geom_values",
    "combinations",
    "sweep_defaults",
]


def _migrate_to_strict(conn) -> bool:
    """Пересоздать таблицы со STRICT, сохранив данные (если ещё не сделано).

    SQLite по умолчанию динамически типизирован, поэтому текст можно записать
    в REAL-колонку. STRICT это запрещает на уровне схемы. CREATE TABLE IF NOT
    EXISTS не меняет уже существующие таблицы, поэтому нужна миграция.
    """
    table_sql = {
        r[0]: (r[1] or "")
        for r in conn.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if not table_sql:
        return False
    if all(sql and "STRICT" in sql.upper() for sql in table_sql.values()):
        return False

    # снапшот данных до удаления таблиц
    snapshots = {t: conn.execute(f"SELECT * FROM {t}").fetchall() for t in table_sql}

    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for t in table_sql:
            conn.execute(f"DROP TABLE {t}")
        conn.executescript(SCHEMA)
        for t in _TABLE_INSERT_ORDER:
            if t not in snapshots:
                continue
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info('{t}')")]
            ph = ", ".join("?" for _ in cols)
            for row in snapshots[t]:
                conn.execute(
                    f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({ph})",
                    tuple(row),
                )
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return True
