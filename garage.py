"""Гараж компанії: вантажівка й причіп з тюнінгом переходять між водіями за кодом."""
import base64, glob, json, os, random, re, shutil, subprocess, sys, tempfile, time, zlib
import tkinter as tk
from tkinter import ttk, messagebox

GAMES = {"ETS2": ("Euro Truck Simulator 2", "eurotrucks2.exe"),
         "ATS": ("American Truck Simulator", "amtrucks.exe")}
UNIT = re.compile(r"^([a-z_]+) : ([\w.]+) \{\r?\n(.*?)^\}", re.M | re.S)
LINE = re.compile(r"^ [a-z0-9_]+(\[\d*\])?: [^\r\n{}]*$")


# ---------- файли гри ----------
def documents():
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders")
        return os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0])  # враховує OneDrive
    except (ImportError, OSError):
        return os.path.join(os.path.expanduser("~"), "Documents")


def read(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def write(path, text):
    with open(path + ".tmp", "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


DECRYPTOR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))),
                         "SII_Decrypt.exe")


def read_sii(path):
    """Текст .sii. Зашифрований файл розшифровує SII_Decrypt у тимчасову копію, оригінал не чіпає."""
    with open(path, "rb") as f:
        head = f.read(8)
    if head == b"SiiNunit" or not os.path.exists(DECRYPTOR):
        return read(path)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out.sii")
        try:
            subprocess.run([DECRYPTOR, path, out], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=60, creationflags=0x08000000 if os.name == "nt" else 0)
            text = read(out)
        except (OSError, subprocess.SubprocessError):
            text = ""
    if not text.startswith("SiiNunit"):
        raise RuntimeError("Не вдалося розшифрувати збереження")
    return text


def unhex(name):
    try:
        return bytes.fromhex(name).decode("utf-8")
    except ValueError:
        return name


