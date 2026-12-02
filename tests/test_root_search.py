from dataclasses import replace
from math import pi
from unittest import TestCase

from core.base import roots_fn, vec3len
from core.models import MillingMode
from core.solver import NoCuttingRootError, Solver


class RootSearchTests(TestCase):
    def test_sign_change_at_pole_is_not_a_root(self):
        def f(x):
            return 1 / (x - 0.5)

        self.assertEqual(roots_fn(f, (0, 1), 1, poles=(0.5,)), ())
        self.assertEqual(roots_fn(f, (0, 1), 0.5, poles=(0.5,)), ())

    def test_finds_roots_on_both_sides_of_pole(self):
        def f(x):
            return (x - 0.25) * (x - 0.75) / (x - 0.5)

        roots = roots_fn(f, (0, 1), 1, poles=(0.5,))
        self.assertEqual(len(roots), 2)
        self.assertAlmostEqual(roots[0], 0.25)
        self.assertAlmostEqual(roots[1], 0.75)

    def test_skips_boundary_poles(self):
        def f(x):
            return (x - 0.5) / (x * (1 - x))

        roots = roots_fn(f, (0, 1), 1, poles=(0, 1))
        self.assertEqual(len(roots), 1)
        self.assertAlmostEqual(roots[0], 0.5)

    def test_includes_right_endpoint_without_searching_beyond_it(self):
        def f(x):
            self.assertLessEqual(x, 1)
            return x - 1

        self.assertEqual(roots_fn(f, (0, 1), 0.4), (1,))


class CuttingRootTests(TestCase):
    mode = MillingMode(
        phi_deg=45, gamma_deg=0, i0_deg=45, lambda_deg=0,
        Cp=(0, 0, 0), x=(0, 0, 0), y=(0, 0, 0), n=(0, 0, 0), Kp=(1, 1, 1),
        T_mm=1, S_mm=0.2, V_m_min=100, sigma=600, h3_mm=0.1, m=0.6,
    )

    def _solver_matching_at(self, mode, beta1):
        force = vec3len(Solver(mode).P_theor(beta1))
        return Solver(replace(mode, Cp=(0, 0, force / 10)))

    def test_solver_finds_valid_root_next_to_wear_pole(self):
        pole = pi / 4
        for segment, beta1 in (
            ((pole - 0.12, pole), pole - 0.08),
            ((pole, pole + 0.12), pole + 0.08),
        ):
            with self.subTest(segment=segment):
                result = self._solver_matching_at(self.mode, beta1).solve(segment, dx=0.2)
                self.assertAlmostEqual(result.beta1_rad, beta1)
                self.assertAlmostEqual(result.len_theor, result.len_exp, places=6)

    def test_zero_wear_removes_the_wear_pole(self):
        pole = pi / 4
        solver = self._solver_matching_at(replace(self.mode, h3_mm=0), pole)
        result = solver.solve((pole - 0.1, pole + 0.1), dx=0.05)
        self.assertAlmostEqual(result.beta1_rad, pole)
        self.assertEqual(result.p2, 0)

    def test_raises_when_no_root_matches_force(self):
        with self.assertRaises(NoCuttingRootError):
            Solver(self.mode).solve((0.6, 1))
