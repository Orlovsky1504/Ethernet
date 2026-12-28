"""Window tools added in 1.26; the logic is in kit.py. They only read: no
setting of Windows or of the router is changed."""
import os
import platform
import socket
import tkinter as tk
import urllib.request
from tkinter import filedialog, messagebox, simpledialog

import core
import craft
import journal
import kit
import winnet
import wlan


def proxy_settings():
    """({scheme: address}, automatic setup address) as programs see them."""
    found = dict(urllib.request.getproxies_environment())
    script = ""
    registry = getattr(urllib.request, "getproxies_registry", None)
    if registry:  # Windows only
        found.update(registry())
        import winreg
        try:
            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                    r"\CurrentVersion\Internet Settings") as key:
                script = str(winreg.QueryValueEx(key, "AutoConfigURL")[0])
        except OSError:
            pass  # no automatic setup
    return found, script


def answers(host, port):
    try:
        with socket.create_connection((host, port), 3):
            return True
    except (OSError, UnicodeError, OverflowError):
        return False


def _asked(call):
    """The answer of Windows, or None if it gave none."""
    try:
        return call()
    except (OSError, ValueError, AttributeError, ImportError):
        return None


class Kit:
    """Part of App; comes before Outlook in its bases."""

    kit_windows = None  # title -> window

    def kit_window(self, title, lines, extra=()):
        """A text window; asked again, it replaces the earlier one."""
        if self.kit_windows is None:
            self.kit_windows = {}
        old = self.kit_windows.get(title)
        if old and old.winfo_exists():
            old.destroy()
        field = self.text_window(title, lines, extra)
        self.kit_windows[title] = field.winfo_toplevel()
        return field

    # ----- a subnet -----------------------------------------------------------
    def ask_subnet(self):
        text = simpledialog.askstring(
            "Калькулятор подсети", "Адрес и маска, например 192.168.1.10/24\n"
            "или 10.0.0.1 255.255.0.0:", parent=self.root,
            initialvalue="192.168.1.10/24")
        if text is None:
            return
        found = kit.parse_subnet(text)
        if not found:
            messagebox.showerror(
                "Калькулятор подсети", "Не понял. Пример: 192.168.1.10/24")
            return
        self.kit_window("Калькулятор подсети", kit.subnet_lines(found),
                        (("Другой адрес…", self.ask_subnet),))

    # ----- a downloaded file --------------------------------------------------
    def check_download(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        path = filedialog.askopenfilename(
            parent=self.root, title="Какой файл проверить?")
        if not path:
            return
        try:  # before the reading: it takes a while for a large file
            copied = self.root.clipboard_get()
        except tk.TclError:
            copied = ""  # empty, or not a text
        name = core.printable(os.path.basename(path))
        self.say(f"Считаю SHA-256 файла {name}…")

        def done(sha256):
            self.say(f"SHA-256 посчитан: {name}")
            self.kit_window("Проверка скачанного файла",
                            kit.hash_lines(name, sha256, copied))

        self.background(lambda: journal.file_sha256(path), done)

    # ----- days -----------------------------------------------------------------
    def ask_compare(self):
        text = simpledialog.askstring(
            "Сравнить два дня", "Какие дни сравнить?\n"
            "Например: вчера сегодня или 01.07 05.07", parent=self.root,
            initialvalue="вчера сегодня")
        if text is None:
            return
        found = kit.parse_two_days(text)
        if not found:
            messagebox.showerror(
                "Сравнить два дня", "Нужны два разных дня, например: 01.07 "
                "05.07 или вчера сегодня.")
            return
        self.kit_window("Сравнение двух дней",
                        kit.compare_lines(self.store, *found),
                        (("Другие дни…", self.ask_compare),))

    def show_streak(self):
        def change():
            self.total_limit()
            self.show_streak()

        self.kit_window("Дни в пределах лимита", kit.streak_lines(self.store),
                        (("Дневной лимит…", change),))

    # ----- proxy and hosts ------------------------------------------------------
    def check_proxy(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю настройки прокси…")
        self.background(
            lambda: kit.proxy_lines(*proxy_settings(), answers),
            self.say_lines)

    def show_hosts(self):
        try:
            lines = kit.hosts_lines(kit.read_hosts())
        except OSError as error:
            messagebox.showerror("Файл hosts", str(error))
            return
        self.kit_window("Файл hosts", lines)

    # ----- for the support ------------------------------------------------------
    def support_info(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Собираю сведения для техподдержки…")

        def work():
            found = _asked(proxy_settings)
            proxy = (None if found is None
                     else bool(found[0].keys() - {"no"} or found[1]))
            return (_asked(winnet.adapters), _asked(wlan.wifi),
                    _asked(winnet.firewall_off), proxy)

        def done(facts):
            lines = kit.support_lines(
                self.store.data,
                f"{platform.system()} {platform.release()} "
                f"({platform.version()})", *facts)
            own = craft.provider_lines(self.store.data)
            if own:
                lines += ["", *own]
            self.kit_window(
                "Для техподдержки", lines,
                (("Сохранить…", lambda: self.save_text(
                    "Для техподдержки", ".txt",
                    f"trafficguard-support-{core.today()}.txt",
                    "\ufeff" + "\n".join(lines) + "\n")),))
            self.say("Сведения готовы: паролей и названий сетей в них нет.")

        self.background(work, done)

    # ----- the search among all functions ---------------------------------------
    def kit_functions(self):
        def route(command):
            def run():
                self.show_page("route")
                command()
            return run

        return [
            ("Сравнить два дня…", self.ask_compare),
            ("Дни в пределах лимита: серия", self.show_streak),
            ("Калькулятор подсети (IP и маска)…", self.ask_subnet),
            ("Проверить скачанный файл (SHA-256)…",
             route(self.check_download)),
            ("Прокси: не мешает ли интернету", route(self.check_proxy)),
            ("Файл hosts: подменённые и закрытые сайты", self.show_hosts),
            ("Сведения для техподдержки провайдера",
             route(self.support_info))]

    def more_functions(self):
        return super().more_functions() + self.kit_functions()
