import json, os, queue, re, shutil, socket, struct, sys, threading, time, urllib.error, urllib.request
import csv, io, subprocess, webbrowser
from datetime import date, datetime
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, messagebox
import garage

SRC = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(os.environ.get("APPDATA", SRC), "HortTracker")
os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "config.json")
NAVY, CARD, BLUE = "#07142e", "#0f2350", "#2ea3f2"
SIDE, LINE, MUTED = "#0a1c3c", "#1f6fb0", "#94a3b8"
HEAD, BODY = "Russo One", "Exo 2"  # шрифти сайту
FONTS = {"RussoOne.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/russoone/RussoOne-Regular.ttf",
         "Exo2.ttf": "https://raw.githubusercontent.com/NDISCOVER/Exo-2.0/master/fonts/ttf/Exo2-Regular.ttf"}


def load_fonts():
    """Один раз завантажує шрифти сайту й підключає їх лише для цієї програми."""
    for name, url in FONTS.items():
        path = os.path.join(DATA, name)
        try:
            if not os.path.exists(path):
                with urllib.request.urlopen(url, timeout=10) as r:
                    data = r.read()
                with open(path, "wb") as f:
                    f.write(data)
            import ctypes
            ctypes.windll.gdi32.AddFontResourceExW(path, 0x10, 0)
        except (OSError, AttributeError):
            pass  # без інтернету буде стандартний шрифт
# ID застосунку з https://discord.com/developers/applications
DISCORD_APP_ID = "1556417888879906857"
# Адреса сервера трекера (закінчується на /exec)
SERVER_URL = "https://script.google.com/macros/s/AKfycby8F9ROr3iQ1ZrwIxAt0fCqBu7wOi930bbKTELQ3K_E65bnlxLYy9PbpKd0xtj2aWOc/exec"
live = {"time": 0, "data": None}
# Швидше за цю швидкість (км/год) під час рейсу = «Гонка»
RACE_LIMIT = {"ETS2": 100, "ATS": 130}


def trip_mode(game, market, peak):
    if market.startswith("external"):
        return "WoT"
    return "Гонка" if peak > RACE_LIMIT.get(game, 100) else "Реальна"


def presence():
    """Статус у Discord: «Грає в Hort Trans Tracker»."""
    started = int(time.time())

    def send(pipe, op, data):
        body = json.dumps(data).encode()
        pipe.write(struct.pack("<II", op, len(body)) + body)
        size = struct.unpack("<II", pipe.read(8))[1]
        pipe.read(size)

    while True:
        try:
            with open(r"\\?\pipe\discord-ipc-0", "r+b", buffering=0) as pipe:
                send(pipe, 0, {"v": 1, "client_id": DISCORD_APP_ID})
                discord["status"] = "Discord: статус показується ✅"
                while True:
                    d = live["data"] if time.time() - live["time"] < 10 else None
                    details, state = "Трекер запущено", "Очікує гру"
                    if d:
                        details = f"{d['source']} → {d['destination']}" if d["destination"] else "Без вантажу"
                        cargo = d["cargo"] if d["destination"] else "Вільна їзда"
                        state = f"{d['game']} · {cargo} · {'пауза' if d['paused'] else 'в дорозі'}"
                    activity = {"details": details[:128], "state": state[:128],
                                "timestamps": {"start": started},
                                "buttons": [{"label": "Наш сайт", "url": SITE_URL}],
                                "assets": {"large_image": "logo", "large_text": "Hort Trans Logistics"}}
                    send(pipe, 1, {"cmd": "SET_ACTIVITY", "nonce": str(time.time()),
                                   "args": {"pid": os.getpid(), "activity": activity}})
                    time.sleep(5)
        except (OSError, struct.error):
            discord["status"] = "Discord: не підключено (відкрийте Discord)"
            time.sleep(20)

try:
    cfg = json.load(open(CFG, encoding="utf-8"))
except (OSError, ValueError):
    cfg = {}
cfg.setdefault("queue", [])
cfg.setdefault("history", [])


def save():
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)


