"""Десктоп-редактор БД (Tkinter + TkSheet)."""

import json
import os
import re
import subprocess
import tkinter as tk
import traceback
import webbrowser
from tkinter import messagebox, ttk

import pandas as pd
import tksheet

from database import _base_dir, _connect, ensure_db
from repository import load_combination_references

_TABS = json.loads(
    (_base_dir() / "config" / "editor_tabs.json").read_text(encoding="utf-8")
)

_HUMAN_SQLITE = {
    "SQLITE_CONSTRAINT_UNIQUE": "Такое значение уже есть — дубликат",
    "SQLITE_CONSTRAINT_NOTNULL": "Не заполнено обязательное поле",
    "SQLITE_CONSTRAINT_CHECK": "Значение не проходит проверку",
    "SQLITE_CONSTRAINT_PRIMARYKEY": "Дубликат первичного ключа",
}

_HUMAN_ACTION = {
    "SQLITE_CONSTRAINT_UNIQUE": "Что сделать: укажите другое имя/значение или удалите уже существующую запись.",
    "SQLITE_CONSTRAINT_NOTNULL": "Что сделать: заполните это поле.",
    "SQLITE_CONSTRAINT_CHECK": "Что сделать: введите значение, допустимое для этого поля.",
    "SQLITE_CONSTRAINT_PRIMARYKEY": "Что сделать: укажите другое имя/значение или удалите уже существующую запись.",
}


def _fmt_val(val) -> str:
    if val is None:
        return "—"
    if isinstance(val, float):
        return f"{val:g}"
    return str(val)


def _format_row(tdef: dict, row) -> str:
    """Читабельное представление строки БД (без суррогатного id)."""
    labels = tdef.get("labels", {})
    parts = []
    for col in row.keys():
        if col == "id":
            continue
        parts.append(f"{labels.get(col, col)} = {_fmt_val(row[col])}")
    return ", ".join(parts)


def _human_error(e: Exception, tdef: dict, op: str | None = None, row=None) -> str:
    """Переводит типовые ошибки SQLite в понятный пользователю текст.

    ``op`` — какая операция вызвала ошибку ('insert' | 'update' | 'delete').
    Нужна, чтобы различить две противоположные причины FOREIGN KEY:
    ссылка на несуществующую запись (insert/update) и удаление записи,
    на которую ещё ссылаются (delete).
    """
    name = getattr(e, "sqlite_errorname", "")

    if name == "SQLITE_CONSTRAINT_FOREIGNKEY":
        if op == "delete":
            msg = "Эту запись удалить нельзя — на неё ссылаются другие таблицы.\n\n"
            if row is not None:
                msg += f"Запись: {_format_row(tdef, row)}\n\n"
            msg += (
                "Что сделать: сначала удалите или перенаправьте ссылающиеся записи "
                "в других вкладках, затем повторите."
            )
            return msg
        return (
            "Не удалось сохранить: ссылка на несуществующую запись.\n\n"
            "Что сделать: сначала создайте запись, на которую ссылаетесь "
            "(в соответствующей вкладке), затем выберите её и повторите."
        )

    # STRICT: несоответствие типа на уровне схемы (например, текст в числовой колонке)
    m_strict = re.search(
        r"cannot store (\w+) value in (\w+) column ([^.]+)\.([^\s]+)",
        str(e),
    )
    if m_strict:
        _bad, want, table, col = m_strict.groups()
        tlabel = tdef.get("label", table) if table == tdef.get("table") else table
        clabel = tdef.get("labels", {}).get(col, col)
        want_ru = "число" if want in ("REAL", "INTEGER") else "текст"
        return (
            f"Поле «{clabel}» (таблица «{tlabel}») ожидает {want_ru}, "
            "а получено значение другого типа.\n\n"
            "Что сделать: введите значение нужного типа."
        )

    base = _HUMAN_SQLITE.get(name)
    if not base:
        return str(e)

    detail = ""
    m = re.search(r"failed:\s*([^.]+)\.([^\s,]+)", str(e))
    if m:
        table, col = m.group(1), m.group(2)
        tlabel = tdef.get("label", table) if table == tdef.get("table") else table
        clabel = tdef.get("labels", {}).get(col, col)
        detail = f" — {tlabel}, поле «{clabel}»"

    action = _HUMAN_ACTION.get(name, "")
    parts = [f"{base}{detail}.", action]
    return "\n\n".join(p for p in parts if p)


