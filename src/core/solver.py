"""Расчётный слой: поиск β₁, силы резания, геометрия стружки."""

from dataclasses import dataclass
from math import cos, sin, tan

from core.base import FN, Vec3float, roots_fn, vec3len
from core.models import MillingMode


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
            f"  beta1     = {self.beta1_rad:.4f} rad  ({self.beta1_rad * 57.2958:.1f}°)\n"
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


class Solver:
    """Решает уравнение ‖P_теор(β₁)‖ = ‖P_эксп‖ и вычисляет все производные."""

    def __init__(self, mode: MillingMode) -> None:
        self._m = mode

    # ── внутренние (β₁-зависимые) ──

    def _p1(self, beta1: float) -> float:
        return self._m.a1 / (sin(beta1) * cos(self._m.i0_rad))

    def _p2(self, beta1: float) -> float:
        return self._m.h3_mm * 0.5 / tan(self._m.gamma_rad + self._m.i0_rad - beta1)

    def _Pxy(self, beta1: float) -> float:
        return (
            self._m.tau_p
            * self._m.b1
            * (self._p1(beta1) * sin(self._m.i0_rad - beta1) + self._p2(beta1))
        )

    def _Px(self, beta1: float) -> float:
        return self._Pxy(beta1) * cos(self._m.eta_rad)

    def _Py(self, beta1: float) -> float:
        return self._Pxy(beta1) * sin(self._m.eta_rad)

    def _Pz(self, beta1: float) -> float:
        return (
            self._m.tau_p
            * self._m.b1
            * (self._p1(beta1) * cos(self._m.i0_rad - beta1) + 0.5 * self._m.h3_mm)
        )

    def P_theor(self, beta1: float) -> Vec3float:
        return (self._Px(beta1), self._Py(beta1), self._Pz(beta1))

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

    def _beta1_fn(self) -> FN:
        pexp_len = vec3len(self.P_exp())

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

    def solve(self, segment: tuple = (0.1, 3), dx: float = 0.05) -> CuttingResult:
        roots = roots_fn(self._beta1_fn(), segment, dx)
        beta1 = roots[0]

        return CuttingResult(
            mode=self._m,
            beta1_rad=beta1,
            p1=self._p1(beta1),
            p2=self._p2(beta1),
            Pxy=self._Pxy(beta1),
            P_theor=self.P_theor(beta1),
            P_exp=self.P_exp(),
            K_l=self.K_l(beta1),
            a_2=self.a_2(beta1),
            l_pk=self.l_pk(beta1),
        )
