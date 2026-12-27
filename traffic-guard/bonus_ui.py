"""Window tools added in 1.27; the logic is in bonus.py. They only read: no
setting of Windows or of the router is changed."""
import datetime
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import bonus
import core
import qr
import radar
import winnet

TARGETS = ("1.1.1.1", "8.8.8.8", "77.88.8.8")


def measure_stability(samples=bonus.SAMPLES, interval=1.0, stop=lambda: False):
    """(times to the router, times to a public server), ms or None."""
    found = winnet.adapters()
    if not found:
        raise OSError("подключений с интернетом не найдено")
    adapter = min(found, key=lambda a: a["total"])
    # The first server that answers; a silent one would look like a dead line.
    target = next((t for t in TARGETS
                   if winnet.ping(adapter["ip"], t) is not None), TARGETS[0])
    router, internet = [], []
    for _ in range(samples):
        if stop():
            break
        began = time.monotonic()
        router.append(winnet.ping(adapter["ip"], adapter["gateway"]))
        internet.append(winnet.ping(adapter["ip"], target))
        time.sleep(max(interval - (time.monotonic() - began), 0))
    return router, internet


class Bonus:
    """Part of App; comes before Kit in its bases."""

    qr_window = None

    def show_eaters(self):
        now = datetime.datetime.now()
        share = (now.hour * 60 + now.minute + 1) / (24 * 60)
        self.kit_window("Кто съест лимит",
                        bonus.eaters_lines(self.store, share=share),
                        (("Лимит на месяц…", self.month_limit),))

    def show_uploaders(self):
        self.kit_window("Кто много отдаёт", bonus.upload_lines(self.store))

    def show_weekend(self):
        self.kit_window("Будни и выходные", bonus.weekend_lines(self.store))

    def ask_converter(self):
        text = simpledialog.askstring(
            "Конвертер скорости", "Скорость, например 100 (это Мбит/с), "
            "1 Гбит/с или 12,5 МБ/с:", parent=self.root, initialvalue="100")
        if text is None:
            return
        speed = bonus.parse_speed(text)
        if not speed:
            messagebox.showerror("Конвертер скорости",
                                 "Не понял. Примеры: 100, 1 Гбит/с, 5 МБ/с")
            return
        self.kit_window("Конвертер скорости", bonus.speed_lines(speed),
                        (("Другая скорость…", self.ask_converter),))

    def stability_test(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say(f"Тест стабильности: {bonus.SAMPLES} замеров, около минуты. "
                 "Окно можно свернуть…")

        def done(times):
            lines = bonus.stability_lines(*times)
            self.say_lines(lines)
            self.kit_window("Тест стабильности", lines,
                            (("Повторить", self.stability_test),))

        self.background(
            lambda: measure_stability(stop=lambda: self.closing), done)

    def ask_qr(self):
        text = simpledialog.askstring(
            "QR-код для телефона", "Ссылка или текст — наведите камеру "
            "телефона на код, и он окажется там:", parent=self.root)
        if not text or not text.strip():
            return
        self.show_qr(text.strip())

    def show_qr(self, text):
        try:
            qr.encode(text)
        except (ValueError, UnicodeError):
            messagebox.showerror(
                "QR-код", "Текст слишком длинный для QR-кода: не больше "
                "примерно 270 латинских или 135 русских букв.")
            return
        if self.qr_window and self.qr_window.winfo_exists():
            self.qr_window.destroy()
        px = self.theme.px
        self.qr_window, box = self.tool_window("QR-код для телефона", 380, 470)
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(bar, text="Другой текст…", command=self.ask_qr).pack(
            side="left")
        ttk.Button(bar, text="Сохранить SVG…", command=lambda: self.save_text(
            "QR-код", ".svg", f"qr-{core.today()}.svg",
            radar.qr_svg(text))).pack(side="right")
        canvas = tk.Canvas(box, width=px(300), height=px(300),
                           highlightthickness=0, background="white")
        canvas.pack(pady=px(10))
        self.draw_qr(text, canvas)

    def bonus_functions(self):
        def route(command):
            def run():
                self.show_page("route")
                command()
            return run

        return [
            ("Кто съест лимит: прогноз по программам", self.show_eaters),
            ("Кто много отдаёт за неделю", self.show_uploaders),
            ("Будни и выходные: сравнить расход", self.show_weekend),
            ("Тест стабильности связи (1 минута)",
             route(self.stability_test)),
            ("Конвертер скорости: Мбит/с и МБ/с…", self.ask_converter),
            ("QR-код из ссылки или текста…", self.ask_qr)]

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Разбор расхода")
        for label, command in (
                ("Кто съест лимит", self.show_eaters),
                ("Кто много отдаёт", self.show_uploaders),
                ("Будни и выходные", self.show_weekend)):
            inner.add_command(label=label, command=command)

    def more_functions(self):
        return super().more_functions() + self.bonus_functions()