def post(url, data):
    req = urllib.request.Request(url, json.dumps(data).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "HortTracker/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read()
    return json.loads(body) if body else {}


def api(action, **data):
    res = post(SERVER_URL, dict(data, action=action, token=cfg.get("token")))
    if not res.get("ok"):
        raise RuntimeError(res.get("error", "Помилка сервера"))
    return res


SITE_URL = "https://horttransua2025-arch.github.io/horttranslogisticscompany/"
SHEET_URL = ("https://docs.google.com/spreadsheets/d/e/2PACX-1vS5NyXXu9G7GcKPyl4eABBhoNTzJlG40Wukz-k5QTq6U4YLNrkc3f196JS3"
             "Mw2lHuOlxgKi8IwU1ST6/pub?gid=")
discord = {"status": "Discord: не вказано Application ID"}
# version.py створює збірка на GitHub
try:
    from version import VERSION, REPO
except ImportError:
    VERSION, REPO = 0, ""
EVENTS_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vQ8RacAef2RAJYsJHBGj8m001g-m4p3kA_WnxBhYh7nKDu02ZXD7U_bSfvYEsX5hpn9g1nxe7tV8B9W/pub?output=csv"
# (стовпець у списку водіїв, поріг, назва)
ACHIEVEMENTS = [(2, 1, "Перший рейс"), (2, 25, "25 доставок"), (2, 100, "100 доставок"),
                (3, 1000, "1 000 км"), (3, 10000, "10 000 км"), (3, 50000, "Легенда доріг: 50 000 км"),
                (4, 50, "50 реальних рейсів"), (6, 10, "10 рейсів WoT")]


def rank(km):
    for limit, name in ((50000, "Легенда"), (20000, "Майстер"), (5000, "Дальнобійник"), (1000, "Водій")):
        if km >= limit:
            return name
    return "Новачок"


def download(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "HortTracker/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load_events():
    events = []
    for row in csv.reader(io.StringIO(download(EVENTS_URL).decode("utf-8-sig"))):
        row += [""] * (23 - len(row))
        try:
            day = datetime.strptime(row[2].strip(), "%d.%m.%Y").date()
        except ValueError:
            continue
        if day >= date.today() and row[4].strip():
            events.append((day, [row[i].strip() for i in (2, 4, 7, 8, 9, 12)], row[21].strip()))
    return sorted(events)


def find_update():
    if not (REPO and getattr(sys, "frozen", False)):
        return None
    rel = json.loads(download(f"https://api.github.com/repos/{REPO}/releases/latest"))
    if int(rel["tag_name"].lstrip("v")) <= VERSION:
        return None
    asset = next((a for a in rel["assets"] if a["name"] == "HortTracker.exe"), None)
    return asset and dict(asset, version=rel["tag_name"].lstrip("v"))


def apply_update(asset):
    data = download(asset["browser_download_url"], 300)
    if len(data) != asset["size"]:
        raise RuntimeError("Файл завантажився не повністю, спробуйте ще раз.")
    new = os.path.join(DATA, "HortTracker.new.exe")
    with open(new, "wb") as f:
        f.write(data)
    bat = os.path.join(DATA, "update.bat")
    with open(bat, "w") as f:
        f.write('@echo off\n:again\nping -n 3 127.0.0.1 >nul\nmove /y "%HT_NEW%" "%HT_EXE%" >nul || goto again\nstart "" "%HT_EXE%"\n')
    env = dict(os.environ, HT_NEW=new, HT_EXE=sys.executable, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen(["cmd", "/c", bat], env=env, creationflags=0x08000000)


def embed(d, nick, place="—"):
    """Картка доставки для Discord, як у TrucksBook."""
    ats = "ATS" in str(d["game"]).upper() or "AMERICAN" in str(d["game"]).upper()
    km, mode = f"{float(d['km'] or 0):.0f} km", d.get("mode") or "—"
    money = f"{float(d.get('revenue') or 0):,.0f}".replace(",", " ") + (" $" if ats else " €")
    details = (f"Вантаж: {d['cargo']}\nПрийнята відстань: {km}\nПрибуток: {money}\n"
               f"Вантажівка: {str(d.get('truck') or '—').strip()}\nСтатистика: {mode}\nПозиція в компанії: {place}.")
    fields = [{"name": n, "value": str(v or "—")[:1024]} for n, v in
              (("Від", d["source"]), ("До", d["destination"]), ("Деталі", details))]
    return {"allowed_mentions": {"parse": []}, "embeds": [{
        "author": {"name": str(nick)}, "title": "Доставка", "url": SITE_URL + "drivers", "color": 0x2A6099,
        "description": f"[{mode}] - {km}", "fields": fields,
        "thumbnail": {"url": SITE_URL + ("images/ats.png" if ats else "images/ets2.png")},
        "footer": {"text": "Hort Trans Tracker"}, "timestamp": datetime.utcnow().isoformat() + "Z"}]}


def progress(done, total, width=20):
    part = min(done / total, 1) if total else 0
    filled = round(part * width)
    return f"{'▰' * filled}{'▱' * (width - filled)}  {done:.0f} / {total:.0f} км ({part * 100:.0f}%)"


def progress_bar(canvas, x, y, width, done, total, color):
    """Смуга прогресу, як у TrucksBook."""
    part = min(done / total, 1) if total else 0
    canvas.create_rectangle(x, y, x + width, y + 22, fill="#1b3566", outline="")
    canvas.create_rectangle(x, y, x + width * part, y + 22, fill=color, outline="")
    canvas.create_text(x + 8, y + 11, anchor="w", fill="white", font=(BODY, 10),
                       text=f"{done:.0f} / {total:.0f} км  ·  {part * 100:.0f}%")


def explain(err):
    if isinstance(err, RuntimeError):
        return str(err)
    if isinstance(err, urllib.error.URLError):
        return "Немає зв’язку з сервером. Перевірте інтернет та адресу."
    return "Неправильна адреса або відповідь сервера."


def install_plugin():
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        steam = winreg.QueryValueEx(key, "SteamPath")[0]
        vdf = open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8").read()
    except (ImportError, OSError):
        return "Steam не знайдено"
    libs = {os.path.normpath(p.replace("\\\\", "\\")) for p in [steam] + re.findall(r'"path"\s+"([^"]+)"', vdf)}
    done = []
    for lib in libs:
        for game in ("Euro Truck Simulator 2", "American Truck Simulator"):
            exe_dir = os.path.join(lib, "steamapps", "common", game, "bin", "win_x64")
            if not os.path.isdir(exe_dir):
                continue
            try:
                os.makedirs(os.path.join(exe_dir, "plugins"), exist_ok=True)
                shutil.copy(os.path.join(SRC, "hort_telemetry.dll"), os.path.join(exe_dir, "plugins"))
                done.append(game + ": встановлено")
            except OSError:
                done.append(game + ": не вдалося (закрийте гру)")
    return "\n".join(done) or "Ігри не знайдено"


load_fonts()
root = tk.Tk()
root.title("Hort Trans Tracker")
tray = []
root.geometry(f"1152x{min(760, root.winfo_screenheight() - 80)}")
root.configure(bg=NAVY)
style = ttk.Style()
style.theme_use("clam")
style.configure(".", background=NAVY, bordercolor=NAVY, lightcolor=NAVY, darkcolor=NAVY, font=(BODY, 10))
style.configure("Treeview.Heading", font=(HEAD, 9), relief="flat")
style.configure("Vertical.TScrollbar", background=CARD, troughcolor=NAVY, arrowcolor=BLUE)
style.configure("TNotebook", background=NAVY, borderwidth=0)
style.configure("TNotebook.Tab", background=CARD, foreground="white", padding=(18, 9), font=(HEAD, 10))
style.map("TNotebook.Tab", background=[("selected", BLUE)])
style.map("Treeview", background=[("selected", BLUE)])
root.minsize(1000, 640)
style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground="white", rowheight=26)
style.configure("Treeview.Heading", background=BLUE, foreground="white")
results = queue.Queue()
logo = tk.PhotoImage(file=os.path.join(SRC, "logo.png")).subsample(6)
root.iconphoto(True, logo)


def run(job, done=None):
    """Мережа працює у фоні, щоб вікно не зависало."""
    def work():
        try:
            results.put((done, job(), None))
        except Exception as e:
            results.put((done, None, e))
    threading.Thread(target=work, daemon=True).start()


def label(parent, text="", size=11, color="white"):
    w = tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=(HEAD if size >= 13 else BODY, size), justify="left")
    w.pack(padx=12, pady=4)
    return w


def field(parent, title, value="", show=""):
    label(parent, title)
    e = tk.Entry(parent, width=52, show=show, bg=CARD, fg="white", insertbackground="white", relief="flat",
                 font=(BODY, 11), highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE)
    e.insert(0, value)
    e.pack(ipady=4)
    menu = tk.Menu(e, tearoff=0)
    for name, event in (("Вставити", "<<Paste>>"), ("Копіювати", "<<Copy>>"), ("Вирізати", "<<Cut>>")):
        menu.add_command(label=name, command=lambda ev=event: e.event_generate(ev))
    e.bind("<Button-3>", lambda ev: menu.tk_popup(ev.x_root, ev.y_root))

    def keys(ev):
        # Ctrl+V/C/X/A за кодом клавіші, щоб працювало з українською розкладкою
        action = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}.get(ev.keycode)
        if action and ev.keysym.lower() not in ("v", "c", "x", "a"):
            e.event_generate(action)
            return "break"

    e.bind("<Control-KeyPress>", keys)
    return e


