import argparse
import os
import stat
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from generator import (GeneratorSettings, generate_ddl_for_table, generate_master_workflow_xml,
                       generate_process_sql, generate_stage_xml, generate_workflow_xml,
                       load_source_tables)

STAGES = ("SRC", "DLT", "TGT")

_NAV_KEYS = ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next",
             "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
             "Meta_L", "Meta_R")


def build_process_ids(tables, start_id):
    """Один начальный ID: SRC=n, DLT=n+1, TGT=n+2, следующая таблица n+3 ..."""
    text = str("" if start_id is None else start_id).strip()
    if not text.isdigit():
        return {}
    base = int(text)
    parsed = {}
    offset = 0
    for table in tables:
        key = table.table.strip().upper()
        for stage in STAGES:
            parsed[(key, stage)] = base + offset
            offset += 1
    return parsed


def _enable_paste(widget):
    """Вставка из буфера по Ctrl+V и Cmd+V работает на любом виджете ввода."""
    def paste(event):
        try:
            text = widget.clipboard_get()
        except tk.TclError:
            return "break"
        try:
            widget.delete("sel.first", "sel.last")
        except tk.TclError:
            pass
        widget.insert("insert", text)
        return "break"
    for sequence in ("<Control-v>", "<Control-V>", "<Command-v>", "<Command-V>"):
        widget.bind(sequence, paste)


def _remove_tree(path):
    if not os.path.isdir(path):
        return True
    try:
        for root, dirs, files in os.walk(path, topdown=False):
            os.chmod(root, os.stat(root).st_mode | stat.S_IWRITE)
            for name in files:
                target = os.path.join(root, name)
                os.chmod(target, os.stat(target).st_mode | stat.S_IWRITE)
                os.remove(target)
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(path)
        return True
    except OSError:
        return False


def clean_schema_dirs(out_dir, targets, log):
    cleaned = set()
    for table in targets:
        schema_dir = os.path.join(out_dir, table.schema or "UNKNOWN")
        key = os.path.normcase(os.path.abspath(schema_dir))
        if key in cleaned:
            continue
        cleaned.add(key)
        for sub in ("xml", "ddl"):
            path = os.path.join(schema_dir, sub)
            if not os.path.isdir(path):
                continue
            removed = False
            for _ in range(3):
                if _remove_tree(path):
                    removed = True
                    break
                time.sleep(0.4)
            if removed:
                log("Очищено: {}".format(path))
            else:
                log("[ОШИБКА] Не удалось очистить: {}".format(path))


