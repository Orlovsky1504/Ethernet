"""Colours and ttk styles of the window."""
from tkinter import font as tkfont
from tkinter import ttk

PALETTES = {
    "dark": {
        "bg": "#0f131a", "side": "#0b0e14", "card": "#171d27", "line": "#263040",
        "text": "#e8edf4", "muted": "#8b96a8", "accent": "#2dd4a7",
        "accent_text": "#06221a", "up": "#7c9cff", "down": "#2dd4a7",
        "danger": "#ff6b7a", "warn": "#f5b94a", "select": "#24344a",
        "hover": "#202938",
    },
    "light": {
        "bg": "#f3f5f8", "side": "#e8ecf2", "card": "#ffffff", "line": "#d6dce5",
        "text": "#161c26", "muted": "#5d697c", "accent": "#0b7a5e",
        "accent_text": "#ffffff", "up": "#4361d8", "down": "#0b8f6e",
        "danger": "#c11f37", "warn": "#9a6200", "select": "#d5e6f5",
        "hover": "#e9eef5",
    },
}


class Theme:
    def __init__(self, root, name, zoom=100):
        self.name = name if name in PALETTES else "dark"
        self.c = PALETTES[self.name]
        # Fonts are sized in points and follow Windows scaling; pixels do not.
        self.zoom = zoom / 100  # the size chosen in the program
        self.scale = max(root.winfo_fpixels("1i") / 96, 1.0) * self.zoom
        # A small screen or a large scaling of Windows: tighter controls.
        self.dense = root.winfo_screenheight() / self.scale < 700
        families = set(tkfont.families(root))
        self.family = "Segoe UI" if "Segoe UI" in families else "DejaVu Sans"
        self.mono = "Consolas" if "Consolas" in families else "DejaVu Sans Mono"
        self.apply(root)

    def px(self, value):
        return int(value * self.scale)

    def font(self, size=10, bold=False):
        size = round(size * self.zoom)
        return (self.family, size, "bold") if bold else (self.family, size)

    def apply(self, root):
        c, px = self.c, self.px
        root.configure(background=c["bg"])
        s = ttk.Style(root)
        s.theme_use("clam")
        s.configure(".", background=c["bg"], foreground=c["text"],
                    font=self.font(), bordercolor=c["line"],
                    lightcolor=c["card"], darkcolor=c["card"],
                    troughcolor=c["bg"], focuscolor=c["accent"])
        for name, back in (("TFrame", c["bg"]), ("Card.TFrame", c["card"]),
                           ("Side.TFrame", c["side"])):
            s.configure(name, background=back)
        for name, back, fore, font in (
                ("TLabel", c["bg"], c["text"], self.font()),
                ("Title.TLabel", c["bg"], c["text"],
                 self.font(14 if self.dense else 18, True)),
                ("Muted.TLabel", c["bg"], c["muted"], self.font()),
                ("Card.TLabel", c["card"], c["text"], self.font()),
                ("CardTitle.TLabel", c["card"], c["muted"], self.font(9)),
                ("Value.TLabel", c["card"], c["text"], self.font(15, True)),
                ("CardHint.TLabel", c["card"], c["muted"], self.font(9)),
                ("Logo.TLabel", c["side"], c["text"], self.font(13, True)),
                ("Side.TLabel", c["side"], c["muted"], self.font(9))):
            s.configure(name, background=back, foreground=fore, font=font)

        for name, back, fore, hover in (
                ("TButton", c["card"], c["text"], c["hover"]),
                ("Accent.TButton", c["accent"], c["accent_text"], c["accent"]),
                ("Danger.TButton", c["card"], c["danger"], c["hover"]),
                ("Nav.TButton", c["side"], c["muted"], c["hover"]),
                ("Active.Nav.TButton", c["card"], c["accent"], c["card"])):
            s.configure(name, background=back, foreground=fore, relief="flat",
                        padding=(px(8), px(2)) if self.dense
                        else (px(11), px(5)), bordercolor=c["line"],
                        lightcolor=back, darkcolor=back)
            s.map(name, background=[("disabled", c["bg"]), ("active", hover)],
                  foreground=[("disabled", c["muted"])],
                  lightcolor=[("active", hover)], darkcolor=[("active", hover)])
        for name in ("Nav.TButton", "Active.Nav.TButton"):
            s.configure(name, anchor="w", bordercolor=c["side"],
                        font=self.font(10, True))

        s.configure("TCheckbutton", background=c["bg"], foreground=c["text"],
                    indicatorbackground=c["card"], indicatorforeground=c["accent"],
                    indicatormargin=(0, 0, px(6), 0))
        s.map("TCheckbutton", background=[("active", c["bg"])],
              indicatorbackground=[("active", c["hover"])])
        s.configure("TCombobox", fieldbackground=c["card"], background=c["card"],
                    foreground=c["text"], arrowcolor=c["muted"],
                    bordercolor=c["line"], padding=px(3))
        s.map("TCombobox", fieldbackground=[("readonly", c["card"])],
              foreground=[("readonly", c["text"])],
              selectbackground=[("readonly", c["card"])],
              selectforeground=[("readonly", c["text"])],
              background=[("active", c["hover"])])
        # Entries take their font from the widget, not from the style.
        text = ("TkTextFont" if self.zoom == 1
                else "{%s} %d" % self.font())
        for widget in ("TCombobox", "TEntry", "TCombobox*Listbox"):
            root.option_add(f"*{widget}.font", text)

        # The drop-down list is a plain Tk widget: it has no ttk style.
        for option, colour in (("background", "card"), ("foreground", "text"),
                               ("selectBackground", "select"),
                               ("selectForeground", "text")):
            root.option_add(f"*TCombobox*Listbox.{option}", c[colour])

        s.configure("TEntry", fieldbackground=c["card"], foreground=c["text"],
                    insertcolor=c["text"], padding=px(4))
        s.configure("Treeview", background=c["card"], foreground=c["text"],
                    fieldbackground=c["card"],
                    rowheight=px(24 if self.dense else 28),
                    borderwidth=0)
        s.map("Treeview", background=[("selected", c["select"])],
              foreground=[("selected", c["text"])])
        s.configure("Treeview.Heading", background=c["card"],
                    foreground=c["muted"], font=self.font(9, True),
                    relief="flat", padding=(px(6), px(6)))
        s.map("Treeview.Heading", background=[("active", c["hover"])])
        s.configure("Vertical.TScrollbar", background=c["line"],
                    troughcolor=c["card"], bordercolor=c["card"],
                    arrowcolor=c["muted"], lightcolor=c["line"],
                    darkcolor=c["line"])
        s.map("Vertical.TScrollbar",
              background=[("disabled", c["card"]), ("active", c["muted"])],
              arrowcolor=[("disabled", c["line"])])
