"""Загрузка расчётного режима (MillingMode) из БД."""

from collections.abc import Callable
from dataclasses import fields, replace

from core.Kp import compose_Kp
from core.models import Combination, Material, MillingMode, Regime, Tool

_MODE_FIELDS = {f.name for f in fields(MillingMode)}
_TOOL_INPUTS = _MODE_FIELDS.intersection(f.name for f in fields(Tool))
_MATERIAL_INPUTS = _MODE_FIELDS.intersection(f.name for f in fields(Material))
_REGIME_INPUTS = _MODE_FIELDS.intersection(f.name for f in fields(Regime))
MODE_INPUTS = _TOOL_INPUTS | _MATERIAL_INPUTS | _REGIME_INPUTS


def _get_material(conn, name: str) -> Material:
    row = conn.execute("SELECT * FROM materials WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise KeyError(f"Материал «{name}» не найден в таблице материалов")
    return Material(
        name=row["name"],
        sigma=row["sigma"],
        m=row["m"],
        i0_deg=row["i0_deg"],
        Kmp=(row["Kmp_x"], row["Kmp_y"], row["Kmp_z"]),
    )


def _get_tool(conn, name: str) -> Tool:
    row = conn.execute("SELECT * FROM tools WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise KeyError(f"Инструмент «{name}» не найден в таблице инструментов")
    return Tool(
        name=row["name"],
        tool_material_name=row["tool_material_name"],
        phi_deg=row["phi_deg"],
        gamma_deg=row["gamma_deg"],
        lambda_deg=row["lambda_deg"],
        r_mm=row["r_mm"],
        h3_mm=row["h3_mm"],
    )


def _get_combination(conn, name: str) -> Combination:
    row = conn.execute(
        """SELECT c.name, c.tool_name, c.material_name, c.regime_name,
                  r.T_mm, r.S_mm, r.V_m_min
           FROM combinations c
           JOIN regimes r ON r.name = c.regime_name
           WHERE c.name = ?""",
        (name,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Комбинация «{name}» не найдена в таблице комбинаций")
    return Combination(
        name=row["name"],
        tool_name=row["tool_name"],
        material_name=row["material_name"],
        regime=Regime(T_mm=row["T_mm"], S_mm=row["S_mm"], V_m_min=row["V_m_min"]),
    )


def _get_kp_geom_table(conn) -> dict:
    rows = conn.execute(
        "SELECT tool_material_name, factor_type, key_value, Px, Py, Pz FROM kp_geom_values"
    ).fetchall()
    table: dict = {}
    for r in rows:
        group = r["tool_material_name"]
        factor = r["factor_type"]
        key = str(
            int(r["key_value"]) if r["key_value"] == int(r["key_value"]) else r["key_value"]
        )
        table.setdefault(group, {}).setdefault(factor, {})[key] = [r["Px"], r["Py"], r["Pz"]]
    return table


def load_mode_builder(conn, combination_key: str) -> Callable[..., MillingMode]:
    """Загрузить исходные данные для сборки режима с разными входными значениями."""
    combo = _get_combination(conn, combination_key)
    tool = _get_tool(conn, combo.tool_name)
    mat = _get_material(conn, combo.material_name)
    kp_table = _get_kp_geom_table(conn)

    pair = conn.execute(
        """SELECT Cp_x, Cp_y, Cp_z, x_x, x_y, x_z, y_x, y_y, y_z, n_x, n_y, n_z
           FROM material_pairs
           WHERE tool_material_name = ? AND workpiece_material_name = ?""",
        (tool.tool_material_name, mat.name),
    ).fetchone()
    if pair is None:
        raise KeyError(
            f"Не найдена пара материалов «{tool.tool_material_name} × {mat.name}» "
            f"в таблице Cp|x|y|n. Добавьте её туда."
        )

    def build_mode(**overrides: float) -> MillingMode:
        unknown = overrides.keys() - MODE_INPUTS
        if unknown:
            raise TypeError(f"Неизвестные параметры режима: {', '.join(sorted(unknown))}")

        point_tool = replace(tool, **{k: v for k, v in overrides.items() if k in _TOOL_INPUTS})
        point_mat = replace(mat, **{k: v for k, v in overrides.items() if k in _MATERIAL_INPUTS})
        point_regime = replace(
            combo.regime, **{k: v for k, v in overrides.items() if k in _REGIME_INPUTS}
        )
        return MillingMode(
            phi_deg=point_tool.phi_deg,
            gamma_deg=point_tool.gamma_deg,
            i0_deg=point_mat.i0_deg,
            lambda_deg=point_tool.lambda_deg,
            Cp=(pair["Cp_x"], pair["Cp_y"], pair["Cp_z"]),
            x=(pair["x_x"], pair["x_y"], pair["x_z"]),
            y=(pair["y_x"], pair["y_y"], pair["y_z"]),
            n=(pair["n_x"], pair["n_y"], pair["n_z"]),
            Kp=compose_Kp(point_mat, point_tool, kp_table),
            T_mm=point_regime.T_mm,
            S_mm=point_regime.S_mm,
            V_m_min=point_regime.V_m_min,
            sigma=point_mat.sigma,
            h3_mm=point_tool.h3_mm,
            m=point_mat.m,
        )

    return build_mode


def load_mode(conn, combination_key: str) -> MillingMode:
    """Собрать режим с исходными данными комбинации."""
    return load_mode_builder(conn, combination_key)()


def combination_names(conn) -> list[str]:
    return [
        r["name"]
        for r in conn.execute("SELECT name FROM combinations ORDER BY id").fetchall()
    ]


def load_combination_references(conn) -> dict[str, dict]:
    """Исходные данные для справки, даже если режим нельзя рассчитать."""
    rows = conn.execute(
        """SELECT c.name, c.tool_name, c.material_name, c.regime_name,
                  t.phi_deg, t.gamma_deg, t.lambda_deg, t.r_mm, t.h3_mm,
                  m.sigma, m.m, m.i0_deg, r.T_mm, r.S_mm, r.V_m_min
           FROM combinations AS c
           LEFT JOIN tools AS t ON t.name = c.tool_name
           LEFT JOIN materials AS m ON m.name = c.material_name
           LEFT JOIN regimes AS r ON r.name = c.regime_name
           ORDER BY c.id"""
    )
    return {row["name"]: dict(row) for row in rows}


def load_sweep_defaults(conn) -> dict:
    """{combo_name: {param: {v_min, v_max, step}}}."""
    rows = conn.execute(
        "SELECT combination_name, param, v_min, v_max, step FROM sweep_defaults"
    ).fetchall()
    result: dict = {}
    for r in rows:
        result.setdefault(r["combination_name"], {})[r["param"]] = {
            "v_min": r["v_min"],
            "v_max": r["v_max"],
            "step": r["step"],
        }
    return result