def cloud_folders(game):
    """Профілі зі Steam Cloud: Steam/userdata/<акаунт>/<гра>/remote/profiles."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        steam = winreg.QueryValueEx(key, "SteamPath")[0]
    except (ImportError, OSError):
        return []
    app = {"ETS2": "227300", "ATS": "270880"}[game]
    return glob.glob(os.path.join(glob.escape(steam), "userdata", "*", app, "remote", "profiles"))


def profiles(game):
    base = os.path.join(documents(), GAMES[game][0])
    found = []  # (час останнього збереження, назва, папка)
    folders = [(os.path.join(base, f), "") for f in ("profiles", "steam_profiles")]
    folders += [(f, "  (Steam Cloud)") for f in cloud_folders(game)]
    for folder, mark in folders:
        for path in glob.glob(os.path.join(glob.escape(folder), "*")):
            # порожні профілі (без жодного збереження) не показуємо
            games = glob.glob(os.path.join(glob.escape(path), "save", "*", "game.sii"))
            if games:
                newest = max(os.path.getmtime(g) for g in games)
                found.append((newest, unhex(os.path.basename(path)) + mark, path))
    # перший у списку - профіль, у якому грали останнім
    return [(label, path) for _, label, path in sorted(found, reverse=True)]


def save_title(folder):
    """Назва, яку збереженню дав гравець. Для авто- і швидких збережень - за назвою папки."""
    name = ""
    try:
        m = re.search(r'^ name: "?(.*?)"?\r?$', read_sii(os.path.join(folder, "info.sii")), re.M)
        if m:  # кирилиця записана як \xd0\x...
            raw = m[1].encode("utf-8", "surrogateescape")
            raw = re.sub(rb"\\x([0-9a-fA-F]{2})", lambda x: bytes([int(x[1], 16)]), raw)
            name = raw.decode("utf-8", "replace").strip()
    except (OSError, RuntimeError):
        pass
    if name and not name.startswith("@@"):
        return name
    slot = os.path.basename(folder)
    if slot.startswith("autosave"):
        return f"Автозбереження ({slot})"
    if slot.startswith("quicksave"):
        return "Швидке збереження"
    return f"Без назви ({slot})"


def is_text(path):
    try:
        with open(path, "rb") as f:
            return f.read(8) == b"SiiNunit"
    except OSError:
        return False


def saves(profile):
    found = []
    for path in glob.glob(os.path.join(glob.escape(profile), "save", "*", "game.sii")):
        title = save_title(os.path.dirname(path))
        if not is_text(path) and not os.path.exists(DECRYPTOR):
            title += "  [зашифроване]"
        when = os.path.getmtime(path)
        found.append((when, f"{title}  ({time.strftime('%d.%m %H:%M', time.localtime(when))})", path))
    return [(label, path) for _, label, path in sorted(found, reverse=True)]


def running(game):
    try:
        out = subprocess.run(["tasklist"], capture_output=True, creationflags=0x08000000).stdout
    except (OSError, ValueError):
        return False
    return GAMES[game][1].encode() in out.lower()


def enable_text_saves(game):
    path = os.path.join(documents(), GAMES[game][0], "config.cfg")
    text = read(path)
    new, n = re.subn(r'uset g_save_format "\d+"', 'uset g_save_format "2"', text)
    if not n:
        new = text.rstrip() + '\r\nuset g_save_format "2"\r\n'
    shutil.copy(path, path + ".hort_backup")
    write(path, new)


def auto_text_saves():
    """Сам вмикає текстові збереження, коли гра закрита (запущена гра перезаписала б config.cfg)."""
    for game, (title, _) in GAMES.items():
        try:
            text = read(os.path.join(documents(), title, "config.cfg"))
            if 'uset g_save_format "2"' not in text and not running(game):
                enable_text_saves(game)
        except OSError:
            pass  # гра не встановлена або ще не запускалась


# ---------- розбір збереження ----------
class Save:
    def __init__(self, text):
        if not text.startswith("SiiNunit"):
            raise RuntimeError('Збереження зашифроване. Натисніть «Увімкнути текстові збереження», '
                               'запустіть гру, збережіться ще раз і вийдіть.')
        self.text = text
        self.nl = "\r\n" if "\r\n" in text else "\n"
        self.units = {m[2]: [m[1], m[3].splitlines()] for m in UNIT.finditer(text)}
        self.changed = set()
        self.added = []
        self.player = next((n for n, u in self.units.items() if u[0] == "player"), None)
        if not self.player:
            raise RuntimeError("У цьому збереженні не знайдено гравця")

    def value(self, name, key):
        for line in self.units[name][1]:
            if line.startswith(f" {key}: "):
                return line.split(": ", 1)[1]
        return None

    def array(self, name, key):
        return [l.split(": ", 1)[1] for l in self.units[name][1] if l.startswith(f" {key}[")]

    def set_item(self, name, key, index, value):
        lines = self.units[name][1]
        for i, line in enumerate(lines):
            if line.startswith(f" {key}[{index}]: "):
                lines[i] = f" {key}[{index}]: {value}"
                self.changed.add(name)

    def append(self, name, key, value):
        lines = self.units[name][1]
        count = int(self.value(name, key))
        at = next(i for i, l in enumerate(lines) if l.startswith(f" {key}: "))
        lines[at] = f" {key}: {count + 1}"
        while at + 1 < len(lines) and lines[at + 1].startswith(f" {key}["):
            at += 1
        lines.insert(at + 1, f" {key}[{count}]: {value}")
        self.changed.add(name)

    def add_unit(self, kind, name, lines):
        self.units[name] = [kind, lines]
        self.added.append(name)

    def new_name(self):
        while True:
            h = f"{random.getrandbits(40):010x}"
            name = f"_nameless.{h[:3]}.{h[3:7]}.{h[7:]}0"
            if name not in self.units:
                return name

    def block(self, name):
        kind, lines = self.units[name]
        return self.nl.join([f"{kind} : {name} {{"] + lines + ["}"])

    def result(self):
        text = UNIT.sub(lambda m: self.block(m[2]) if m[2] in self.changed else m[0], self.text)
        end = text.rstrip().rfind("}")
        extra = "".join(self.block(n) + self.nl + self.nl for n in self.added)
        return text[:end] + extra + text[end:]

    def owned(self, key):
        """[(назва, id)] куплених вантажівок (trucks) або причепів (trailers)."""
        found = []
        mine = {self.value(self.player, k) for k in
                ("assigned_truck", "assigned_trailer", "my_truck", "my_trailer")}
        for i, uid in enumerate(self.array(self.player, key), 1):
            if uid not in self.units:
                continue
            title = self.title(uid)
            plate = re.sub(r"<[^>]*>", "", (self.value(uid, "license_plate") or "").strip('"')).split("|")[0]
            mark = "★ " if uid in mine else ""
            found.append((f"{mark}{i}. {title}  {plate}".strip(), uid))
        return found

    def title(self, uid):
        for part in self.closure(uid):
            path = self.value(part, "data_path") or ""
            m = re.search(r"/def/vehicle/(?:truck|trailer|trailer_owned)/([^/]+)/", path)
            if m:
                return m[1].replace("_", " ").replace(".", " ").title()
        return "Без назви"

    def closure(self, root):
        """Юніт і все, на що він посилається (деталі, фарба, колеса, другий причіп)."""
        order, todo = [], [root]
        while todo:
            name = todo.pop(0)
            if name in order or name not in self.units:
                continue
            if not self.units[name][0].startswith(("vehicle", "trailer")):
                continue
            order.append(name)
            todo += [l.split(": ", 1)[1] for l in self.units[name][1] if ": " in l]
        return order


# ---------- код ----------
def pack(save, game, truck, trailer):
    names = save.closure(truck) + (save.closure(trailer) if trailer else [])
    data = {"v": 1, "game": game, "truck": truck, "trailer": trailer,
            "units": [[save.units[n][0], n, save.units[n][1]] for n in dict.fromkeys(names)]}
    return base64.b64encode(zlib.compress(json.dumps(data).encode(), 9)).decode()


def unpack(blob):
    """Дані прийшли від іншої людини, тому перевіряємо кожен рядок перед записом."""
    try:
        d = zlib.decompressobj()
        data = json.loads(d.decompress(base64.b64decode(blob), 2_000_000))
        names = set()
        for kind, name, lines in data["units"]:
            assert re.fullmatch(r"(vehicle|trailer)[a-z_]*", kind) and re.fullmatch(r"[\w.]+", name)
            assert all(LINE.match(l) for l in lines)
            names.add(name)
        assert data["v"] == 1 and data["truck"] in names and data["game"] in GAMES
        assert not data["trailer"] or data["trailer"] in names
    except (AssertionError, ValueError, KeyError, TypeError, zlib.error):
        raise RuntimeError("Код пошкоджений або від іншої версії трекера")
    return data


def free_slot(save):
    for name, (kind, _) in save.units.items():
        if kind != "garage":
            continue
        drivers = save.array(name, "drivers")
        for i, truck in enumerate(save.array(name, "vehicles")):
            if truck == "null" and i < len(drivers) and drivers[i] == "null":
                return name, i
    raise RuntimeError("Немає вільного місця в гаражі. Звільніть або купіть місце в грі.")


def empty_log(lines):
    out = []
    for line in lines:
        if re.match(r" \w+\[\d+\]:", line):
            continue
        key = line.split(":")[0].strip()
        if key == "stats_data" or key.startswith(("acc_", "total_")):
            line = f" {key}: 0"
        elif key == "history_age":
            line = " history_age: nil"
        out.append(line)
    return out


def add_log(save, key, kind, default):
    """Кожній машині гра веде окремий журнал: створюємо порожній."""
    if save.value(save.player, key) is None:
        return
    old = next((u for u in save.array(save.player, key) if u in save.units), None)
    if old:
        kind, lines = save.units[old][0], empty_log(save.units[old][1])
    elif default:
        lines = list(default)
    else:
        raise RuntimeError("Спочатку купіть у грі будь-який причіп, потім додавайте за кодом.")
    name = save.new_name()
    save.add_unit(kind, name, lines)
    save.append(save.player, key, name)


def install(save, data):
    garage, slot = free_slot(save)
    names = {}
    for kind, old, _ in data["units"]:
        if old.startswith("_nameless."):
            names[old] = save.new_name()
            while names[old] in list(names.values())[:-1]:
                names[old] = save.new_name()
    for kind, old, lines in data["units"]:
        new = names.get(old, old)
        if new in save.units:  # спільне іменоване визначення вже є
            continue
        lines = [re.sub(r": (_nameless\.[\w.]+)$", lambda m: ": " + names.get(m[1], "null"), l) for l in lines]
        save.add_unit(kind, new, lines)
        if kind == "trailer_def" and save.value(save.player, "trailer_defs") is not None:
            save.append(save.player, "trailer_defs", new)
    truck = names.get(data["truck"], data["truck"])
    add_log(save, "truck_profit_logs", "profit_log",
            [" stats_data: 0", " acc_distance_free: 0", " acc_distance_on_job: 0", " history_age: nil"])
    save.append(save.player, "trucks", truck)
    save.set_item(garage, "vehicles", slot, truck)
    if data["trailer"]:
        trailer = names.get(data["trailer"], data["trailer"])
        add_log(save, "trailer_utilization_logs", None, None)
        save.append(save.player, "trailers", trailer)
        if save.value(garage, "trailers") is not None:
            save.append(garage, "trailers", trailer)
    return garage.split(".", 1)[-1].replace("_", " ").title()


# ---------- вкладка ----------
def build(page, api, run, button, explain, navy, card, blue):
    def text(msg, color="white", size=10):
        w = tk.Label(page, text=msg, bg=navy, fg=color, font=("Exo 2", size), wraplength=800)
        w.pack(pady=2)
        return w

    grid = tk.Frame(page, bg=navy)

    def combo(row, title):
        tk.Label(grid, text=title, bg=navy, fg="white", font=("Exo 2", 10)).grid(row=row, column=0, sticky="e", padx=8)
        c = ttk.Combobox(grid, state="readonly", width=60)
        c.grid(row=row, column=1, pady=2)
        c.items = []
        return c

    def fill(box, items, extra=()):
        box.items = list(extra) + items
        box["values"] = [label for label, _ in box.items]
        box.set("")
        if box.items:
            box.current(0)

    def picked(box):
        i = box.current()
        return box.items[i][1] if i >= 0 else None

    text("Адмін створює код, водій вводить його й отримує таку саму вантажівку. Кожен код: один раз на водія.", blue)
    grid.pack(pady=4)
    game = combo(0, "Гра")
    profile = combo(1, "Профіль")
    slot = combo(2, "Збереження")
    truck = combo(3, "Вантажівка")
    trailer = combo(4, "Причіп")
    opened = {}

    def on_game(_=None):
        fill(profile, profiles(picked(game)))
        on_profile()

    def on_profile(_=None):
        fill(slot, saves(picked(profile)) if picked(profile) else [])
        on_slot()

    def on_slot(_=None):
        opened.clear()
        fill(truck, [])
        fill(trailer, [])
        note.config(text="")
        if not picked(slot):
            note.config(text="Збережень не знайдено. Зайдіть у гру, збережіться та натисніть «Оновити».")
            return
        try:
            save = Save(read_sii(picked(slot)))
            fill(truck, save.owned("trucks"))
            fill(trailer, save.owned("trailers"), [("Без причепа", None)])
            opened["ok"] = True
            note.config(text=f"Вантажівок: {len(truck.items)}, причепів: {len(trailer.items) - 1}\n{picked(slot)}")
        except (OSError, RuntimeError, ValueError) as e:
            note.config(text=str(e))

    def text_saves():
        name = picked(game)
        if running(name):
            return messagebox.showwarning("Гараж", "Спочатку закрийте гру")
        try:
            enable_text_saves(name)
        except OSError:
            return messagebox.showerror("Гараж", "Не знайдено config.cfg. Запустіть гру хоча б раз.")
        messagebox.showinfo("Гараж", "Увімкнено. Тепер зайдіть у гру, збережіться вручну і вийдіть.")

    def make_code():
        if not opened or not picked(truck):
            return messagebox.showinfo("Гараж", "Виберіть збереження та вантажівку")
        save = Save(read_sii(picked(slot)))
        blob = pack(save, picked(game), picked(truck), picked(trailer))
        if len(blob) > 49000:
            return messagebox.showerror("Гараж", "Забагато деталей для одного коду. Спробуйте без причепа.")
        title = truck.get() + (" + " + trailer.get() if picked(trailer) else "")

        def done(res, err):
            if err:
                return messagebox.showerror("Гараж", explain(err))
            code.delete(0, "end")
            code.insert(0, res["code"])
            page.clipboard_clear()
            page.clipboard_append(res["code"])
            note.config(text=f"Код {res['code']} скопійовано. Надішліть його водію.")

        run(lambda: api("share", game=picked_game, title=title, data=blob), done)

    def add():
        value = code.get().strip().upper()
        if not value or not opened:
            return messagebox.showinfo("Гараж", "Виберіть своє збереження та введіть код")
        name, path = picked(game), picked(slot)

        def done(res, err):
            if err:
                return messagebox.showerror("Гараж", explain(err))
            try:
                data = unpack(res["data"])
                if data["game"] != name:
                    raise RuntimeError(f"Цей код для гри {data['game']}")
                if running(name):
                    raise RuntimeError("Спочатку закрийте гру")
                save = Save(read_sii(path))
                city = install(save, data)  # поки що тільки в пам'яті
            except (OSError, RuntimeError, ValueError, KeyError, StopIteration, TypeError) as e:
                return messagebox.showerror("Гараж", str(e) or "Не вдалося змінити збереження")
            # сервер позначає код використаним, і лише після цього пишемо у файл
            run(lambda: api("claim", code=value, v=2), lambda r, e: finish(save, city, e))

        def finish(save, city, err):
            if err:
                return messagebox.showerror("Гараж", explain(err))
            try:
                if running(name):
                    raise RuntimeError("Гру запущено. Попросіть в адміна новий код і закрийте гру.")
                backup = f"{path}.hort_backup_{time.strftime('%Y%m%d_%H%M%S')}"
                shutil.copy(path, backup)
                write(path, save.result())
            except (OSError, RuntimeError) as e:
                return messagebox.showerror("Гараж", f"{e}\nКод уже зараховано: попросіть в адміна новий.")
            on_slot()
            messagebox.showinfo("Гараж", f"Додано в гараж: {city}.\nЗавантажте це збереження в грі.\n\n"
                                         f"Копія старого:\n{os.path.basename(backup)}")

        run(lambda: api("take", code=value, v=2), done)

    bar = tk.Frame(page, bg=navy)
    bar.pack()
    admin_bar = tk.Frame(bar, bg=navy)
    admin_bar.pack(side="left")
    button(bar, "Увімкнути текстові збереження", text_saves, False, "left")
    button(bar, "Оновити", on_game, False, "left")
    row = tk.Frame(page, bg=navy)
    row.pack()
    code = tk.Entry(row, width=14, justify="center", bg=card, fg="white", insertbackground="white",
                    relief="flat", font=("Russo One", 14))
    code.pack(side="left", ipady=6, padx=8)
    button(row, "Додати за кодом", add, side="left")
    note = text("", blue)

    picked_game = None

    def watch():
        auto_text_saves()
        page.after(30000, watch)  # якщо гра була відкрита, спрацює після її закриття

    watch()

    def game_changed(_=None):
        nonlocal picked_game
        picked_game = picked(game)
        on_game()

    page.bind("<Map>", lambda _: on_game())  # щоразу при відкритті вкладки список свіжий
    fill(game, [(n, n) for n in GAMES])
    game.bind("<<ComboboxSelected>>", game_changed)
    profile.bind("<<ComboboxSelected>>", on_profile)
    slot.bind("<<ComboboxSelected>>", on_slot)
    game_changed()
    # app.py викликає це лише для адміна
    return lambda: button(admin_bar, "Створити код", make_code, side="left")
