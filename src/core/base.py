"""Общие типы, утилиты и поиск корней."""

from typing import Callable, Tuple

FN = Callable[[float], float]
Vec3float = Tuple[float, float, float]
Segment = Tuple[float, float]
Xvalues = Tuple[float, ...]

X, Y, Z = 0, 1, 2


def vec3len(vec3: Vec3float) -> float:
    return (vec3[0] ** 2 + vec3[1] ** 2 + vec3[2] ** 2) ** 0.5


def _bisect(f: FN, a: float, b: float, tol: float = 1e-6, max_iter: int = 20) -> float:
    """Уточнение корня методом бисекции на интервале [a, b] при f(a)*f(b) < 0."""
    fa = f(a)
    fb = f(b)
    for _ in range(max_iter):
        mid = (a + b) * 0.5
        if b - a < tol:
            return mid
        fm = f(mid)
        if fm == 0.0:
            return mid
        if fa * fm < 0:
            b, fb = mid, fm
        else:
            a, fa = mid, fm
    return (a + b) * 0.5


def roots_fn(f: FN, segment: Segment, dx: float) -> Xvalues:
    left, right = segment[0], segment[1]
    N = int((right - left) / dx) + 1
    roots = []
    x1 = left
    for i in range(N):
        x2 = x1 + dx
        try:
            y1 = f(x1)
            y2 = f(x2)

            if y1 == 0:
                roots.append(x1)
                continue

            if y2 == 0:
                continue
            if y1 * y2 < 0:
                root = _bisect(f, x1, x2)
                roots.append(root)
        finally:
            x1 = x2
    return tuple(roots)


def linear_interp(Xvalues, Yvalues): ...
