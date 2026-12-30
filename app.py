import json, os, queue, re, shutil, socket, struct, sys, threading, time, urllib.error, urllib.request
import tkinter as tk
from tkinter import ttk, messagebox

SRC = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(os.environ.get("APPDATA", SRC), "HortTracker")
os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "config.json")
NAVY, CARD, BLUE = "#0b1f45", "#14305f", "#2ea3f2"
# ID застосунку з https://discord.com/developers/applications
DISCORD_APP_ID = ""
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
                while True:
                    d = live["data"] if time.time() - live["time"] < 10 else None
                    details, state = "Трекер запущено", "Очікує гру"
                    if d:
                        details = f"{d['source']} → {d['destination']}" if d["destination"] else "Без вантажу"
                        cargo = d["cargo"] if d["destination"] else "Вільна їзда"
                        state = f"{d['game']} · {cargo} · {'пауза' if d['paused'] else 'в дорозі'}"
                    activity = {"details": details[:128], "state": state[:128],
                                "timestamps": {"start": started},
                                "assets": {"large_image": "logo", "large_text": "Hort Trans Logistics"}}
                    send(pipe, 1, {"cmd": "SET_ACTIVITY", "nonce": str(time.time()),
                                   "args": {"pid": os.getpid(), "activity": activity}})
                    time.sleep(15)
        except (OSError, struct.error):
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


root = tk.Tk()
root.title("Hort Trans Tracker")
root.geometry("860x600")
root.configure(bg=NAVY)
style = ttk.Style()
style.theme_use("clam")
style.configure("TNotebook", background=NAVY)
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
    w = tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=("Segoe UI", size), justify="left")
    w.pack(padx=12, pady=4)
    return w


def field(parent, title, value="", show=""):
    label(parent, title)
    e = tk.Entry(parent, width=60, show=show)
    e.insert(0, value)
    e.pack()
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


def button(parent, text, command):
    tk.Button(parent, text=text, command=command, bg=BLUE, fg="white", relief="flat", padx=16).pack(pady=8)


def table(parent, cols):
    t = ttk.Treeview(parent, columns=cols, show="headings")
    for c in cols:
        t.heading(c, text=c)
        t.column(c, width=110)
    t.pack(fill="both", expand=True, padx=8, pady=8)
    return t


def auth_screen(register=False):
    box = tk.Frame(root, bg=NAVY)
    box.pack(expand=True)
    tk.Label(box, image=logo, bg=NAVY).pack()
    label(box, "РЕЄСТРАЦІЯ" if register else "ВХІД", 20, BLUE)
    login = field(box, "Логін (латиницею)", cfg.get("login", ""))
    nick = field(box, "Нік у TruckersMP") if register else None
    password = field(box, "Пароль (щонайменше 6 символів)" if register else "Пароль", show="•")

    def switch(to_register):
        box.destroy()
        auth_screen(to_register)

    def done(res, err):
        if err:
            return messagebox.showerror("Помилка", explain(err))
        if register:
            messagebox.showinfo("Реєстрація", res["message"])
            return switch(False)
        cfg.update(token=res["token"], nick=res["nick"])
        save()
        box.destroy()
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


def main_screen():
    book = ttk.Notebook(root)
    book.pack(fill="both", expand=True)
    pages = {}
    for name in ("Рейс", "Історія", "Водії", "Налаштування"):
        pages[name] = tk.Frame(book, bg=NAVY)
        book.add(pages[name], text=name)

    tk.Label(pages["Рейс"], image=logo, bg=NAVY).pack(pady=8)
    label(pages["Рейс"], cfg["nick"], 18, BLUE)
    state = label(pages["Рейс"], "Очікую гру…", 14)
    info = label(pages["Рейс"], "", 13)

    hist = table(pages["Історія"], ("Гра", "Режим", "Звідки", "Куди", "Вантаж", "Км", "Дохід", "Статус"))

    def show_history():
        hist.delete(*hist.get_children())
        for t in reversed(cfg["history"]):
            hist.insert("", "end", values=[t.get(k, "") for k in ("game", "mode", "source", "destination", "cargo", "km", "revenue", "status")])

    drivers = table(pages["Водії"], ("Нік", "Посада", "Доставок", "Км", "Реальна", "Гонка", "WoT"))

    def got_drivers(res, err):
        if err:
            return messagebox.showerror("Водії", explain(err))
        drivers.delete(*drivers.get_children())
        for d in res["drivers"]:
            drivers.insert("", "end", values=d)

    button(pages["Водії"], "Оновити", lambda: run(lambda: api("drivers"), got_drivers))

    hook = field(pages["Налаштування"], "Discord вебхук", cfg.get("webhook", ""), show="•")

    def save_hook():
        url = hook.get().strip()
        if url and not url.startswith("https://discord.com/api/webhooks/"):
            return messagebox.showerror("Вебхук", "Це не схоже на вебхук Discord")
        cfg["webhook"] = url
        save()
        messagebox.showinfo("Вебхук", "Збережено")

    button(pages["Налаштування"], "Зберегти вебхук", save_hook)
    button(pages["Налаштування"], "Встановити плагін", lambda: messagebox.showinfo("Плагін", install_plugin()))

    def logout():
        cfg.pop("token", None)
        save()
        root.destroy()

    button(pages["Налаштування"], "Вийти з акаунта", logout)
    label(pages["Налаштування"], install_plugin(), 10, BLUE)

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
                    state.config(text=f"{d['game']} · {'пауза' if d['paused'] else 'в дорозі'} · {abs(d['speed']):.0f} км/год")
                    mode = trip_mode(d["game"], d["market"], cfg.get("peak", 0))
                    info.config(text=f"{mode}\n{d['source']} → {d['destination']}\n{d['cargo']}" if d["destination"] else "Без вантажу")
                    continue
                d.update(km=round(d["km"]), revenue=round(d["revenue"]),
                         mode=trip_mode(d["game"], d["market"], cfg.pop("peak", 0)))
                cfg["history"] = (cfg["history"] + [d])[-200:]
                cfg["queue"].append(d)
                save()
                show_history()
                if cfg.get("webhook"):
                    money = "$" if d["game"] == "ATS" else "€"
                    text = (f"🚛 **{cfg['nick']}** · {d['game']} · {d['mode']} · {d['status']}\n{d['source']} → {d['destination']}\n"
                            f"Вантаж: {d['cargo']} · {d['km']} км · {d['revenue']} {money} · пошкодження {d['damage']:.0f}%")
                    url = cfg["webhook"]
                    run(lambda: post(url, {"content": text, "allowed_mentions": {"parse": []}}))
        except (BlockingIOError, ValueError, KeyError):
            pass
        root.after(500, poll)

    if DISCORD_APP_ID:
        threading.Thread(target=presence, daemon=True).start()
    def admin_tab(res, err):
        if err:  # не адміністратор або немає зв’язку
            return
        page = tk.Frame(book, bg=NAVY)
        book.add(page, text="Адмін")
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

        button(page, "Підтвердити як водія", lambda: change("driver"))
        button(page, "Зробити адміном", lambda: change("admin"))
        button(page, "Видалити", lambda: change("delete"))
        button(page, "Оновити список", reload)
        fill(res, None)

    run(lambda: api("admin_list"), admin_tab)
    show_history()
    poll()
    send_queue()


def pump():
    while not results.empty():
        done, res, err = results.get()
        if done:
            done(res, err)
    root.after(200, pump)


main_screen() if cfg.get("token") else auth_screen(not cfg.get("login"))
pump()
root.mainloop()