# Операции, которые оставляем у пользователя. Убрано всё, что ломает
# фиксированную схему БД: правка заголовков/индексов, вставка/удаление/
# перемещение колонок, сортировка. Оставляем только правку ячеек и
# добавление/удаление строк (записей).
_EDIT_BINDINGS = (
    "single_select",
    "drag_select",
    "ctrl_click_select",
    "select_all",
    "column_select",
    "row_select",
    "arrowkeys",
    "edit_cell",
    "copy",
    "cut",
    "paste",
    "delete",
    "undo",
    "redo",
    "rc_insert_row",
    "rc_delete_row",
    "right_click_popup_menu",
    "rc_select",
    "column_width_resize",
    "row_height_resize",
    "double_click_column_resize",
    "double_click_row_resize",
)

# Русские подписи пунктов контекстного меню (у TkSheet они по умолчанию английские).
_MENU_LABELS = {
    "edit_cell_label": "Редактировать ячейку",
    "cut_label": "Вырезать",
    "copy_label": "Копировать",
    "copy_plain_label": "Копировать текст",
    "paste_label": "Вставить",
    "delete_label": "Очистить",
    "clear_contents_label": "Очистить содержимое",
    "undo_label": "Отменить",
    "redo_label": "Повторить",
    "insert_rows_above_label": "Вставить строку выше",
    "insert_rows_below_label": "Вставить строку ниже",
    "delete_rows_label": "Удалить строки",
    "insert_row_label": "Вставить строку",
}


_SWEEP_REFERENCE_COLUMNS = (
    ("Инструмент", 185),
    ("Материал заготовки", 150),
    ("Режим", 125),
    ("Исх. значение", 110),
    ("φ, °", 65),
    ("σв, МПа", 80),
)
_SWEEP_COLUMN_WIDTHS = {
    "combination_name": 140,
    "param": 100,
    "v_min": 65,
    "v_max": 65,
    "step": 65,
}


