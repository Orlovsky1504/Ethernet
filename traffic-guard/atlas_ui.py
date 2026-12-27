"""Window tools added in 1.35; the logic is in atlas.py."""
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import atlas
import core
import tools


class Atlas:
    """Part of App; comes first among its bases."""

    catalog_window = None

    def init_atlas(self):
        self.catalog_window = None
        self.catalog_sort = ("total", True)
        self.night = atlas.NIGHT

    # ----- all recorded programs ----------------------------------------------
    def show_catalog(self):
        px = self.theme.px
        self.catalog_window, box = self._fresh_window(
            self.catalog_window, "Все программы", 860, 520)
        ttk.Label(box, style="Muted.TLabel", justify="left",
                  wraplength=px(800), text=(
                      f"Всё, что выходило в сеть за записанные дни (до "
                      f"{core.KEEP_DAYS}). Щелчок по заголовку — сортировка, "
                      "двойной щелчок — показать в таблице.")).pack(
                          anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(0, px(8)))
        ttk.Label(bar, text="Найти", style="Muted.TLabel").pack(side="left")
        query = self.catalog_query = tk.StringVar(master=self.root)
        ttk.Entry(bar, textvariable=query, width=24).pack(
            side="left", padx=px(8))
        ttk.Button(bar, text="Сохранить в CSV…",
                   command=self.export_catalog).pack(side="right")
        self.catalog_total = ttk.Label(box, style="Muted.TLabel")
        self.catalog_total.pack(side="bottom", anchor="w", pady=(px(8), 0))
        columns = (("name", "Программа", 220), ("total", "Всего", 100),
                   ("average", "В день", 100), ("days", "Дней", 60),
                   ("first", "Впервые", 100), ("last", "Последний раз", 120))
        table = self.catalog_tree = ttk.Treeview(
            box, show="headings", selectmode="browse",
            columns=[c[0] for c in columns])
        for key, title, width in columns:
            anchor = "w" if key == "name" else "e"
            table.heading(key, text=title, anchor=anchor,
                          command=lambda k=key: self.sort_catalog(k))
            table.column(key, width=px(width), anchor=anchor)
        scroll = ttk.Scrollbar(box, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)

        def reveal(_):
            if table.selection():
                self.reveal(table.selection()[0])
                self.raise_window(self.root)

        table.bind("<Double-1>", reveal)
        table.bind("<Return>", reveal)
        query.trace_add("write", lambda *_: self.fill_catalog())
        self.fill_catalog()

    def catalog_rows(self):
        """The programs that match the search, in the chosen order."""
        query = self.catalog_query.get().strip().lower()
        key, descending = self.catalog_sort
        rows = [r for r in atlas.catalog(self.store.data)
                if query in r["name"].lower()]
        return sorted(rows, key=lambda r: r[key], reverse=descending)

    def fill_catalog(self):
        table = self.catalog_tree
        table.delete(*table.get_children())
        rows = self.catalog_rows()
        for row in rows:
            name = core.printable(row["name"]) or core.NAMELESS
            if table.exists(name):
                continue
            table.insert("", "end", iid=name, values=(
                name, core.human(row["total"]), core.human(row["average"]),
                row["days"], atlas.dotted(row["first"]),
                atlas.dotted(row["last"])))
        total = core.human(sum(r["total"] for r in rows))
        self.catalog_total.config(
            text=f"Программ: {len(rows)}, всего {total}.")

    def sort_catalog(self, key):
        chosen, descending = self.catalog_sort
        self.catalog_sort = (key, not descending if key == chosen
                             else key != "name")
        self.fill_catalog()

    def export_catalog(self):
        self.save_text("Все программы", ".csv",
                       f"trafficguard-programs-{core.today()}.csv",
                       "\ufeff" + atlas.catalog_csv(self.catalog_rows()))

    # ----- unusual days and the night -----------------------------------------
    def show_unusual_days(self):
        self.text_window("Необычные дни",
                         atlas.unusual_lines(self.store.data))

    def show_night(self):
        self.text_window(
            "Ночь и день", atlas.night_lines(self.store.data, *self.night),
            extra=(("Другие часы…", self.ask_night),))

    def ask_night(self):
        text = simpledialog.askstring(
            "Ночные часы", "Часы ночного тарифа целиком, например "
            "23:00-07:00:", parent=self.root,
            initialvalue="{:02d}:00-{:02d}:00".format(*self.night))
        if text is None:
            return
        found = tools.parse_range(text)
        if not found or any(minute % 60 for minute in found):
            messagebox.showerror(
                "Ночные часы", "Нужны целые часы: 23:00-07:00.")
            return
        self.night = (found[0] // 60, found[1] // 60)
        self.show_night()

    # ----- how long a file or folder takes ------------------------------------
    def ask_file_time(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Какой файл передать?")
        if path:
            self.transfer_time(path)

    def ask_folder_time(self):
        path = filedialog.askdirectory(
            parent=self.root, title="Какую папку передать?")
        if path:
            self.transfer_time(path)

    def transfer_time(self, path):
        def done(found):
            self.text_window("Сколько передавать", [
                core.printable(path),
                *atlas.transfer_lines(self.store.data, *found)])

        self.background(lambda: atlas.path_size(path), done,
                        failed=lambda text: messagebox.showerror(
                            "Сколько передавать", text))

    # ----- the menu of the mini window ----------------------------------------
    def mini_opened(self):
        super().mini_opened()
        # Every label inside passes the click on to its window.
        self.mini.bind("<Button-3>", self.mini_context_menu)

    def build_mini_menu(self):
        c = self.theme.c
        menu = tk.Menu(self.mini, tearoff=False, background=c["card"],
                       foreground=c["text"], activebackground=c["select"],
                       activeforeground=c["text"], font=self.theme.font())

        def in_window(command):
            # Questions belong to the main window: it has to be there.
            def run():
                self.hide_mini()
                command()
            return run

        menu.add_command(label="Развернуть", command=self.hide_mini)
        menu.add_command(label="Освободить канал…",
                         command=in_window(self.free_channel))
        menu.add_command(label="Снять все паузы",
                         command=in_window(self.lift_pauses))
        menu.add_command(
            label=("✓ " if self.store.data.get("quiet") else "")
            + "Тихий режим", command=self.toggle_quiet)
        inner = self.submenu(menu, "Непрозрачность")
        for percent in core.MINI_ALPHAS:
            mark = "✓ " if percent == self.mini_alpha() else "    "
            inner.add_command(label=f"{mark}{percent}%",
                              command=lambda p=percent: self.set_mini_alpha(p))
        return menu

    def mini_context_menu(self, event):
        self.popup(self.build_mini_menu(), event.x_root, event.y_root)

    # ----- menu and the search among all functions ----------------------------
    def atlas_functions(self):
        return [
            ("Все программы за всё время: когда выходили в сеть",
             self.show_catalog),
            ("Необычные дни: когда расход был намного больше",
             self.show_unusual_days),
            ("Ночь и день: сколько уходит на ночном тарифе",
             self.show_night),
            ("Сколько передавать файл…", self.ask_file_time),
            ("Сколько передавать папку (в облако)…", self.ask_folder_time)]

    def functions(self):
        return super().functions() + self.atlas_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Обзор расхода и передачи")
        for title, command in self.atlas_functions():
            inner.add_command(label=title, command=command)
