"""Вкладка графиков: перебор параметра и отрисовка зависимостей."""

import tkinter as tk
from collections.abc import Sequence
from itertools import cycle
from math import degrees, isfinite, nan
from tkinter import font, messagebox, ttk

import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from core.base import Vec3float, vec3len
from core.solver import CuttingResult, Solver
from repository import (
    MODE_INPUTS,
    load_combination_references,
    load_mode_builder,
    load_sweep_defaults,
)
from scalar_params import SCALAR_PARAMS, format_scalar_value

RESULT_FIELDS = {
    "Силы (теор)": {
        "Px": "Px теор, Н",
        "Py": "Py теор, Н",
        "Pz": "Pz теор, Н",
        "P_len": "|P| теор, Н",
    },
    "Силы (эксп)": {
        "Px_exp": "Px эксп, Н",
        "Py_exp": "Py эксп, Н",
        "Pz_exp": "Pz эксп, Н",
        "P_exp_len": "|P| эксп, Н",
    },
    "Углы": {"beta1_deg": "β₁, °", "i0_deg": "i₀, °"},
    "Геометрия стружки": {"K_l": "K_l", "a_2": "a_2, мм", "l_pk": "l_pk, мм"},
    "Промежуточные": {"p1": "p₁", "p2": "p₂", "Pxy": "Pxy, Н"},
}

_FIELD_LABELS = {k: lab for group in RESULT_FIELDS.values() for k, lab in group.items()}
_BRANCH_MODES = ("Ветвь от нулевого износа", "Все ветви")


def _experimental_values(force: Vec3float) -> dict[str, float]:
    return {
        "Px_exp": force[0], "Py_exp": force[1], "Pz_exp": force[2],
        "P_exp_len": vec3len(force),
    }


def _theoretical_values(r: CuttingResult) -> dict[str, float]:
    return {
        "beta1_deg": degrees(r.beta1_rad),
        "i0_deg": degrees(r.i0_rad),
        "Px": r.P_theor[0],
        "Py": r.P_theor[1],
        "Pz": r.P_theor[2],
        "P_len": r.len_theor,
        "K_l": r.K_l,
        "a_2": r.a_2,
        "l_pk": r.l_pk,
        "p1": r.p1,
        "p2": r.p2,
        "Pxy": r.Pxy,
    }


