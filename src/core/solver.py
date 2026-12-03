"""Расчётный слой: поиск β₁, силы резания, геометрия стружки."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from math import asin, cos, degrees, isclose, pi, sin, sqrt, tan

from core.base import FN, Segment, Vec3float, Xvalues, roots_fn, vec3len
from core.models import MillingMode


# Сторона полюса, направление пересечения, номер однотипного корня.
BranchKey = tuple[int, bool, int]


@dataclass
class CuttingResult:
    """Результат расчёта для одного режима."""

    mode: MillingMode
    beta1_rad: float

    # промежуточные
    p1: float
    p2: float
    Pxy: float

    # силы
    P_theor: Vec3float
    P_exp: Vec3float

    # геометрия стружки
    K_l: float
    a_2: float
    l_pk: float

    @property
    def i0_rad(self) -> float:
        """Угол силы сжатия, радианы."""
        return pi / 2 - self.beta1_rad

    @property
    def len_theor(self) -> float:
        return vec3len(self.P_theor)

    @property
    def len_exp(self) -> float:
        return vec3len(self.P_exp)

    def __repr__(self) -> str:
        m = self.mode
        return (
            f"CuttingResult(\n"
            f"  mode      = {m}\n"
            f"  beta1     = {self.beta1_rad:.4f} rad  ({degrees(self.beta1_rad):.1f}°)\n"
            f"  i0        = {self.i0_rad:.4f} rad  ({degrees(self.i0_rad):.1f}°)\n"
            f"  tau_p     = {m.tau_p:.1f} MPa\n"
            f"  b1 / a1   = {m.b1:.2f} / {m.a1:.3f} mm\n"
            f"  p1        = {self.p1:.4f}\n"
            f"  p2        = {self.p2:.4f}\n"
            f"  Pxy       = {self.Pxy:.1f} N\n"
            f"  P_теор     = ({self.P_theor[0]:.1f}, {self.P_theor[1]:.1f}, {self.P_theor[2]:.1f}) N\n"
            f"  P_эксп     = ({self.P_exp[0]:.1f}, {self.P_exp[1]:.1f}, {self.P_exp[2]:.1f}) N\n"
            f"  |P_теор|   = {self.len_theor:.1f} N\n"
            f"  |P_эксп|   = {self.len_exp:.1f} N\n"
            f"  K_l       = {self.K_l:.3f}\n"
            f"  a_2       = {self.a_2:.3f} mm\n"
            f"  l_pk      = {self.l_pk:.3f} mm\n"
            f")"
        )


class NoCuttingRootError(ValueError):
    """На непрерывных участках диапазона не найден корень уравнения сил."""


class Solver:
    """Решает уравнение ‖P_теор(β₁)‖ = ‖P_эксп‖ и вычисляет все производные."""

    def __init__(self, mode: MillingMode) -> None:
        self._m = mode

    # ── внутренние (β₁-зависимые) ──

    def _p1(self, beta1: float) -> float:
        return self._m.a1 / sin(beta1) ** 2

    def _p2(self, beta1: float) -> float:
        if self._m.h3_mm == 0:
            return 0.0
        return self._m.h3_mm * 0.5 * tan(2 * beta1 - self._m.gamma_rad)

    def _Pxy(self, beta1: float) -> float:
        return (
            self._m.tau_p
            * self._m.b1
            * (self._p1(beta1) * cos(2 * beta1) + self._p2(beta1))
        )

    def _Pz(self, beta1: float) -> float:
        return (
            self._m.tau_p
            * self._m.b1
            * (2 * self._m.a1 * cos(beta1) / sin(beta1) + 0.5 * self._m.h3_mm)
        )

    def P_theor(self, beta1: float) -> Vec3float:
        pxy = self._Pxy(beta1)
        return (pxy * cos(self._m.eta_rad), pxy * sin(self._m.eta_rad), self._Pz(beta1))

    def P_exp(self) -> Vec3float:
        m = self._m
        return tuple(
            10
            * m.Cp[i]
            * m.T_mm ** m.x[i]
            * m.S_mm ** m.y[i]
            * m.V_m_min ** m.n[i]
            * m.Kp[i]
            for i in range(3)
        )

    def _wear_pole(self) -> float:
        return (pi / 4 + self._m.gamma_rad / 2) % (pi / 2)

    def _beta1_poles(self) -> Xvalues:
        if self._m.h3_mm == 0:
            return (0.0,)
        # Полюсы tan(2β₁ − γ) повторяются через π/2 по β₁.
        pole = self._wear_pole()
        return (0.0, pole, pole + pi / 2)

    def _force_slope_sign(self, beta1: float) -> float:
        """Половина производной квадрата модуля силы по β₁."""
        m = self._m
        cot = cos(beta1) / sin(beta1)
        dz = -2 * m.tau_p * m.T_mm * m.S_mm / sin(beta1) ** 2
        wear_dx = 0.0
        if m.h3_mm:
            wear_dx = m.tau_p * m.b1 * m.h3_mm / cos(2 * beta1 - m.gamma_rad) ** 2
        return self._Pxy(beta1) * (dz * cot + wear_dx) + self._Pz(beta1) * dz

    def _beta1_fn(self, pexp_len: float) -> FN:
        def f(beta1: float) -> float:
            return vec3len(self.P_theor(beta1)) - pexp_len

        return f

    # ── геометрия стружки ──

    def K_l(self, beta1: float) -> float:
        return cos(beta1 - self._m.gamma_rad) / sin(beta1)

    def a_2(self, beta1: float) -> float:
        return self._m.a1 * self.K_l(beta1)

    def l_pk(self, beta1: float) -> float:
        return (
            self._m.a1
            * self.K_l(beta1)
            * (1 - tan(self._m.gamma_rad) + 1 / cos(self._m.gamma_rad))
        )

    # ── публичный API ──

    def _matching_angles(self, pexp_len: float, segment: Segment, dx: float) -> Iterator[float]:
        if not 0 <= segment[0] <= segment[1] <= pi / 2:
            raise ValueError("Диапазон поиска β₁ должен лежать между 0 и 90°")
        poles = self._beta1_poles()
        roots = roots_fn(self._beta1_fn(pexp_len), segment, dx, poles=poles)
        # Корень на правой границе может не дать смены знака из-за округления.
        right = segment[1]
        if right not in poles and right not in roots:
            roots += (right,)
        for beta1 in roots:
            if isclose(vec3len(self.P_theor(beta1)), pexp_len, rel_tol=1e-8, abs_tol=1e-6):
                yield beta1

    def _result(self, beta1: float, p_exp: Vec3float) -> CuttingResult:
        return CuttingResult(
            mode=self._m,
            beta1_rad=beta1,
            p1=self._p1(beta1),
            p2=self._p2(beta1),
            Pxy=self._Pxy(beta1),
            P_theor=self.P_theor(beta1),
            P_exp=p_exp,
            K_l=self.K_l(beta1),
            a_2=self.a_2(beta1),
            l_pk=self.l_pk(beta1),
        )

    def solve(self, segment: Segment = (0.0, pi / 2), dx: float = 0.05) -> CuttingResult:
        p_exp = self.P_exp()
        for beta1 in self._matching_angles(vec3len(p_exp), segment, dx):
            return self._result(beta1, p_exp)
        raise NoCuttingRootError("Не найден угол сдвига β₁, удовлетворяющий уравнению сил")

    def branch_side(self, beta1: float, *, join_wear_limit: bool = False) -> int:
        """0 до полюса, 1 после него, −1 для отдельного решения без износа."""
        pole = self._wear_pole()
        if not self._m.h3_mm and (
            not join_wear_limit or isclose(beta1, pole, rel_tol=0.0, abs_tol=1e-12)
        ):
            return -1
        return int(beta1 > pole)

    def solve_branches(
        self, dx: float = 0.005, *, join_wear_limit: bool = False
    ) -> dict[BranchKey, CuttingResult]:
        """Различить найденные корни по полюсу и знаку пересечения уровня силы."""
        p_exp = self.P_exp()
        counts = {}
        results = {}
        for beta1 in self._matching_angles(vec3len(p_exp), (0.0, pi / 2), dx):
            side = self.branch_side(beta1, join_wear_limit=join_wear_limit)
            rising = self._force_slope_sign(beta1) > 0
            group = (side, rising)
            index = counts.get(group, 0) + 1
            counts[group] = index
            results[side, rising, index] = self._result(beta1, p_exp)
        return results

    def solve_from_zero_wear(self) -> CuttingResult | None:
        """Продолжить решение без износа по h₃, не перескакивая на другую ветвь."""
        mode = self._m
        p_exp = self.P_exp()
        pexp_len = vec3len(p_exp)
        c = mode.tau_p * mode.T_mm * mode.S_mm
        if c <= 0 or pexp_len <= 0 or (c > pexp_len and not isclose(c, pexp_len)):
            return None
        beta1 = asin(sqrt(min(1.0, c / pexp_len)))
        if not mode.h3_mm:
            return self._result(beta1, p_exp)

        pole = self._wear_pole()
        if isclose(beta1, pole, abs_tol=1e-12):
            return None  # При появлении износа аналитическое решение попадает в полюс.
        left, right = (0.0, pole) if beta1 < pole else (pole, pi / 2)
        fraction, step = 0.0, 0.125
        while fraction < 1.0:
            trial = min(1.0, fraction + step)
            solver = self if trial == 1.0 else Solver(replace(mode, h3_mm=mode.h3_mm * trial))
            segment = (max(left, beta1 - 0.05), min(right, beta1 + 0.05))
            # У невырожденной ветви от h₃=0 наклон остаётся отрицательным.
            # Если локально она не нашлась, пробуем меньший шаг по износу.
            candidates = []
            if solver._force_slope_sign(beta1) < 0:
                for root in solver._matching_angles(pexp_len, segment, 0.005):
                    if solver._force_slope_sign(root) < 0:
                        candidates.append(root)
            if len(candidates) == 1:
                beta1, fraction = candidates[0], trial
                step = min(0.125, step * 2)
            else:
                step *= 0.5
                if step < 1 / 4096:
                    return None
        return self._result(beta1, p_exp)