def button(parent, text, command, primary=True, side=None):
    """Кнопка як на сайті: заокруглена, заповнена або з рамкою."""
    font = tkfont.Font(family=HEAD, size=10)
    w, h, r = font.measure(text.upper()) + 36, 32, 6
    c = tk.Canvas(parent, width=w, height=h, bg=parent["bg"], highlightthickness=0, cursor="hand2")
    pts = [r, 1, r, 1, w-r, 1, w-r, 1, w-1, 1, w-1, r, w-1, r, w-1, h-r, w-1, h-r, w-1, h-1, w-r, h-1,
           w-r, h-1, r, h-1, r, h-1, 1, h-1, 1, h-r, 1, h-r, 1, r, 1, r, 1, 1]
    def paint(hover=False):
        c.delete("all")
        if primary:  # градієнт, як у .btn__primary
            stops = [(0, 82, 212), (0, 114, 255), (46, 163, 242)]
            if hover:
                stops.reverse()
            for x in range(w):
                pos = x / (w - 1) * 2
                i = min(int(pos), 1)
                rgb = [int(p + (q - p) * (pos - i)) for p, q in zip(stops[i], stops[i + 1])]
                cut = max(r - x, x - (w - 1 - r), 0) // 2
                c.create_line(x, cut, x, h - cut, fill="#%02x%02x%02x" % tuple(rgb))
        else:
            c.create_polygon(pts, smooth=True, fill="#12386b" if hover else "#0a1c3c", outline="#1f6fb0")
        c.create_text(w // 2, h // 2, text=text.upper(), fill="white" if primary else BLUE, font=font)

    paint()
    c.bind("<Enter>", lambda _: paint(True))
    c.bind("<Leave>", lambda _: paint())
    c.bind("<Button-1>", lambda _: command())
    c.pack(pady=4, padx=4, side=side or "top")
    return c


def read_sheet(gid):
    url = SHEET_URL + gid + "&single=true&output=csv"
    return [r for r in csv.reader(io.StringIO(download(url).decode("utf-8-sig")))][1:]


def text_page(page, gid, render):
    box = tk.Text(page, bg=CARD, fg="white", wrap="word", relief="flat", padx=18, pady=12, font=(BODY, 11),
                  height=5, highlightthickness=0)
    box.tag_config("title", font=(HEAD, 13), foreground=BLUE)

    def fill(rows, err):
        box.config(state="normal")
        box.delete("1.0", "end")
        for row in rows or []:
            if row and row[0].strip():
                title, body = render(row + [""] * 3)
                box.insert("end", title + "\n", "title")
                box.insert("end", body + "\n\n")
        if err:
            box.insert("end", explain(err))
        box.config(state="disabled")

    button(page, "⟳ Оновити", lambda: run(lambda: read_sheet(gid), fill), False)
    box.pack(fill="both", expand=True, padx=12, pady=8)
    run(lambda: read_sheet(gid), fill)


def table(parent, cols):
    t = ttk.Treeview(parent, columns=cols, show="headings", height=4)
    for c in cols:
        t.heading(c, text=c)
        t.column(c, width=110, anchor="center")
    t.pack(fill="both", expand=True, padx=8, pady=8)
    return t


def auth_screen(register=False):
    screen = tk.Frame(root, bg=NAVY)
    screen.pack(fill="both", expand=True)
    box = tk.Frame(screen, bg=NAVY)
    box.pack(expand=True)
    tk.Label(box, image=logo, bg=NAVY).pack()
    label(box, "Реєстрація" if register else "Вхід", 18, BLUE)
    login = field(box, "Логін (латиницею)", cfg.get("login", ""))
    nick = field(box, "Нік у TruckersMP") if register else None
    password = field(box, "Пароль (щонайменше 6 символів)" if register else "Пароль", show="•")

    def switch(to_register):
        screen.destroy()
        auth_screen(to_register)

    def done(res, err):
        if err:
            return messagebox.showerror("Помилка", explain(err))
        if register:
            messagebox.showinfo("Реєстрація", res["message"])
            return switch(False)
        cfg.update(token=res["token"], nick=res["nick"])
        save()
        screen.destroy()
        main_screen()

    def go():
        if not SERVER_URL:
            return messagebox.showerror("Помилка", "У цій збірці не вказана адреса сервера.")
        cfg["login"] = login.get().strip()
        save()
        data = dict(login=cfg["login"], password=password.get())
        if register:
            data["nick"] = nick.get().strip()
        run(lambda: api("register" if register else "login", **data), done)

    button(box, "Зареєструватися" if register else "Увійти", go)
    button(box, "Уже є акаунт? Увійти" if register else "Немає акаунта? Реєстрація",
           lambda: switch(not register))


def stripes(parent):
    """Діагональні смуги внизу вікна, як на сайті."""
    c = tk.Canvas(parent, height=34, bg=NAVY, highlightthickness=0)
    c.pack(side="bottom", fill="x")

    def draw(event):
        c.delete("all")
        w = event.width
        for x, width, color in ((0, 90, "#1565c0"), (105, 14, "white"), (w - 230, 60, BLUE), (w - 150, 150, "#1565c0")):
            c.create_polygon(x, 34, x + 34, 0, x + 34 + width, 0, x + width, 34, fill=color, outline="")

    c.bind("<Configure>", draw)
    return c


def draw_icon(c, kind, x, y):
    """Білі значки меню, намальовані лініями (не залежать від шрифтів)."""
    def box(a, b, d, e, fill="white"):
        c.create_rectangle(x + a, y + b, x + d, y + e, fill=fill, outline="")

    def line(*p, w=2):
        c.create_line(*[v + (x if i % 2 == 0 else y) for i, v in enumerate(p)], fill="white", width=w)

    if kind == "menu":
        for dy in (-5, 0, 5):
            line(-7, dy, 7, dy)
    elif kind == "log":
        box(-6, -8, 6, 8)
        for dy in (-4, 0, 4):
            box(-3, dy - 1, 3, dy + 1, SIDE)
    elif kind == "company":
        box(-6, -8, 6, 8)
        for dx in (-3, 2):
            for dy in (-5, -1):
                box(dx - 1, dy, dx + 2, dy + 2, SIDE)
        box(-2, 3, 2, 8, SIDE)
    elif kind == "dispatch":
        c.create_rectangle(x - 8, y - 6, x + 8, y + 3, outline="white", width=2)
        for dx in (-3, 0, 3):
            line(dx, -3, dx, 1, w=1)
        c.create_oval(x + 1, y + 3, x + 6, y + 8, fill="white", outline="")
    elif kind == "settings":
        for dx, dy, r in ((-3, -2, 5), (5, 5, 3)):
            c.create_oval(x + dx - r, y + dy - r, x + dx + r, y + dy + r, outline="white", width=3, dash=())
    elif kind == "about":
        box(-2, -8, 2, -4)
        box(-2, -1, 2, 8)
    elif kind == "close":
        c.create_arc(x - 7, y - 6, x + 7, y + 8, start=120, extent=300, style="arc", outline="white", width=2)
        line(0, -8, 0, 0)


class Sidebar(tk.Frame):
    """Бічне меню, що згортається, як у TrucksBook."""
    def __init__(self, parent, items, on_pick, on_close):
        super().__init__(parent, bg=SIDE)
        self.pack_propagate(False)
        self.open, self.active, self.rows = cfg.get("menu_open", True), None, {}
        self.head = self.row("menu", "menu", "НАВІГАЦІЯ", self.toggle, 34)
        for key, text in items:
            self.row(key, key, text, lambda k=key: on_pick(k))
        self.row("close", "close", "Закрити", on_close, side="bottom")
        self.paint()

    def row(self, key, icon, text, command, height=50, side="top"):
        c = tk.Canvas(self, height=height, bg=SIDE, highlightthickness=0, cursor="hand2")
        c.pack(side=side, fill="x")
        c.bind("<Button-1>", lambda _: command())
        c.bind("<Enter>", lambda _: c.config(bg=CARD))
        c.bind("<Leave>", lambda _: c.config(bg=CARD if key == self.active else SIDE))
        self.rows[key] = (c, icon, text, height)
        return c

    def paint(self):
        self.config(width=184 if self.open else 40)
        for key, (c, icon, text, h) in self.rows.items():
            c.delete("all")
            c.config(bg=CARD if key == self.active else SIDE)
            draw_icon(c, icon, 20, h // 2)
            if self.open:
                c.create_text(44, h // 2, anchor="w", text=text, font=(HEAD, 10 if key != "menu" else 8),
                              fill=MUTED if key == "menu" else BLUE if key == self.active else "white")
            if key == self.active:
                c.create_rectangle(0, 0, 3, h, fill=BLUE, outline="")

    def toggle(self):
        self.open = not self.open
        cfg["menu_open"] = self.open
        save()
        self.paint()

    def select(self, key):
        self.active = key
        self.paint()


class Tabs(tk.Frame):
    """Рядок вкладок-кнопок і сторінки під ним."""
    def __init__(self, parent):
        super().__init__(parent, bg=NAVY)
        self.bar = tk.Frame(self, bg=NAVY)
        self.bar.pack(fill="x")
        self.strip = tk.Frame(self.bar, bg=NAVY)
        self.strip.pack(side="left", padx=8, pady=(8, 4))
        tk.Frame(self, bg=LINE, height=1).pack(fill="x")
        self.pages, self.buttons, self.current = {}, {}, None

    def add(self, name):
        page = tk.Frame(self, bg=NAVY)
        b = tk.Label(self.strip, text=name, bg=NAVY, font=(HEAD, 10), padx=12, pady=4, cursor="hand2")
        b.pack(side="left")
        b.bind("<Button-1>", lambda _: self.show(name))
        self.pages[name], self.buttons[name] = page, b
        self.show(self.current or name)
        return page

    def show(self, name):
        if name != self.current:
            if self.current:
                self.pages[self.current].pack_forget()
            self.pages[name].pack(fill="both", expand=True)
            self.current = name
        for n, b in self.buttons.items():
            b.config(fg=BLUE if n == name else MUTED, font=(HEAD, 10, "underline" if n == name else "normal"))


GAME_LINKS = (("EURO TRUCK 2", "steam://rungameid/227300"), ("AMERICAN TRUCK", "steam://rungameid/270880"),
              ("TruckersMP", "https://truckersmp.com/"))


def topbar(parent, logout):
    """Запуск ігор, стан гри та меню водія."""
    top = tk.Frame(parent, bg=NAVY, height=72)
    top.pack(side="top", fill="x")
    top.pack_propagate(False)
    left = tk.Frame(top, bg=NAVY)
    left.pack(side="left", padx=8, pady=6, anchor="n")
    games = tk.Frame(left, bg=NAVY)
    games.pack(anchor="w")
    for name, url in GAME_LINKS:
        b = tk.Label(games, text=name, bg=SIDE, fg=BLUE, font=(HEAD, 9), padx=14,
                     pady=7, cursor="hand2", highlightthickness=1, highlightbackground=LINE)
        b.pack(side="left", padx=(0, 10))
        b.bind("<Button-1>", lambda _, u=url: webbrowser.open(u))
    status = tk.Label(left, text="Гра не запущена", bg=NAVY, fg=MUTED, font=(BODY, 10))
    status.pack(anchor="w", pady=(3, 0))

    user = tk.Frame(top, bg=CARD, cursor="hand2")
    user.pack(side="right", padx=6, pady=9, fill="y")
    face = tk.Canvas(user, width=50, height=50, bg=CARD, highlightthickness=0)
    face.create_oval(16, 7, 34, 29, fill=BLUE, outline="")
    face.create_arc(7, 28, 43, 66, start=0, extent=180, fill=BLUE, outline="")
    face.pack(side="left")
    nick = tk.Label(user, text=cfg["nick"], bg=CARD, fg="white", font=(HEAD, 11), width=18)
    nick.pack(side="left", fill="y")
    arrow = tk.Label(user, text="▼", bg=CARD, fg=BLUE, font=(BODY, 9), padx=8)
    arrow.pack(side="left")
    menu = tk.Menu(root, tearoff=0, bg=CARD, fg="white", activebackground=BLUE)
    for text, url in (("Наш сайт", SITE_URL), ("Статистика", SITE_URL + "tracker"), ("Галерея", SITE_URL + "gallery")):
        menu.add_command(label=text, command=lambda u=url: webbrowser.open(u))
    menu.add_separator()
    menu.add_command(label="Вийти з акаунта", command=logout)
    for w in (user, face, nick, arrow):
        w.bind("<Button-1>", lambda e: menu.tk_popup(e.x_root, e.y_root))
    return status


def main_screen():
    icon = None

    def logout():
        cfg.pop("token", None)
        save()
        if icon:
            icon.stop()
        root.destroy()

    def close():
        root.withdraw() if icon else root.destroy()

    def show(key):
        for k, view in views.items():
            if k != key:
                view.pack_forget()
        views[key].pack(fill="both", expand=True)
        side.select(key)

    try:
        banner = tk.PhotoImage(file=os.path.join(SRC, "header.png"))
    except tk.TclError:
        banner = None
    side = Sidebar(root, (("log", "Бортовий журнал"), ("company", "Компанія"), ("dispatch", "Диспетчер"),
                          ("settings", "Налаштування"), ("about", "Про програму")), show, close)
    side.pack(side="left", fill="y")
    body = tk.Frame(root, bg=NAVY)
    body.pack(side="left", fill="both", expand=True)
    game_status = topbar(body, logout)
    stripes(body)
    if banner:  # фірмова шапка, обрізається по ширині вікна
        head = tk.Canvas(body, height=banner.height(), bg=NAVY, highlightthickness=0)
        head.image = banner
        head.pack(fill="x")
        picture = head.create_image(0, 0, image=banner, anchor="n")
        head.bind("<Configure>", lambda e: head.coords(picture, e.width // 2, 0))
    panel = tk.Frame(body, bg=NAVY, highlightthickness=1, highlightbackground=LINE)
    panel.pack(fill="both", expand=True, padx=6, pady=(6, 0))

    company, dispatch = Tabs(panel), Tabs(panel)
    views = {"log": tk.Frame(panel, bg=NAVY), "company": company, "dispatch": dispatch,
             "settings": tk.Frame(panel, bg=NAVY), "about": tk.Frame(panel, bg=NAVY)}
    pages = {"Історія": views["log"], "Налаштування": views["settings"]}
    for name in ("Поточний рейс", "Гараж"):
        pages[name] = dispatch.add(name)
    for name in ("Рейтинг", "Досягнення", "Події", "Новини", "Правила"):
        pages[name] = company.add(name)
    show("log")

    # поточний рейс: таблиця доставок
    trip = pages["Поточний рейс"]
    cols = tk.Frame(trip, bg=NAVY)
    cols.pack(fill="x")
    values = []
    for i, title in enumerate(("Гра", "Вантаж", "Звідки", "Куди")):
        cols.columnconfigure(i, weight=1 if i == 0 else 3, uniform="trip")
        tk.Label(cols, text=title, bg=CARD, fg="white", font=(HEAD, 10), pady=6).grid(row=0, column=i, sticky="ew")
        cell = tk.Label(cols, text="", bg=NAVY, fg="white", font=(BODY, 11), pady=6)
        cell.grid(row=1, column=i, sticky="ew")
        values.append(cell)
    info = label(trip, "Немає доступних записів.", 11, MUTED)
    road = tk.Canvas(trip, height=22, width=808, bg=NAVY, highlightthickness=0)
    road.pack()
    cards = tk.Frame(trip, bg=NAVY)
    cards.pack(side="bottom", pady=16)
    stats = {}
    for name in ("Доставок", "Кілометрів", "Звання", "Місце"):
        card = tk.Frame(cards, bg=CARD, highlightbackground=BLUE, highlightthickness=1, width=180, height=80)
        card.pack(side="left", padx=8)
        card.pack_propagate(False)
        stats[name] = label(card, "—", 16, BLUE)
        label(card, name, 10)

    text_page(pages["Новини"], "597157848", lambda r: (f"{r[1]}  ·  {r[0]}", r[2]))
    text_page(pages["Правила"], "1069877017", lambda r: (f"{r[0]}. {r[1]}", r[2]))

    allow_codes = garage.build(pages["Гараж"], api, run, button, explain, NAVY, CARD, BLUE)

    # бортовий журнал
    scroll = ttk.Scrollbar(pages["Історія"], orient="vertical")
    scroll.pack(side="right", fill="y")
    hist = tk.Canvas(pages["Історія"], bg=NAVY, highlightthickness=0, yscrollcommand=scroll.set)
    hist.pack(fill="both", expand=True)
    scroll.config(command=hist.yview)
    hist.bind_all("<MouseWheel>", lambda e: hist.winfo_ismapped() and hist.yview()[1] - hist.yview()[0] < 1
                  and hist.yview_scroll(-e.delta // 120, "units"))

    def show_history(_=None):
        hist.delete("all")
        w, h = max(hist.winfo_width(), 400), max(hist.winfo_height(), 200)
        if not cfg["history"]:
            hist.create_text(w // 2, h // 2, text="Немає доступних записів.", fill=MUTED, font=(BODY, 12))
            hist.config(scrollregion=(0, 0, w, h))
            return
        y = 8
        for t in reversed(cfg["history"]):
            ok = t["status"] == "Доставлено"
            color = "#2ecc71" if ok else "#d9534f"
            money = "$" if t["game"] == "ATS" else "€"
            hist.create_rectangle(8, y, w - 8, y + 96, fill=CARD, outline=LINE)
            hist.create_text(20, y + 8, anchor="nw", fill="white", font=(HEAD, 11),
                             text=f"{t['source']} → {t['destination']}")
            hist.create_text(20, y + 32, anchor="nw", fill=MUTED, font=(BODY, 10),
                             text=f"{t['cargo']}  ·  {t['game']}  ·  {t.get('mode', '')}  ·  {t['revenue']} {money}")
            hist.create_rectangle(w - 132, y + 10, w - 20, y + 36, fill=color, outline="")
            hist.create_text(w - 76, y + 23, fill="white", font=(HEAD, 9), text=t["status"])
            progress_bar(hist, 20, y + 64, w - 40, t["km"], t.get("planned") or t["km"], color)
            y += 104
        hist.config(scrollregion=(0, 0, w, max(y, h)))

    hist.bind("<Configure>", show_history)

    drivers = table(pages["Рейтинг"], ("Місце", "Нік", "Звання", "Доставок", "Км", "Реальна", "Гонка", "WoT"))
    for c in drivers["columns"]:
        drivers.column(c, width=90)
    my_rank = label(pages["Досягнення"], "Завантаження…", 16, BLUE)
    awards = table(pages["Досягнення"], ("Досягнення", "Прогрес", "Стан"))

    def got_drivers(res, err):
        if err:
            return my_rank.config(text=explain(err))
        drivers.delete(*drivers.get_children())
        if res.get("webhook"):  # спільний вебхук, який задав адмін
            cfg["webhook"] = res["webhook"]
            save()
            hook.delete(0, "end")
            hook.insert(0, res["webhook"])
        me = [cfg["nick"], "", 0, 0, 0, 0, 0]
        place = "—"
        for i, d in enumerate(res["drivers"], 1):
            nick, role, count, km, real, race, wot = (d + [0] * 7)[:7]
            drivers.insert("", "end", values=(i, nick, rank(km), count, km, real, race, wot))
            if str(nick) == str(cfg["nick"]):
                me, place = d, i
        cfg["place"] = place
        save()
        my_rank.config(text=f"{rank(me[3])} · місце {place}")
        for name, value in zip(stats, (me[2], me[3], rank(me[3]), place)):
            stats[name].config(text=value)
        awards.delete(*awards.get_children())
        for col, need, name in ACHIEVEMENTS:
            have = me[col]
            awards.insert("", "end", values=(name, f"{min(have, need)} / {need}", "🏆" if have >= need else "—"))

    def reload_drivers():
        run(lambda: api("drivers"), got_drivers)

    button(pages["Рейтинг"], "⟳ Оновити", reload_drivers, False).pack_configure(before=drivers)
    reload_drivers()

    events = table(pages["Події"], ("Дата", "Назва", "Старт", "Звідки", "Куди", "Сервер"))
    links = {}

    def got_events(res, err):
        if err:
            return
        events.delete(*events.get_children())
        for _, values, url in res:
            links[events.insert("", "end", values=values)] = url

    def open_event(_):
        url = links.get(next(iter(events.selection()), None), "")
        if url.startswith("https://"):
            webbrowser.open(url)

    events.bind("<Double-1>", open_event)
    label(pages["Події"], "Подвійне натискання відкриває подію", 9, BLUE).pack_configure(before=events)
    button(pages["Події"], "⟳ Оновити", lambda: run(load_events, got_events), False).pack_configure(before=events)
    run(load_events, got_events)

    try:
        import pystray
        from PIL import Image

        def ui(action):
            return lambda *_: results.put((lambda r, e: action(), None, None))

        def quit_app():
            icon.stop()
            root.destroy()

        icon = pystray.Icon("HortTracker", Image.open(os.path.join(SRC, "logo.png")), "Hort Trans Tracker",
                            pystray.Menu(pystray.MenuItem("Відкрити", ui(root.deiconify), default=True),
                                         pystray.MenuItem("Вийти", ui(quit_app))))
        icon.run_detached()
        tray.append(icon)
        root.protocol("WM_DELETE_WINDOW", root.withdraw)  # хрестик ховає в трей
    except ImportError:
        pass

    hook = field(pages["Налаштування"], "Discord вебхук", cfg.get("webhook", ""), show="•")

    def save_hook():
        url = hook.get().strip()
        if url and not url.startswith("https://discord.com/api/webhooks/"):
            return messagebox.showerror("Вебхук", "Це не схоже на вебхук Discord")
        cfg["webhook"] = url
        save()

        def shared(res, err):
            messagebox.showinfo("Вебхук", "Збережено лише на цьому ПК" if err else "Збережено для всіх водіїв")

        run(lambda: api("set_webhook", url=url), shared)

    button(pages["Налаштування"], "Зберегти вебхук", save_hook)
    button(pages["Налаштування"], "Встановити плагін", lambda: messagebox.showinfo("Плагін", install_plugin()))

    button(pages["Налаштування"], "Вийти з акаунта", logout, False)
    label(pages["Налаштування"], install_plugin(), 10, BLUE)

    about = views["about"]
    tk.Label(about, image=logo, bg=NAVY).pack(pady=(30, 4))
    label(about, "Hort Trans Tracker", 18)
    label(about, "Hort Trans Logistics Company", 11, MUTED)
    label(about, f"Версія {VERSION}", 10, MUTED)
    button(about, "Перевірити оновлення", check_now)
    button(about, "Наш сайт", lambda: webbrowser.open(SITE_URL), False)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("127.0.0.1", 25678))
    except OSError:
        messagebox.showerror("Трекер", "Програма вже запущена")
        return root.destroy()
    sock.setblocking(False)
    busy = [False]

    def sent(res, err):
        busy[0] = False
        if not err:
            cfg["queue"].pop(0)
            save()

    def send_queue():
        if cfg["queue"] and not busy[0]:
            busy[0] = True
            trip = cfg["queue"][0]
            run(lambda: api("trip", trip=trip), sent)
        root.after(15000, send_queue)

    def poll():
        try:
            while True:
                d = json.loads(sock.recv(8192).decode("utf-8", "replace"))
                if d["type"] == "live":
                    if d["job"]:
                        if d["peak"] > cfg.get("peak", 0):
                            cfg["peak"] = d["peak"]
                            save()
                    else:
                        d["destination"] = ""
                    live.update(time=time.time(), data=d)
                    job = f"{d['source']}>{d['destination']}>{d['cargo']}"
                    if d["destination"] and job != cfg.get("job"):
                        cfg.update(job=job, driven=0, odo=d["odometer"])
                        save()
                    mode = trip_mode(d["game"], d["market"], cfg.get("peak", 0))
                    info.config(text=f"Режим: {mode}" if d["destination"] else "Без вантажу")
                    row = (d["game"], d["cargo"], d["source"], d["destination"]) if d["destination"] else ("",) * 4
                    for cell, value in zip(values, row):
                        cell.config(text=value)
                    road.delete("all")
                    if d["destination"]:
                        step = d["odometer"] - cfg.get("odo", d["odometer"])
                        cfg["odo"] = d["odometer"]
                        if 0 < step < 5:
                            before = int(cfg.get("driven", 0))
                            cfg["driven"] = cfg.get("driven", 0) + step
                            if int(cfg["driven"]) != before:
                                save()
                        progress_bar(road, 0, 1, 808, cfg.get("driven", 0), d.get("planned", 0), BLUE)
                    continue
                driven = cfg.pop("driven", 0)
                cfg.pop("job", None)
                road.delete("all")
                info.config(text="Немає доступних записів.")
                for cell in values:
                    cell.config(text="")
                d.update(km=round(d["km"] or driven), revenue=round(d["revenue"]),
                         mode=trip_mode(d["game"], d["market"], cfg.pop("peak", 0)))
                cfg["history"] = (cfg["history"] + [d])[-200:]
                cfg["queue"].append(d)
                save()
                show_history()
                if cfg.get("webhook") and d["status"] == "Доставлено":
                    card = embed(d, cfg["nick"], cfg.get("place", "—"))
                    url = cfg["webhook"]
                    run(lambda u=url, c=card: post(u, c))
        except (BlockingIOError, ValueError, KeyError):
            pass
        d = live["data"]
        if d and time.time() - live["time"] < 10:
            game_status.config(text=f"{d['game']} · {'пауза' if d['paused'] else 'в дорозі'} · {abs(d['speed']):.0f} км/год")
        else:
            game_status.config(text="Гра не запущена")
        root.after(500, poll)

    status = label(pages["Налаштування"], discord["status"], 10, BLUE)

    def refresh_status():
        status.config(text=discord["status"])
        root.after(3000, refresh_status)

    refresh_status()
    def codes_tab():
        page = pages["Коди"] = dispatch.add("Коди")
        codes = table(page, ("Код", "Дата", "Гра", "Вантажівка", "Причіп", "Автор", "Використали"))
        for col, width in zip(codes["columns"], (90, 85, 45, 170, 150, 90, 200)):
            codes.column(col, width=width)

        def fill(res, err):
            if err:
                return messagebox.showerror("Коди", explain(err))
            codes.delete(*codes.get_children())
            for row in res["codes"]:
                codes.insert("", "end", values=row)

        def copy(_):
            picked = codes.selection()
            if picked:
                root.clipboard_clear()
                root.clipboard_append(codes.item(picked[0])["values"][0])

        def reload():
            run(lambda: api("codes"), fill)

        codes.bind("<Double-1>", copy)
        label(page, "Подвійне натискання копіює код", 9, BLUE).pack_configure(before=codes)
        button(page, "⟳ Оновити", reload, False).pack_configure(before=codes)
        reload()

    codes_tab()

    def admin_tab(res, err):
        if err:  # не адміністратор або немає зв’язку
            return
        page = pages["Адмін"] = company.add("Адмін")
        users = table(page, ("Логін", "Нік", "Посада"))

        def fill(res, err):
            if err:
                return messagebox.showerror("Адмін", explain(err))
            users.delete(*users.get_children())
            for u in res["users"]:
                users.insert("", "end", values=u)

        def reload():
            run(lambda: api("admin_list"), fill)

        def change(op):
            picked = users.selection()
            if not picked:
                return messagebox.showinfo("Адмін", "Спочатку виберіть водія в списку")
            login = str(users.item(picked[0])["values"][0])
            if op == "delete" and not messagebox.askyesno("Видалення", f"Видалити {login}?"):
                return
            run(lambda: api("admin_set", login=login, op=op),
                lambda r, e: messagebox.showerror("Адмін", explain(e)) if e else reload())

        bar = tk.Frame(page, bg=NAVY)
        bar.pack(before=users)
        button(bar, "Підтвердити", lambda: change("driver"), side="left")
        button(bar, "Зробити адміном", lambda: change("admin"), False, "left")
        button(bar, "Видалити", lambda: change("delete"), False, "left")
        button(bar, "Оновити", reload, False, "left")
        fill(res, None)
        allow_codes()

    run(lambda: api("admin_list"), admin_tab)
    show_history()
    poll()
    send_queue()


def got_update(asset, err):
    """Нова версія ставиться сама; під час рейсу чекаємо його завершення."""
    if err or not asset or cfg.get("job"):
        return
    root.title(f"Hort Trans Tracker · оновлення до версії {asset['version']}…")

    def installed(r, e):
        if e:  # спробуємо пізніше
            root.title(f"Hort Trans Tracker · версія {VERSION}")
            return
        for icon in tray:
            icon.stop()
        root.destroy()

    run(lambda: apply_update(asset), installed)


def check_now():
    """Кнопка в налаштуваннях: перевіряє одразу й завжди відповідає."""
    def done(asset, err):
        if err:
            text = "Не вдалося перевірити. Перевірте інтернет і спробуйте пізніше."
        elif not asset:
            text = f"У вас остання версія ({VERSION})."
        elif cfg.get("job"):
            text = f"Є версія {asset['version']}. Вона встановиться після рейсу."
        else:
            messagebox.showinfo("Оновлення", f"Є версія {asset['version']}. Трекер оновиться й перезапуститься.")
            return got_update(asset, None)
        messagebox.showinfo("Оновлення", text)

    run(find_update, done)


def check_updates():
    run(find_update, got_update)
    root.after(30 * 60 * 1000, check_updates)


def pump():
    while not results.empty():
        done, res, err = results.get()
        if done:
            done(res, err)
    root.after(200, pump)


if DISCORD_APP_ID:
    threading.Thread(target=presence, daemon=True).start()
root.title(f"Hort Trans Tracker · версія {VERSION}")
check_updates()
main_screen() if cfg.get("token") else auth_screen(not cfg.get("login"))
pump()
root.mainloop()
