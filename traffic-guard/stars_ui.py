"""Window tools added in 1.39; the logic is in stars.py."""
import datetime
import math
import time
from tkinter import messagebox, ttk

import compass
import core
import dashboard
import stars
import tools

RETRY = 60          # s before a pause that failed is tried again
TRAY_FAVORITES = 5  # more would make the menu of the icon too long


class Stars:
    """Part of App; comes first among its bases."""

    overview_field = None

    def init_stars(self):
        self.overview_field = None
        self.category_retry = {}  # name -> when to try to pause it again

    # ----- every second -------------------------------------------------------
    def stars_step(self):
        for category, level, mb in stars.category_notices(self.store):
            self.save()
            size = core.limit_size(mb)
            self.alert(
                "Лимит категории",
                f"{category}: израсходовано больше "
                + (size if level == 100 else
                   f"{core.warn_percent(self.store.data)}% от {size}")
                + " за сегодня.")
        self.category_step()

    def category_wants_pause(self, category):
        rule = self.store.data.get("category_limits", {}).get(category)
        return bool(rule and rule["pause"] and stars.category_used(
            self.store, category) >= rule["mb"] * stars.MB)

    def category_step(self):
        """Pause the background programs of a category over its limit until
        midnight. Once a day for each: a program opened by hand stays open."""
        data, changed = self.store.data, False
        made = data.get("category_paused", {})
        for name, (category, until) in list(made.items()):
            if until <= time.time():
                del made[name]
                changed = True
            elif not self.category_wants_pause(category):
                # The limit was removed or raised: end only our own pause.
                if data.get("pause", {}).get(name) == until:
                    if time.monotonic() < self.category_retry.get(name, 0):
                        continue
                    if self.unblock(name):
                        self.category_retry[name] = time.monotonic() + RETRY
                        continue
                del made[name]
                changed = True
        for category in data.get("category_limits", {}):
            if not self.category_wants_pause(category):
                continue
            until = int(time.time()) + 60 * tools.minutes_to_midnight(
                datetime.datetime.now())
            paused = []
            for name in self.category_apps(category):
                if (name in data.get("category_paused", {})
                        or time.monotonic() < self.category_retry.get(name, 0)):
                    continue
                self.start_pause_until(name, until)
                if name in data["blocked"]:
                    data.setdefault("category_paused", {})[name] = [
                        category, until]
                    paused.append(name)
                else:
                    self.category_retry[name] = time.monotonic() + RETRY
            if paused:
                changed = True
                self.log_event(f"Лимит категории «{category}», пауза до "
                               "конца дня: " + ", ".join(paused))
        if changed:
            self.save()

    # ----- the category limit and the other modes ------------------------------
    def paused_by_category(self, name):
        made = self.store.data.get("category_paused", {}).get(name)
        return bool(made
                    and self.store.data.get("pause", {}).get(name) == made[1])

    def paused_by_mode(self, name):
        return self.paused_by_category(name) or super().paused_by_mode(name)

    def start_solo(self, name, minutes):
        if self.paused_by_category(name) and self.can_solo(name):
            self.unblock(name)
            # It is paused again when "only this program" is over.
            self.store.data["category_paused"].pop(name, None)
        return super().start_solo(name, minutes)

    # ----- setting the category limit -----------------------------------------
    def ask_category_limit(self, category):
        title = f"Лимит категории: {category.lower()}"
        rule = self.store.data.get("category_limits", {}).get(category, {})
        used = core.human(stars.category_used(self.store, category))
        mb = self.ask_mb(
            title, f"Все программы этой группы вместе, МБ в день (0 — убрать)."
            f"\nСегодня уже: {used}.", rule.get("mb", 0))
        if mb is None:
            return
        pause = bool(mb) and messagebox.askyesno(
            title, "Ставить эти программы на паузу до конца дня, когда лимит "
            "израсходован?\n(«Нет» — только предупредить)")
        self.set_category_limit(category, mb, pause)

    def set_category_limit(self, category, mb, pause):
        data = self.store.data
        data.get("category_warned", {}).pop(category, None)
        if mb:
            data.setdefault("category_limits", {})[category] = {
                "mb": mb, "pause": pause}
            self.log_event(f"Лимит категории «{category}»: "
                           f"{core.limit_size(mb)} в день")
        elif data.get("category_limits", {}).pop(category, None):
            self.log_event(f"Лимит категории «{category}» убран")
        self.category_step()
        self.save()
        self.refresh()
        self.fill_limits()

    def limit_rows(self):
        rows = super().limit_rows()
        for category, rule in self.store.data.get(
                "category_limits", {}).items():
            rows.append(("category", category, f"{category} за день",
                         stars.category_used(self.store, category),
                         rule["mb"] * stars.MB))
        return sorted(rows, key=lambda r: (-r[3] / r[4], r[2]))

    def edit_limit(self, kind, name):
        if kind != "category":
            super().edit_limit(kind, name)
            return
        self.ask_category_limit(name)
        self.fill_limits()

    # ----- the early warning ----------------------------------------------------
    def set_warn_percent(self, percent):
        self.store.data["warn_percent"] = percent
        self.log_event(f"Раннее предупреждение о лимите: на {percent}%")
        self.save()
        self.refresh()
        self.fill_limits()

    # ----- everything off until the morning ---------------------------------
    def pause_until_morning(self):
        now = datetime.datetime.now()
        left = compass.until_morning(now) - now
        self.pause_all(math.ceil(left.total_seconds() / 60))

    # ----- the overview ---------------------------------------------------------
    def overview_text(self):
        return stars.overview_lines(self.store, self.limit_rows())

    def show_overview(self):
        field = self.overview_field
        if field is not None and field.winfo_exists():
            self.fill_overview()
            self.raise_window(field.winfo_toplevel())
            return
        self.overview_field = self.text_window(
            "Обзор", self.overview_text(),
            extra=(("Обновить", self.fill_overview),
                   ("Все лимиты", self.show_limits)))

    def fill_overview(self):
        field = self.overview_field
        if field is None or not field.winfo_exists():
            return
        field.config(state="normal")
        field.delete("1.0", "end")
        field.insert("end", "\n".join(self.overview_text()))
        field.config(state="disabled")

    # ----- favourite functions ------------------------------------------------
    def favorites(self):
        # Saved by 1.41 and earlier together with the value of that moment.
        return [stars.key_of(t) for t in self.store.data.get("favorites", [])]

    def toggle_favorite(self, title):
        """True if added, False if removed, None if there is no room."""
        found, added = stars.toggle_favorite(self.favorites(), title)
        if added is None:
            messagebox.showinfo(
                "Избранное", f"В избранном не больше {core.MAX_FAVORITES} "
                "функций. Уберите лишнюю.")
            return None
        self.store.data["favorites"] = found
        self.save()
        self.update_tray()
        return added

    def run_function(self, title):
        for found, action in self.functions():
            if stars.key_of(found) == title:
                action()
                return True
        messagebox.showinfo(
            "Избранное", f"Функция «{title}» сейчас недоступна.")
        return False

    # ----- the search among all functions -----------------------------------
    def show_palette(self):
        super().show_palette()
        px = self.theme.px
        bar = ttk.Frame(self.palette_list.master)
        bar.pack(side="bottom", fill="x", pady=(px(8), 0),
                 before=self.palette_list)
        ttk.Button(bar, text="★ В избранное или убрать (Ctrl+D)",
                   command=self.star_chosen).pack(side="left")
        for widget in (self.palette_entry, self.palette_list):
            for key in dashboard.ctrl_keys("d", "ve"):
                widget.bind(key, lambda _: self.star_chosen() or "break")

    def fill_palette(self):
        super().fill_palette()
        titles = [title for title, _ in self.palette_all]
        favorites = self.favorites()
        self.palette_found = stars.favorites_first(
            titles, self.palette_found, favorites)
        self.palette_list.delete(0, "end")
        for index in self.palette_found:
            star = "★ " if stars.key_of(titles[index]) in favorites else ""
            self.palette_list.insert("end", star + titles[index])
        if self.palette_found:
            self.palette_list.selection_set(0)

    def star_chosen(self):
        chosen = self.palette_list.curselection()
        if not chosen:
            return
        index = self.palette_found[chosen[0]]
        if self.toggle_favorite(self.palette_all[index][0]) is None:
            return
        self.fill_palette()
        at = self.palette_found.index(index)
        self.palette_list.selection_clear(0, "end")
        self.palette_list.selection_set(at)
        self.palette_list.see(at)

    # ----- the icon by the clock ------------------------------------------------
    def tray_menu_items(self):
        items = super().tray_menu_items()
        items.insert(2, ("overview", "Обзор: всё за сегодня", True))
        extra = [(f"fav:{title}", f"★ {title}", True)
                 for title in self.favorites()[:TRAY_FAVORITES]]
        if extra:  # before the last line and "exit"
            items[-2:-2] = [(None, "", False), *extra]
        return items

    def tray_action(self, action):
        if action != "overview" and not action.startswith("fav:"):
            super().tray_action(action)
            return
        self.bring_to_front()
        if action == "overview":
            self.show_overview()
        else:
            self.run_function(action[len("fav:"):])
        self.update_tray()

    # ----- menu and the search among all functions ----------------------------
    def bind_hotkeys(self):
        super().bind_hotkeys()
        for key in dashboard.ctrl_keys("h", "er"):
            self.root.bind(key, lambda _: self.show_overview())

    def stars_functions(self):
        data = self.store.data
        limits = data.get("category_limits", {})
        percent = core.warn_percent(data)
        found = [("Обзор: всё важное на одном экране", self.show_overview)]
        found += [
            (("✓ " if category in limits else "")
             + f"Дневной лимит категории: {category.lower()}…",
             lambda c=category: self.ask_category_limit(c))
            for category in stars.CATEGORIES]
        found += [
            (("✓ " if choice == percent else "")
             + f"Предупреждать заранее: на {choice}% лимита",
             lambda p=choice: self.set_warn_percent(p))
            for choice in core.WARN_CHOICES]
        found.append(("Пауза всем программам до утра (8:00)",
                      self.pause_until_morning))
        return found

    def functions(self):
        return super().functions() + self.stars_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Обзор, категории и порог предупреждения")
        for title, command in self.stars_functions():
            inner.add_command(label=title, command=command)
        if self.favorites():
            inner = self.submenu(menu, "★ Избранное")
            for title in self.favorites():
                inner.add_command(
                    label=title,
                    command=lambda t=title: self.run_function(t))