class EditorSheet(tksheet.Sheet):
    """TkSheet с дропдаунами, валидацией и подсветкой."""

    def __init__(
        self,
        parent,
        tdef: dict,
        data: list,
        headers: list,
        conn,
        names: dict[str, list[str]],
    ):
        labels = tdef.get("labels", {})
        is_sweep = tdef["table"] == "sweep_defaults"
        display = [labels.get(h, h) for h in headers]
        if is_sweep:
            display.extend(label for label, _ in _SWEEP_REFERENCE_COLUMNS)
        super().__init__(parent, headers=display, data=data)
        self.tdef = tdef
        self.headers = headers
        self._conn = conn
        self._orig = [list(row) for row in data]
        self._names = names
        self._changed = False
        self._on_change_cb = None
        self._references: dict[str, dict] = {}

        self.enable_bindings(*_EDIT_BINDINGS)
        self.set_options(**_MENU_LABELS)
        self._build_dropdowns()
        self._setup_validation()
        self.extra_bindings([("all_select_events", self._on_change)])
        self.pack(fill="both", expand=True)

        if is_sweep:
            first = len(headers)
            self.readonly_columns(list(range(first, len(display))))
            for c, (_, width) in enumerate(_SWEEP_REFERENCE_COLUMNS, start=first):
                self.highlight_columns(c, bg="#eeeeee", redraw=False)
                self.column_width(c, width=width, redraw=False)
            self.bind("<<SheetModified>>", self._on_sweep_modified)
            self.refresh_references()
        for c, header in enumerate(headers):
            width = _SWEEP_COLUMN_WIDTHS.get(header, 120) if is_sweep else 120
            self.column_width(c, width=width)

    def refresh_references(self):
        if self.tdef["table"] == "sweep_defaults":
            self._references = load_combination_references(self._conn)
            self._update_references()

    def _update_references(self):
        from scalar_params import format_scalar_value

        combination_col = self.headers.index("combination_name")
        param_col = self.headers.index("param")
        updated = False
        for r, row in enumerate(self.get_sheet_data()):
            name = row[combination_col] if combination_col < len(row) else ""
            param = row[param_col] if param_col < len(row) else ""
            info = self._references.get(name, {})
            values = (
                info.get("tool_name", "—"),
                info.get("material_name", "—"),
                info.get("regime_name", "—"),
                format_scalar_value(param, info.get(param)),
                _fmt_val(info.get("phi_deg")),
                _fmt_val(info.get("sigma")),
            )
            for c, value in enumerate(values, start=len(self.headers)):
                if c >= len(row) or row[c] != value:
                    self.set_cell_data(r, c, value, redraw=False)
                    updated = True
        if updated:
            self.set_refresh_timer(redraw=True)

    def _on_sweep_modified(self, event):
        self._update_references()
        self._on_change(event)

    def stored_rows(self):
        return self.get_sheet_data(only_columns=range(len(self.headers)))

    def _build_dropdowns(self):
        fk = self.tdef.get("fk_cols", {})
        enum = self.tdef.get("enum_cols", {})
        for ci, cn in enumerate(self.headers):
            if cn in fk:
                opts = self._names.get(fk[cn], ["—"])
                self.dropdown_column(ci, values=opts, edit_data=False, default_value="")
            elif cn in enum:
                self.dropdown_column(ci, values=enum[cn], edit_data=False, default_value="")
            elif cn == "param" and self.tdef["table"] == "sweep_defaults":
                from scalar_params import SCALAR_PARAMS

                self.dropdown_column(
                    ci, values=list(SCALAR_PARAMS), edit_data=False, default_value=""
                )

    def _setup_validation(self):
        types = {
            r[1]: r[2]
            for r in self._conn.execute(
                f"PRAGMA table_info('{self.tdef['table']}')"
            ).fetchall()
        }
        headers = self.headers

        def validate(event_data):
            new_value = event_data.value
            # Реальный (data) индекс колонки. При одиночном вводе он есть в
            # event_data.data (ключ — (row, data_col)); при массовых операциях
            # (вставка из буфера, замена) data пуст, а event_data.column — это
            # отображаемый индекс, который при скрытом id не совпадает с data.
            data_col = None
            for key in getattr(event_data, "data", None) or {}:
                if isinstance(key, tuple) and len(key) == 2:
                    data_col = key[1]
                    break
            if data_col is None and event_data.column is not None:
                data_col = self.MT.datacn(event_data.column)
            cn = headers[data_col] if data_col is not None and data_col < len(headers) else ""
            if types.get(cn) in ("REAL", "INTEGER"):
                if new_value not in ("", None):
                    try:
                        float(new_value)
                    except (ValueError, TypeError):
                        return None
            return new_value

        self.edit_validation(validate)

    def _on_change(self, event=None):
        cur = self.stored_rows()
        changed = len(cur) != len(self._orig)
        for r, (row, original) in enumerate(zip(cur, self._orig)):
            for c, (value, old_value) in enumerate(zip(row, original)):
                if str(value) != str(old_value):
                    self.highlight(r, c, bg="#fff3cd")
                    changed = True
                else:
                    self.dehighlight(r, c)
        if changed != self._changed:
            self._changed = changed
            if self._on_change_cb is not None:
                self._on_change_cb()
        return changed

    def set_on_change(self, cb):
        self._on_change_cb = cb

    @property
    def changed(self) -> bool:
        return self._changed

    def set_names(self, names: dict[str, list[str]]):
        self._names = names
        # обновить значения дропдаунов FK-колонок без перезапуска программы
        fk = self.tdef.get("fk_cols", {})
        for ci, cn in enumerate(self.headers):
            if cn in fk:
                opts = self._names.get(fk[cn], ["—"])
                self.dropdown_column(
                    ci, values=opts, edit_data=False, default_value="", redraw=False
                )
        self.redraw()

    def reset_origin(self):
        self._orig = self.stored_rows()
        self._changed = False
        # после успешного сохранения/перезагрузки убрать жёлтую подсветку изменений
        self.dehighlight_all(
            cells=True, rows=False, columns=False, header=False, index=False
        )


