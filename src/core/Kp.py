"""Композиция поправочных коэффициентов Kp = Kmp × Kφ × Kγ × Kλ × Kr."""

from core.base import Vec3float
from core.models import Material, Tool

VEC_ONE: Vec3float = (1.0, 1.0, 1.0)


def _parse_table(table: dict) -> dict:
    """Отфильтровать ключи-числа, пропуская метаданные с _."""
    return {float(k): v for k, v in table.items() if not k.startswith("_")}


def _interp_vec(nums: dict, key: float) -> Vec3float:
    """Кусочно-линейная интерполяция вектора по числовому ключу."""
    if not nums:
        return VEC_ONE
    if key in nums:
        return tuple(nums[key])
    sorted_keys = sorted(nums.keys())
    if key <= sorted_keys[0]:
        return tuple(nums[sorted_keys[0]])
    if key >= sorted_keys[-1]:
        return tuple(nums[sorted_keys[-1]])
    for i in range(len(sorted_keys) - 1):
        k1, k2 = sorted_keys[i], sorted_keys[i + 1]
        if k1 <= key <= k2:
            t = (key - k1) / (k2 - k1)
            v1, v2 = nums[k1], nums[k2]
            return tuple(v1[j] + t * (v2[j] - v1[j]) for j in range(3))
    return VEC_ONE


def compose_Kp(mat: Material, tool: Tool, geom_table: dict) -> Vec3float:
    """Kp = Kmp × Kφ × Kγ × Kλ × Kr (покомпонентно)."""
    result = list(mat.Kmp)

    group = geom_table.get(tool.tool_material_name, {})
    if not group:
        return tuple(result)

    angle_tables = [
        (group.get("K_phi", {}), tool.phi_deg),
        (group.get("K_gamma", {}), tool.gamma_deg),
        (group.get("K_lambda", {}), tool.lambda_deg),
    ]
    for table, val in angle_tables:
        nums = _parse_table(table)
        fac = _interp_vec(nums, val)
        for i in range(3):
            result[i] *= fac[i]

    r_nums = _parse_table(group.get("K_r", {}))
    fac = _interp_vec(r_nums, tool.r_mm)
    for i in range(3):
        result[i] *= fac[i]

    return tuple(result)
