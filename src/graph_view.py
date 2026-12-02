"""Вкладка графиков: перебор параметра и отрисовка зависимостей."""

import tkinter as tk
from math import degrees
from tkinter import font, messagebox, ttk

import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from core.solver import NoCuttingRootError, Solver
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

        reference = ttk.LabelFrame(ctrl, text="Справочно по комбинации")
        reference.grid(row=4, column=0, columnspan=4, sticky="we", pady=(6, 0))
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
        box.grid(row=0, column=4, rowspan=5, sticky="ns", padx=(16, 0))
        self._field_vars = {}
        for r, (key, label) in enumerate(_FIELD_LABELS.items()):
            var = tk.BooleanVar(value=True)
            self._field_vars[key] = var
            ttk.Checkbutton(box, text=label, variable=var).grid(row=r, column=0, sticky="w")
        ttk.Button(box, text="Сброс", command=self._clear_fields).grid(
            row=len(self._field_vars), column=0, sticky="we", padx=4, pady=(6, 4)
        )

        ttk.Button(ctrl, text="Рассчитать", command=self._calculate).grid(
            row=5, column=0, columnspan=5, sticky="we", pady=(8, 0)
        )
        ttk.Button(ctrl, text="Обновить из БД", command=self.refresh).grid(
            row=6, column=0, columnspan=5, sticky="we", pady=(2, 0)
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
        if step <= 0 or v_max < v_min:
            messagebox.showwarning("Ошибка", "Шаг должен быть > 0, а До ≥ От")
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

        try:
            results = self._sweep(build_mode, param, values)
        except NoCuttingRootError:
            messagebox.showwarning(
                "Ошибка",
                "Не удалось подобрать угол сдвига β₁ — при таких данных расчёт "
                "не сходится.\n\nПроверьте данные комбинации: коэффициенты Cp|x|y|n, "
                "углы, предел прочности σв и связи между таблицами.",
            )
            return

        self._plot(results, param, selected)

    def _sweep(self, build_mode, param, values):
        results = []
        for val in values:
            r = Solver(build_mode(**{param: val})).solve()
            results.append(
                {
                    param: val,
                    "beta1_deg": degrees(r.beta1_rad),
                    "i0_deg": degrees(r.i0_rad),
                    "Px": r.P_theor[0],
                    "Py": r.P_theor[1],
                    "Pz": r.P_theor[2],
                    "P_len": r.len_theor,
                    "Px_exp": r.P_exp[0],
                    "Py_exp": r.P_exp[1],
                    "Pz_exp": r.P_exp[2],
                    "P_exp_len": r.len_exp,
                    "K_l": r.K_l,
                    "a_2": r.a_2,
                    "l_pk": r.l_pk,
                    "p1": r.p1,
                    "p2": r.p2,
                    "Pxy": r.Pxy,
                }
            )
        return results

    def _plot(self, results, param, selected):
        self._ax.clear()
        x = [r[param] for r in results]
        for key in selected:
            self._ax.plot(x, [r[key] for r in results], label=_FIELD_LABELS.get(key, key))
        xlabel = SCALAR_PARAMS.get(param, param)
        self._ax.set_xlabel(xlabel)
        self._ax.set_title(f"Зависимость от {xlabel}")
        self._ax.grid(True, alpha=0.3)
        self._ax.legend(
            loc="upper left", bbox_to_anchor=(1.01, 1), borderaxespad=0, fontsize=8
        )
        self._canvas.draw()