class TableTab(ttk.Frame):
    """Вкладка с таблицей."""

    def __init__(self, parent, tdef: dict, conn, names: dict[str, list[str]]):
        super().__init__(parent)
        self.tdef = tdef
        self.table = tdef["table"]
        self._conn = conn

        df = pd.read_sql_query(f"SELECT * FROM {self.table}", conn)
        # id — служебный (скрытый) столбец. Сохраняем его, чтобы точно сопоставлять
        # строки при переименовании/удалении (не по позиции, а по id).
        self._id_idx = df.columns.get_loc("id") if "id" in df.columns else None
        self._headers = list(df.columns)

        self.sheet = EditorSheet(
            self, tdef, df.values.tolist(), self._headers, conn, names
        )
        if self._id_idx is not None:
            self.sheet.hide_columns(
                columns={self._id_idx}, data_indexes=True, redraw=False
            )

    def set_names(self, names):
        self.sheet.set_names(names)

    def save(self) -> bool:
        # Зафиксировать незакрытую правку в ячейке, иначе get_sheet_data()
        # вернёт старое значение и изменение потеряется.
        self.sheet.close_text_editor(set_data=True)
        data = self.sheet.stored_rows()
        cur = self._conn.cursor()

        id_idx = self._id_idx
        data_cols = [c for i, c in enumerate(self._headers) if i != id_idx]
        ph = ", ".join("?" for _ in data_cols)
        names_sql = ", ".join(data_cols)
        set_sql = ", ".join(f"{c} = ?" for c in data_cols)

        existing_ids = {
            r[0] for r in cur.execute(f"SELECT id FROM {self.table}").fetchall()
        }
        seen_ids: set[int] = set()
        new_ids: list[tuple[int, int]] = []
        op = "insert"
        delete_row = None

        try:
            for ri, row in enumerate(data):
                rid = row[id_idx] if id_idx is not None and id_idx < len(row) else None
                vals = tuple(
                    (row[i] if i < len(row) else "")
                    for i in range(len(self._headers))
                    if i != id_idx
                )
                if rid in ("", None):
                    op = "insert"
                    cur.execute(
                        f"INSERT INTO {self.table} ({names_sql}) VALUES ({ph})", vals
                    )
                    new_ids.append((ri, cur.lastrowid))
                else:
                    op = "update"
                    cur.execute(
                        f"UPDATE {self.table} SET {set_sql} WHERE id = ?",
                        vals + (int(rid),),
                    )
                    seen_ids.add(int(rid))
            for db_id in existing_ids - seen_ids:
                op = "delete"
                delete_row = cur.execute(
                    f"SELECT * FROM {self.table} WHERE id = ?", (db_id,)
                ).fetchone()
                cur.execute(f"DELETE FROM {self.table} WHERE id = ?", (db_id,))
            self._conn.commit()
            # Синхронизировать id вставленных строк в таблице, иначе повторное
            # сохранение вставит их повторно (id в листе всё ещё пустой).
            for ri, new_id in new_ids:
                if id_idx is not None:
                    self.sheet.set_cell_data(ri, id_idx, new_id, redraw=False)
            self.sheet.reset_origin()
            return True
        except Exception as e:
            self._conn.rollback()
            traceback.print_exc()
            messagebox.showwarning(
                "Ошибка",
                _human_error(
                    e, self.tdef, op, row=(delete_row if op == "delete" else None)
                ),
            )
            return False

    def reload(self):
        df = pd.read_sql_query(f"SELECT * FROM {self.table}", self._conn)
        self._id_idx = df.columns.get_loc("id") if "id" in df.columns else None
        self._headers = list(df.columns)
        self.sheet.set_sheet_data(
            df.values.tolist(), reset_col_positions=self.table != "sweep_defaults"
        )
        if self._id_idx is not None:
            self.sheet.hide_columns(
                columns={self._id_idx}, data_indexes=True, redraw=False
            )
        self.sheet.refresh_references()
        self.sheet.reset_origin()

    def set_on_change(self, cb):
        self.sheet.set_on_change(cb)

    @property
    def changed(self) -> bool:
        return self.sheet.changed