def generate_tables(excel_path, out_dir, settings, table_names=None, log=None,
                    generate_mappings=True, generate_ddl=True, generate_workflow=True,
                    generate_master=True, write_process_sql=True, clean_output=False):
    log = log or (lambda message: None)
    tables = load_source_tables(excel_path)
    if not tables:
        log("В файле не найдено таблиц для генерации.")
        return []
    targets = [t for t in tables if table_names is None or t.table in table_names]
    if not targets:
        log("Ни одна таблица не выбрана для генерации.")
        return []
    if clean_output:
        clean_schema_dirs(out_dir, targets, log)
    written = []
    for table in targets:
        xml_dir = os.path.join(out_dir, table.schema or "UNKNOWN", "xml")
        ddl_dir = os.path.join(out_dir, table.schema or "UNKNOWN", "ddl")
        if generate_mappings or generate_workflow:
            os.makedirs(xml_dir, exist_ok=True)
        if generate_ddl:
            os.makedirs(ddl_dir, exist_ok=True)
        if generate_mappings:
            for stage in STAGES:
                warnings = []
                try:
                    xml_text = generate_stage_xml(table, stage, settings, warnings=warnings)
                    out_path = os.path.join(xml_dir, table.mapping_name_for(stage) + ".XML")
                    with open(out_path, "wb") as stream:
                        stream.write(xml_text.encode("utf-8"))
                except Exception as exc:
                    log("[ОШИБКА] {} ({}): {}".format(table.table, stage, exc))
                    continue
                log("Создан: {}".format(out_path))
                for warning in warnings:
                    log("[ВНИМАНИЕ] {} ({}): {}".format(table.table, stage, warning))
                written.append(out_path)
        if generate_ddl:
            for ddl_file_name, ddl_text in generate_ddl_for_table(table, settings).items():
                try:
                    ddl_path = os.path.join(ddl_dir, ddl_file_name)
                    with open(ddl_path, "wb") as stream:
                        stream.write(ddl_text.encode("utf-8"))
                except Exception as exc:
                    log("[ОШИБКА] {} (DDL {}): {}".format(table.table, ddl_file_name, exc))
                    continue
                log("Создан: {}".format(ddl_path))
                written.append(ddl_path)
        if generate_workflow:
            warnings = []
            try:
                os.makedirs(xml_dir, exist_ok=True)
                wf_text = generate_workflow_xml(table, settings, warnings=warnings)
                wf_name = settings.workflow_name or "wf_" + table.workflow_stem
                wf_path = os.path.join(xml_dir, wf_name + ".XML")
                with open(wf_path, "wb") as stream:
                    stream.write(wf_text.encode("utf-8"))
            except Exception as exc:
                log("[ОШИБКА] {} (WORKFLOW): {}".format(table.table, exc))
                continue
            log("Создан: {}".format(wf_path))
            written.append(wf_path)
    if generate_master and generate_workflow and targets:
        schema_order = []
        by_schema = {}
        for table in targets:
            key = table.schema.strip().upper()
            if key not in by_schema:
                by_schema[key] = []
                schema_order.append(key)
            by_schema[key].append(table)
        for schema in schema_order:
            schema_tables = by_schema[schema]
            warnings = []
            try:
                xml_dir = os.path.join(out_dir, schema_tables[0].schema or "UNKNOWN", "xml")
                os.makedirs(xml_dir, exist_ok=True)
                wf_text = generate_master_workflow_xml(schema_tables, settings, warnings=warnings)
                wf_name = settings.master_workflow_name or "wf_load_prm_ODS_" + schema
                wf_path = os.path.join(xml_dir, wf_name + ".XML")
                with open(wf_path, "wb") as stream:
                    stream.write(wf_text.encode("utf-8"))
            except Exception as exc:
                log("[ОШИБКА] (управляющий поток {}): {}".format(schema, exc))
                continue
            log("Создан: {}".format(wf_path))
            for warning in warnings:
                log("[ВНИМАНИЕ] (управляющий поток {}): {}".format(schema, warning))
            written.append(wf_path)
    if write_process_sql and targets:
        sql_text = generate_process_sql(targets, settings)
        if sql_text:
            schemas = sorted({t.schema.strip().upper() or "UNKNOWN" for t in targets})
            sql_dir = os.path.join(out_dir, "+".join(schemas), "sql")
            os.makedirs(sql_dir, exist_ok=True)
            sql_path = os.path.join(sql_dir, "dwh_process.sql")
            with open(sql_path, "wb") as stream:
                stream.write(sql_text.encode("utf-8"))
            log("Создан: {}".format(sql_path))
            written.append(sql_path)
    return written


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Генератор потоков PowerCenter")
        self.geometry("960x640")
        self.excel_var = tk.StringVar()
        self.out_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Desktop"))
        self.tables = []
        self.checked = set()
        self.process_ids = {}
        self.process_start = None
        self.mappings_var = tk.BooleanVar(value=True)
        self.ddl_var = tk.BooleanVar(value=True)
        self.workflow_var = tk.BooleanVar(value=True)
        self.process_sql_var = tk.BooleanVar(value=True)
        self.clean_var = tk.BooleanVar(value=True)
        container = ttk.Frame(self, padding=8)
        container.pack(fill=tk.BOTH, expand=True)
        files = ttk.LabelFrame(container, text="Файлы", padding=8)
        files.pack(fill=tk.X)
        ttk.Label(files, text="Файл Excel:").grid(row=0, column=0, sticky=tk.W)
        excel_entry = ttk.Entry(files, textvariable=self.excel_var)
        _enable_paste(excel_entry)
        excel_entry.grid(row=0, column=1, sticky=tk.EW, padx=4)
        ttk.Button(files, text="Обзор…", command=self._choose_excel).grid(row=0, column=2)
        ttk.Label(files, text="Каталог вывода:").grid(row=1, column=0, sticky=tk.W)
        out_entry = ttk.Entry(files, textvariable=self.out_var)
        _enable_paste(out_entry)
        out_entry.grid(row=1, column=1, sticky=tk.EW, padx=4)
        ttk.Button(files, text="Обзор…", command=self._choose_out).grid(row=1, column=2)
        files.columnconfigure(1, weight=1)
        tables_frame = ttk.LabelFrame(container, text="Таблицы", padding=8)
        tables_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        columns = ("system", "db", "schema", "table", "inc", "src")
        self.tree = ttk.Treeview(tables_frame, columns=columns, show="tree headings", selectmode="none")
        self.tree.heading("#0", text="✓")
        self.tree.column("#0", width=36, stretch=False)
        for column, title, width, stretch in [
            ("system", "СИ", 170, True),
            ("db", "БД", 70, False),
            ("schema", "Схема", 90, True),
            ("table", "Таблица", 150, True),
            ("inc", "Инкрементальная таблица", 210, True),
            ("src", "SRC-имя", 210, True),
        ]:
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, stretch=stretch)
        scroll = ttk.Scrollbar(tables_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        scroll.grid(row=0, column=1, sticky=tk.NS)
        tables_frame.rowconfigure(0, weight=1)
        tables_frame.columnconfigure(0, weight=1)
        self.tree.bind("<Button-1>", self._on_click)
        buttons = ttk.Frame(container)
        buttons.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(buttons, text="Загрузить таблицы из Excel", command=self._load_tables).pack(side=tk.LEFT)
        ttk.Checkbutton(buttons, text="Маппинги (XML)", variable=self.mappings_var).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Checkbutton(buttons, text="DDL-скрипты", variable=self.ddl_var).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Checkbutton(buttons, text="Поток (workflow)", variable=self.workflow_var).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Checkbutton(buttons, text="SQL DWH_PROCESS", variable=self.process_sql_var).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Checkbutton(buttons, text="Очищать папки схем перед генерацией", variable=self.clean_var).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(buttons, text="Сгенерировать", command=self._generate).pack(side=tk.LEFT, padx=8)
        self.log_text = tk.Text(container, height=9, wrap="word")
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.log_text.bind("<Key>", self._block_log_edit)
        for sequence in ("<Control-c>", "<Command-c>", "<Control-Insert>"):
            self.log_text.bind(sequence, self._copy_log)
        self.log_text.bind("<Control-a>", self._select_all_log)
        self.log_menu = tk.Menu(self.log_text, tearoff=0)
        self.log_menu.add_command(label="Копировать", command=self._copy_log)
        self.log_menu.add_command(label="Выделить всё", command=self._select_all_log)
        self.log_text.bind("<Button-3>", self._show_log_menu)

    def log(self, message):
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)

    def _block_log_edit(self, event):
        if event.keysym in _NAV_KEYS:
            return None
        return "break"

    def _copy_log(self, event=None):
        try:
            text = self.log_text.get(tk.SEL_FIRST, tk.SEL_LAST)
        except tk.TclError:
            return "break"
        self.clipboard_clear()
        self.clipboard_append(text)
        return "break"

    def _select_all_log(self, event=None):
        self.log_text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def _show_log_menu(self, event):
        self.log_menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _choose_excel(self):
        path = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx"), ("Все файлы", "*.*")])
        if path:
            self.excel_var.set(path)
            self._load_tables()

    def _choose_out(self):
        path = filedialog.askdirectory()
        if path:
            self.out_var.set(path)

    def _load_tables(self):
        path = self.excel_var.get().strip()
        if not path:
            messagebox.showwarning("Нет файла", "Укажите файл Excel.")
            return
        try:
            self.tables = load_source_tables(path)
        except Exception as exc:
            messagebox.showerror("Ошибка чтения", str(exc))
            return
        self.checked = {t.table for t in self.tables}
        known = {t.table.strip().upper() for t in self.tables}
        self.process_ids = {k: v for k, v in self.process_ids.items() if k[0] in known}
        self.tree.delete(*self.tree.get_children())
        for t in self.tables:
            self.tree.insert(
                "",
                tk.END,
                iid=t.table,
                text="☑",
                values=(t.system, t.db, t.schema, t.table, t.inc_table, t.src_name),
            )
        self.log("Загружено таблиц: {}".format(len(self.tables)))
        self._ask_process_ids()

    def _ask_process_ids(self):
        dialog = tk.Toplevel(self)
        dialog.title("Process ID ворклетов")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        wrapper = ttk.Frame(dialog, padding=10)
        wrapper.pack(fill=tk.BOTH, expand=True)
        ttk.Label(wrapper, text=(
            "Таблиц: {}. Укажите один начальный $$wk_PROCESS_ID.\n"
            "Он достанется маппингу SRC первой таблицы, далее значения идут подряд:\n"
            "DLT = +1, TGT = +2, SRC следующей таблицы = +3 и т.д.\n"
            "Пусто или не число — для всех таблиц берутся заглушки по умолчанию."
        ).format(len(self.tables))).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))
        start_var = tk.StringVar(value=str(self.process_start) if self.process_start else "")
        ttk.Label(wrapper, text="Начальный ID (SRC первой таблицы):").grid(
            row=1, column=0, sticky=tk.W)
        entry = ttk.Entry(wrapper, textvariable=start_var, width=24)
        _enable_paste(entry)
        entry.grid(row=1, column=1, sticky=tk.EW, padx=(8, 0))
        wrapper.columnconfigure(1, weight=1)
        buttons = ttk.Frame(wrapper)
        buttons.grid(row=2, column=0, columnspan=2, sticky=tk.E, pady=(10, 0))

        def on_ok():
            text = start_var.get().strip()
            self.process_start = int(text) if text.isdigit() else None
            self.process_ids = build_process_ids(self.tables, self.process_start)
            if self.process_start is not None:
                last = self.process_start + 3 * len(self.tables) - 1
                self.log(
                    "Process ID ворклетов: {}…{} (по 3 на таблицу: SRC = n, DLT = n+1, TGT = n+2)."
                    .format(self.process_start, last))
            else:
                self.log("Process ID ворклетов: не заданы — используются значения по умолчанию.")
            dialog.destroy()

        ttk.Button(buttons, text="OK", command=on_ok).pack(side=tk.RIGHT)
        entry.focus_set()
        dialog.bind("<Return>", lambda event: on_ok())
        dialog.wait_window()

    def _on_click(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        if item in self.checked:
            self.checked.discard(item)
            self.tree.item(item, text="☐")
        else:
            self.checked.add(item)
            self.tree.item(item, text="☑")

    def _generate(self):
        excel = self.excel_var.get().strip()
        out = self.out_var.get().strip()
        if not excel:
            messagebox.showwarning("Нет файла", "Укажите файл Excel.")
            return
        if not out:
            messagebox.showwarning("Нет каталога", "Укажите каталог вывода.")
            return
        if not os.path.isdir(out):
            messagebox.showerror("Ошибка", "Каталог вывода не существует: {}".format(out))
            return
        settings = GeneratorSettings(
            wk_process_id_map=self.process_ids or None,
        )
        if not self.mappings_var.get() and not self.ddl_var.get() and not self.workflow_var.get():
            messagebox.showwarning("Ничего не выбрано", "Отметьте хотя бы один тип генерации.")
            return
        written = generate_tables(
            excel,
            out,
            settings,
            table_names=self.checked,
            log=self.log,
            generate_mappings=self.mappings_var.get(),
            generate_ddl=self.ddl_var.get(),
            generate_workflow=self.workflow_var.get(),
            generate_master=self.workflow_var.get(),
            write_process_sql=self.process_sql_var.get(),
            clean_output=self.clean_var.get(),
        )
        if written:
            messagebox.showinfo("Готово", "Создано файлов: {}".format(len(written)))
        else:
            messagebox.showwarning("Ничего не создано", "См. журнал ниже.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Генератор маппингов PowerCenter (SRC / DLT / TGT) из Excel")
    parser.add_argument("--headless", action="store_true", help="работать без графического окна")
    parser.add_argument("--excel", help="путь к файлу Excel")
    parser.add_argument("--out", help="каталог вывода XML")
    parser.add_argument("--folder", default="MY_FOLDER_NAME", help="имя папки PowerCenter")
    parser.add_argument("--repository", default="REPOSITORY", help="имя репозитория PowerCenter")
    parser.add_argument("--only", action="append", default=[], help="генерировать только указанную таблицу (можно повторять)")
    parser.add_argument("--no-mappings", action="store_true", help="не генерировать маппинги (XML)")
    parser.add_argument("--no-ddl", action="store_true", help="не генерировать DDL-скрипты")
    parser.add_argument("--no-workflow", action="store_true", help="не генерировать поток (workflow)")
    parser.add_argument("--no-master", action="store_true", help="не генерировать управляющий поток")
    parser.add_argument("--no-process-sql", action="store_true",
                        help="не генерировать SQL-скрипт DWH_PROCESS")
    parser.add_argument("--process-id", help="начальный $$wk_PROCESS_ID (SRC первой таблицы); далее значения идут подряд")
    clean_group = parser.add_mutually_exclusive_group()
    clean_group.add_argument("--clean", dest="clean", action="store_true",
                             help="очистить каталоги xml/ddl выбранных схем перед генерацией (по умолчанию)")
    clean_group.add_argument("--no-clean", dest="clean", action="store_false",
                             help="не очищать каталоги схем перед генерацией")
    parser.set_defaults(clean=True)
    args = parser.parse_args(argv)
    if not args.headless:
        App().mainloop()
        return 0
    if not args.excel or not args.out:
        parser.error("--headless требует --excel и --out")
    tables_for_ids = load_source_tables(args.excel)
    if args.only:
        selected = set(args.only)
        tables_for_ids = [t for t in tables_for_ids if t.table in selected]
    settings = GeneratorSettings(
        folder_name=args.folder,
        repository_name=args.repository,
        wk_process_id_map=build_process_ids(tables_for_ids, args.process_id) or None,
    )
    written = generate_tables(
        args.excel,
        args.out,
        settings,
        table_names=set(args.only) or None,
        log=print,
        generate_mappings=not args.no_mappings,
        generate_ddl=not args.no_ddl,
        generate_workflow=not args.no_workflow,
        generate_master=not args.no_master,
        write_process_sql=not args.no_process_sql,
        clean_output=args.clean,
    )
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
