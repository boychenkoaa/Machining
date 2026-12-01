"""Словарь скалярных параметров (без зависимостей Streamlit/plotly).

Вынесен из ``ui.calc_view``, чтобы Tkinter-редактор не тянул за собой
streamlit и plotly при сборке в exe.
"""

import json

from database import _base_dir, _connect


def _load_scalar_params() -> dict[str, str]:
    labels = json.loads(
        (_base_dir() / "config" / "scalar_params.json").read_text(
            encoding="utf-8"
        )
    )
    conn = _connect()
    db_cols = set()
    col_sources = {}
    for table in ("materials", "tools", "regimes"):
        try:
            for r in conn.execute(f"SELECT name FROM pragma_table_info('{table}')"):
                name = r[0]
                db_cols.add(name)
                col_sources[name] = col_sources.get(name, 0) + 1
        except Exception:
            pass  # таблицы ещё нет — пропускаем
    conn.close()
    result = {}
    for col, label in labels.items():
        if db_cols and col not in db_cols:
            continue
        if col_sources.get(col, 0) > 1:
            print(f"WARNING: {col} — в нескольких таблицах, может быть неоднозначным")
        result[col] = label
    return result


SCALAR_PARAMS = _load_scalar_params()


def format_scalar_value(param: str, value: float | None) -> str:
    """Отобразить справочное значение с единицами из подписи параметра."""
    label = SCALAR_PARAMS.get(param)
    if label is None or value is None:
        return "—"
    _, separator, unit = label.rpartition(", ")
    return f"{value:g} {unit}" if separator else f"{value:g}"
