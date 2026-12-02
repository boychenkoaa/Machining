from dataclasses import replace
from math import cos, pi, sin, tan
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
        phi_deg=45, gamma_deg=0, lambda_deg=0,
        Cp=(0, 0, 0), x=(0, 0, 0), y=(0, 0, 0), n=(0, 0, 0), Kp=(1, 1, 1),
        T_mm=1, S_mm=0.2, V_m_min=100, sigma=600, h3_mm=0.1, m=0.6,
    )

    def _solver_matching_at(self, mode, beta1):
        force = vec3len(Solver(mode).P_theor(beta1))
        return Solver(replace(mode, Cp=(0, 0, force / 10)))

    def test_solver_finds_valid_root_next_to_shifted_wear_pole(self):
        mode = replace(self.mode, gamma_deg=12)
        pole = pi / 4 + mode.gamma_rad / 2
        for segment, beta1 in (
            ((pole - 0.12, pole), pole - 0.08),
            ((pole, pole + 0.12), pole + 0.08),
        ):
            with self.subTest(segment=segment):
                result = self._solver_matching_at(mode, beta1).solve(segment, dx=0.2)
                self.assertAlmostEqual(result.beta1_rad, beta1)
                self.assertAlmostEqual(result.i0_rad, pi / 2 - beta1)
                self.assertAlmostEqual(result.len_theor, result.len_exp, places=6)

    def test_zero_wear_removes_the_wear_pole(self):
        pole = pi / 4
        mode = replace(self.mode, h3_mm=0)
        c = mode.tau_p * mode.T_mm * mode.S_mm
        result = Solver(replace(mode, Cp=(0, 0, c / 5))).solve()
        self.assertAlmostEqual(result.beta1_rad, pole)
        self.assertAlmostEqual(result.i0_rad, pole)
        self.assertEqual(result.p2, 0)
        self.assertAlmostEqual(result.Pxy, 0)
        self.assertAlmostEqual(result.P_theor[2], 2 * c)

    def test_zero_wear_accepts_root_at_ninety_degrees(self):
        mode = replace(self.mode, h3_mm=0)
        c = mode.tau_p * mode.T_mm * mode.S_mm
        result = Solver(replace(mode, Cp=(0, 0, c / 10))).solve()
        self.assertAlmostEqual(result.beta1_rad, pi / 2)
        self.assertAlmostEqual(result.i0_rad, 0)

    def test_simplified_forces_match_original_with_derived_angle(self):
        mode = replace(self.mode, gamma_deg=12)
        scale = mode.tau_p * mode.b1
        for beta1 in (0.25, 0.6, 1.2, pi / 2):
            with self.subTest(beta1=beta1):
                i0 = pi / 2 - beta1
                p1 = mode.a1 / (sin(beta1) * cos(i0))
                p2 = mode.h3_mm / (2 * tan(mode.gamma_rad + i0 - beta1))
                pxy = scale * (p1 * sin(i0 - beta1) + p2)
                pz = scale * (p1 * cos(i0 - beta1) + mode.h3_mm / 2)
                actual = Solver(mode).P_theor(beta1)
                expected = (pxy * sin(mode.phi_rad), pxy * cos(mode.phi_rad), pz)
                for a, e in zip(actual, expected):
                    self.assertAlmostEqual(a, e)

    def test_raises_when_no_root_matches_force(self):
        with self.assertRaises(NoCuttingRootError):
            Solver(self.mode).solve((0.6, 1))
