"""Общие типы, утилиты и поиск корней."""

from math import isfinite, ulp
from typing import Callable, Iterator, Tuple

FN = Callable[[float], float]
Vec3float = Tuple[float, float, float]
Segment = Tuple[float, float]
Xvalues = Tuple[float, ...]

X, Y, Z = 0, 1, 2


def vec3len(vec3: Vec3float) -> float:
    return (vec3[0] ** 2 + vec3[1] ** 2 + vec3[2] ** 2) ** 0.5


def _bisect(f: FN, a: float, b: float, tol: float = 1e-12, max_iter: int = 60) -> float:
    """Уточнить корень непрерывной функции на отрезке со сменой знака."""
    fa = f(a)
    for _ in range(max_iter):
        mid = a + (b - a) * 0.5
        if b - a <= tol or mid in (a, b):
            return mid
        fm = f(mid)
        if fm == 0.0:
            return mid
        if (fa < 0) != (fm < 0):
            b = mid
        else:
            a, fa = mid, fm
    return a + (b - a) * 0.5


def _scan_roots(f: FN, left: float, right: float, dx: float) -> Iterator[float]:
    if left > right:
        return
    x1, y1 = left, f(left)
    if y1 == 0:
        yield x1
    while x1 < right:
        x2 = min(x1 + dx, right)
        if x1 == x2:
            raise ValueError("Шаг поиска корней слишком мал для заданного диапазона")
        y2 = f(x2)
        if y2 == 0:
            yield x2
        elif y1 != 0 and isfinite(y1) and isfinite(y2) and (y1 < 0) != (y2 < 0):
            yield _bisect(f, x1, x2)
        x1, y1 = x2, y2


def roots_fn(f: FN, segment: Segment, dx: float, *, poles: Xvalues = ()) -> Xvalues:
    """Найти корни, не выходя из диапазона и не пересекая заданные полюсы."""
    left, right = segment
    if not all(map(isfinite, (left, right, dx))) or left > right or dx <= 0:
        raise ValueError("Нужен конечный диапазон поиска с положительным шагом")

    roots = []
    start = left
    for pole in sorted({p for p in poles if left <= p <= right}):
        # Отступ в несколько машинных шагов защищает от округления угла к полюсу.
        gap = 8 * ulp(max(1.0, abs(pole)))
        roots.extend(_scan_roots(f, start, pole - gap, dx))
        start = max(start, pole + gap)
    roots.extend(_scan_roots(f, start, right, dx))
    return tuple(roots)


def linear_interp(Xvalues, Yvalues): ...
