"""Доменные модели."""

from dataclasses import dataclass
from math import pi, radians, sin, sqrt

from core.base import Vec3float


@dataclass
class MillingMode:
    """Параметры режима резания — чистые данные, без расчётной логики."""

    # углы
    phi_deg: float
    gamma_deg: float
    i0_deg: float
    lambda_deg: float

    # эмпирические коэффициенты
    Cp: Vec3float
    x: Vec3float
    y: Vec3float
    n: Vec3float
    Kp: Vec3float

    # режим
    T_mm: float
    S_mm: float
    V_m_min: float
    sigma: float
    h3_mm: float
    m: float

    # ── производные, не зависящие от β₁ ──

    @property
    def phi_rad(self) -> float:
        return radians(self.phi_deg)

    @property
    def gamma_rad(self) -> float:
        return radians(self.gamma_deg)

    @property
    def i0_rad(self) -> float:
        return radians(self.i0_deg)

    @property
    def lambda_rad(self) -> float:
        return radians(self.lambda_deg)

    @property
    def eta_rad(self) -> float:
        return pi / 2 - self.phi_rad

    @property
    def a1(self) -> float:
        """Толщина срезаемого слоя, мм."""
        return self.S_mm * sin(self.phi_rad)

    @property
    def b1(self) -> float:
        """Ширина срезаемого слоя, мм."""
        return self.T_mm / sin(self.phi_rad)


    @property
    def tau_p(self) -> float:
        """Сопротивление пластическому сдвигу, МПа."""
        return self.sigma / sqrt(3)


# ── конфигурационные модели ──


@dataclass
class Regime:
    T_mm: float
    S_mm: float
    V_m_min: float


@dataclass
class Tool:
    name: str
    tool_material_name: str
    phi_deg: float
    gamma_deg: float
    lambda_deg: float
    r_mm: float
    h3_mm: float


@dataclass
class Material:
    name: str
    sigma: float
    m: float
    i0_deg: float
    Kmp: Vec3float


@dataclass
class Combination:
    name: str
    tool_name: str
    material_name: str
    regime: Regime