class DBEditor:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Редактор БД")
        self.root.geometry("1200x800")
        self._dot = self._make_dot()

        ensure_db()
        # graph_view через scalar_params читает схему БД при импорте.
        from graph_view import GraphTab

        self._conn = _connect()
        self._notebook = ttk.Notebook(self.root)

        # Кнопки вверху + горячие клавиши
        btn = ttk.Frame(self.root)
        btn.pack(fill="x", padx=5, pady=(5, 0))
        ttk.Button(
            btn, text="Применить изменения (Ctrl+S)", command=self._save
        ).pack(side="left", padx=5, pady=5)
        ttk.Button(btn, text="Отменить (Ctrl+R)", command=self._reload).pack(
            side="left", padx=5, pady=5
        )
        ttk.Button(btn, text="Руководство", command=self._open_guide).pack(
            side="right", padx=5, pady=5
        )

        self._notebook.pack(fill="both", expand=True)

        names = self._load_names()
        self._tabs: dict[str, TableTab] = {}
        for i, tdef in enumerate(_TABS):
            tab = TableTab(self._notebook, tdef, self._conn, names)
            self._notebook.add(tab, text=tdef["label"])
            self._tabs[tdef["table"]] = tab
            tab.set_on_change(lambda idx=i: self._refresh_tab_indicator(idx))

        # Вкладка графиков — добавляем последней, чтобы индексы таблиц (0..len(_TABS)-1)
        # не сдвинулись и не сломали _current()/_refresh_tab_indicator().
        self._graph_tab = GraphTab(self._notebook, self._conn)
        self._notebook.add(self._graph_tab, text="Графики")

        self._notebook.bind("<<NotebookTabChanged>>", self._on_tab_change)

        # Горячие клавиши (работают независимо от того, какой виджет в фокусе)
        self.root.bind_all("<Control-s>", lambda e: self._save())
        self.root.bind_all("<Control-r>", lambda e: self._reload())

    def _make_dot(self) -> tk.PhotoImage:
        size = 11
        img = tk.PhotoImage(master=self.root, width=size, height=size)
        img.put("#f1c40f", to=(0, 0, size, size))  # жёлтая заливка
        cx = cy = (size - 1) / 2.0
        r = size / 2.0 - 0.5
        for y in range(size):
            for x in range(size):
                if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
                    img.transparency_set(x, y, True)  # фон вне круга — прозрачный
        return img

    def _load_names(self):
        tables = {
            "tools": "tools",
            "materials": "materials",
            "tool_materials": "tool_materials",
            "regimes": "regimes",
            "combinations": "combinations",
        }
        return {
            a: [
                r[0]
                for r in self._conn.execute(
                    f"SELECT name FROM {t} ORDER BY id"
                ).fetchall()
            ]
            for a, t in tables.items()
        }

    def _current(self) -> TableTab | None:
        idx = self._notebook.index(self._notebook.select())
        tdef = _TABS[idx] if idx < len(_TABS) else None
        return self._tabs.get(tdef["table"]) if tdef else None

    def _save(self):
        tab = self._current()
        if tab and tab.save():
            names = self._load_names()
            for t in self._tabs.values():
                # Перечитать данные остальных вкладок, чтобы отразить каскад
                # (ON UPDATE CASCADE) после переименования первичного ключа.
                if t is not tab:
                    t.reload()
                t.set_names(names)
            self._refresh_tab_indicator(self._notebook.index(self._notebook.select()))
            self._graph_tab.refresh()

    def _reload(self):
        tab = self._current()
        if tab:
            tab.reload()
            self._refresh_tab_indicator(self._notebook.index(self._notebook.select()))

    def _open_guide(self):
        path = _base_dir() / "docs" / "guide.md"
        if not path.is_file():
            messagebox.showwarning("Руководство", f"Файл руководства не найден:\n{path}")
            return

        try:
            if os.name == "nt":
                try:
                    os.startfile(path)
                except OSError as exc:
                    if exc.winerror != 1155:  # Нет приложения, связанного с .md.
                        raise
                    subprocess.Popen(["notepad.exe", str(path)])
            elif not webbrowser.open(path.as_uri()):
                raise OSError("Не удалось запустить браузер")
        except OSError as exc:
            messagebox.showwarning("Руководство", f"Не удалось открыть {path}:\n{exc}")

    def _refresh_tab_indicator(self, idx):
        if idx < len(_TABS):
            tab = self._tabs.get(_TABS[idx]["table"])
            if tab:
                self._notebook.tab(
                    idx,
                    text=_TABS[idx]["label"],
                    image=self._dot if tab.changed else "",
                    compound="right",
                )

    def _on_tab_change(self, event=None):
        self._refresh_tab_indicator(self._notebook.index(self._notebook.select()))

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    DBEditor().run()