class GraphTab(ttk.Frame):
    def __init__(self, parent, conn):
        super().__init__(parent)
        self._conn = conn
        self._mode_builders = {}
        self._last_error = ""

        self._build_controls()
        self._build_plot()
        self.refresh()

    # ── построение UI ──

    def _build_controls(self):
        ctrl = ttk.Frame(self)
        ctrl.pack(side="top", fill="x", padx=8, pady=6)

        ttk.Label(ctrl, text="Комбинация").grid(row=0, column=0, sticky="w", pady=2)
        self._combo = ttk.Combobox(ctrl, state="readonly")
        self._combo.grid(row=0, column=1, columnspan=3, sticky="we", padx=(4, 0), pady=2)
        self._combo.bind("<<ComboboxSelected>>", lambda e: self._on_combo())

        ttk.Label(ctrl, text="Параметр").grid(row=1, column=0, sticky="w", pady=2)
        self._param = ttk.Combobox(ctrl, state="readonly")
        self._param.grid(row=1, column=1, columnspan=3, sticky="we", padx=(4, 0), pady=2)
        self._param.bind("<<ComboboxSelected>>", lambda e: self._on_param())

        ttk.Label(ctrl, text="От").grid(row=2, column=0, sticky="w", pady=2)
        self._v_min = tk.StringVar()
        ttk.Entry(ctrl, textvariable=self._v_min, width=12).grid(
            row=2, column=1, sticky="w", padx=(4, 0), pady=2
        )
        ttk.Label(ctrl, text="До").grid(row=2, column=2, sticky="w", padx=(12, 4), pady=2)
        self._v_max = tk.StringVar()
        ttk.Entry(ctrl, textvariable=self._v_max, width=12).grid(
            row=2, column=3, sticky="w", pady=2
        )

        ttk.Label(ctrl, text="Шаг").grid(row=3, column=0, sticky="w", pady=2)
        self._step = tk.StringVar()
        ttk.Entry(ctrl, textvariable=self._step, width=12).grid(
            row=3, column=1, sticky="w", padx=(4, 0), pady=2
        )

        ttk.Label(ctrl, text="Ветви β₁").grid(row=4, column=0, sticky="w", pady=2)
        self._branch_mode = ttk.Combobox(ctrl, state="readonly", values=_BRANCH_MODES)
        self._branch_mode.current(0)
        self._branch_mode.grid(row=4, column=1, columnspan=3, sticky="we", padx=(4, 0))

        reference = ttk.LabelFrame(ctrl, text="Справочно по комбинации")
        reference.grid(row=5, column=0, columnspan=4, sticky="we", pady=(6, 0))
        self._reference_text = tk.StringVar()
        self._reference_font = font.nametofont("TkDefaultFont", root=self).copy()
        size = self._reference_font.cget("size")
        self._reference_font.configure(size=size + (3 if size > 0 else -3))
        ttk.Label(
            reference,
            textvariable=self._reference_text,
            font=self._reference_font,
            justify="left",
            wraplength=600,
        ).pack(anchor="w", padx=6, pady=4)

        box = ttk.LabelFrame(ctrl, text="Величины на графике")
        box.grid(row=0, column=4, rowspan=6, sticky="ns", padx=(16, 0))
        self._field_vars = {}
        for r, (key, label) in enumerate(_FIELD_LABELS.items()):
            var = tk.BooleanVar(value=True)
            self._field_vars[key] = var
            ttk.Checkbutton(box, text=label, variable=var).grid(row=r, column=0, sticky="w")
        ttk.Button(box, text="Сброс", command=self._clear_fields).grid(
            row=len(self._field_vars), column=0, sticky="we", padx=4, pady=(6, 4)
        )

        ttk.Button(ctrl, text="Рассчитать", command=self._calculate).grid(
            row=6, column=0, columnspan=5, sticky="we", pady=(8, 0)
        )
        ttk.Button(ctrl, text="Обновить из БД", command=self.refresh).grid(
            row=7, column=0, columnspan=5, sticky="we", pady=(2, 0)
        )

        ctrl.columnconfigure(1, weight=1)

    def _clear_fields(self):
        for var in self._field_vars.values():
            var.set(False)

    def _build_plot(self):
        self._figure = Figure(figsize=(6, 4), dpi=100, layout="constrained")
        self._ax = self._figure.add_subplot(111)
        self._canvas = FigureCanvasTkAgg(self._figure, master=self)
        self._canvas.get_tk_widget().pack(fill="both", expand=True)

    # ── данные ──

    def refresh(self):
        name = self._combo.get()
        self._references = load_combination_references(self._conn)
        self._sweeps = load_sweep_defaults(self._conn)
        self._mode_builders = {}
        self._combo["values"] = list(self._references)
        if name in self._references:
            self._on_combo(self._param.get())
        else:
            self._combo.set(next(iter(self._references), ""))
            self._on_combo()

    def _mode_builder(self):
        """Загрузить исходные данные комбинации один раз до обновления из БД."""
        name = self._combo.get()
        if not name:
            return None
        if name not in self._mode_builders:
            try:
                self._mode_builders[name] = load_mode_builder(self._conn, name)
            except Exception as e:  # noqa: BLE001 — показываем пользователю
                self._mode_builders[name] = None
                self._last_error = f"{name}: {e}"
        return self._mode_builders[name]

    def _on_combo(self, preferred_param=""):
        name = self._combo.get()
        configured = self._sweeps.get(name, {})
        choices = (configured or SCALAR_PARAMS) if name else ()
        available = [p for p in choices if p in MODE_INPUTS]
        self._param["values"] = available
        if preferred_param in available:
            self._param.set(preferred_param)
        else:
            self._param.set(next(iter(available), ""))
        self._on_param()

    def _update_reference(self, name, param):
        info = self._references.get(name)
        if info is None:
            self._reference_text.set("Выберите комбинацию")
            return
        phi = format_scalar_value("phi_deg", info["phi_deg"])
        sigma = format_scalar_value("sigma", info["sigma"])
        base = format_scalar_value(param, info.get(param))
        self._reference_text.set(
            f"Инструмент: {info['tool_name']}\n"
            f"Материал заготовки: {info['material_name']}\n"
            f"Режим: {info['regime_name']}\n"
            f"φ: {phi}   ·   σв: {sigma}\n"
            f"Исходное значение параметра: {base}"
        )

    def _on_param(self):
        name = self._combo.get()
        param = self._param.get()

        self._update_reference(name, param)
        build_mode = self._mode_builder() if name and param else None
        if build_mode is None:
            self._v_min.set("")
            self._v_max.set("")
            self._step.set("")
            return
        base = getattr(build_mode(), param)
        cfg = self._sweeps.get(name, {}).get(param, {})
        v_min = cfg.get("v_min", base)
        v_max = cfg.get("v_max", base)
        step = cfg.get("step") or max((v_max - v_min) / 20, 1e-6)
        self._v_min.set(f"{v_min:g}")
        self._v_max.set(f"{v_max:g}")
        self._step.set(f"{step:g}")

    # ── расчёт и отрисовка ──

    def _calculate(self):
        name = self._combo.get()
        param = self._param.get()
        if not name or not param:
            messagebox.showwarning("Ошибка", "Выберите комбинацию и параметр")
            return
        try:
            v_min = float(self._v_min.get())
            v_max = float(self._v_max.get())
            step = float(self._step.get())
        except ValueError:
            messagebox.showwarning("Ошибка", "От/До/Шаг должны быть числами")
            return
        if not all(map(isfinite, (v_min, v_max, step))) or step <= 0 or v_max < v_min:
            messagebox.showwarning("Ошибка", "Нужны конечные числа, шаг > 0 и До ≥ От")
            return

        build_mode = self._mode_builder()
        if build_mode is None:
            messagebox.showwarning(
                "Ошибка",
                f"Не удалось загрузить комбинацию «{name}» — проверьте связи в таблицах.\n\n"
                f"{self._last_error}",
            )
            return
        values = []
        v = v_min
        while v <= v_max + 1e-9 and len(values) < 500:
            values.append(v)
            v += step
        if not values:
            messagebox.showwarning("Ошибка", "Пустой диапазон")
            return

        selected = [k for k, var in self._field_vars.items() if var.get()]
        if not selected:
            messagebox.showwarning("Ошибка", "Выберите хотя бы одну величину")
            return

        show_all = self._branch_mode.current() == 1
        points = self._sweep(build_mode, param, values, show_all)
        self._plot(param, values, points, selected, show_all)

    def _sweep(self, build_mode, param, values, show_all):
        points = []
        join_wear_limit = param == "h3_mm" and any(val > 0 for val in values)
        for val in values:
            mode = build_mode(**{param: val})
            experimental, branches = {}, {}
            if all(isfinite(x) and x > 0 for x in (mode.T_mm, mode.S_mm, mode.V_m_min)):
                solver = Solver(mode)
                try:
                    candidate = _experimental_values(solver.P_exp())
                    if all(map(isfinite, candidate.values())):
                        experimental = candidate
                except ArithmeticError:
                    pass  # Вне численного диапазона эмпирической формулы.

                # При φ = 0 или 180° не определена ширина среза, а при γ = ±90°
                # не определена геометрия стружки. Эмпирическая сила от этого не зависит.
                if (experimental and 0 < mode.phi_deg < 180 and -90 < mode.gamma_deg < 90
                        and isfinite(mode.sigma) and mode.sigma > 0
                        and isfinite(mode.h3_mm) and mode.h3_mm >= 0):
                    try:
                        if show_all:
                            branches = solver.solve_branches(join_wear_limit=join_wear_limit)
                        elif (result := solver.solve_from_zero_wear()) is not None:
                            side = solver.branch_side(result.beta1_rad, join_wear_limit=join_wear_limit)
                            branches = {(side, False, 1): result}
                    except ArithmeticError:
                        pass  # Оставляем разрыв при переполнении теоретической формулы.
            points.append((experimental, {key: _theoretical_values(r) for key, r in branches.items()}))
        return points

    def _plot(self, param, values, points, selected, show_all):
        self._ax.clear()
        branches = sorted({key for _, available in points for key in available})
        line_styles = ("-", "--", ":", "-.") if show_all else ("-",)
        styles = dict(zip(branches, cycle(line_styles)))
        empirical_fields = RESULT_FIELDS["Силы (эксп)"]
        colors = cycle(matplotlib.rcParams["axes.prop_cycle"].by_key()["color"])
        for key in selected:
            color = next(colors)
            label = _FIELD_LABELS[key]
            if key in empirical_fields:
                self._ax.plot(values, [exp.get(key, nan) for exp, _ in points], color=color, label=label)
                continue
            for i, branch in enumerate(branches):
                self._ax.plot(
                    values,
                    [available.get(branch, {}).get(key, nan) for _, available in points],
                    color=color, linestyle=styles[branch], marker=".",
                    label=label if i == 0 else "_nolegend_",
                )

        extra_legend = []
        show_theory = any(key not in empirical_fields for key in selected)
        if show_all and show_theory:
            for branch, style in styles.items():
                side, rising, index = branch
                if side == -1:
                    caption = "Без износа"
                else:
                    caption = "До полюса" if side == 0 else "После полюса"
                    caption += " ↑" if rising else " ↓"
                    if index > 1:
                        caption += f" ({index})"
                extra_legend.append(Line2D([], [], color="0.35", linestyle=style, label=caption))
        note = ""
        if show_theory and not branches:
            note = "Нет решений на выбранных ветвях"
        elif show_theory and any(not available for _, available in points):
            note = "Пропуски: недопустимые параметры или нет решения на ветви"
        elif any(key in empirical_fields for key in selected) and any(not exp for exp, _ in points):
            note = "Пропуски: эмпирический расчёт не определён"
        self._finish_plot(param, note, extra_legend)

    def _finish_plot(self, param: str, note: str = "", extra_legend: Sequence[Line2D] = ()):
        xlabel = SCALAR_PARAMS.get(param) or param
        self._ax.set_xlabel(xlabel)
        title = f"Зависимость от {xlabel}"
        self._ax.set_title(f"{title}\n{note}" if note else title)
        self._ax.grid(True, alpha=0.3)
        handles, labels = self._ax.get_legend_handles_labels()
        if handles or extra_legend:
            self._ax.legend(
                [*handles, *extra_legend], [*labels, *(h.get_label() for h in extra_legend)],
                loc="upper left", bbox_to_anchor=(1.01, 1), borderaxespad=0, fontsize=8,
                ncols=2 if len(handles) + len(extra_legend) > 12 else 1,
            )
        self._canvas.draw()
