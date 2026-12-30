"""A simple desktop interface for the job watcher."""
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import webbrowser
from datetime import time
from pathlib import Path
from tkinter import messagebox, ttk
from urllib.parse import urlparse

import watcher
from us_states import STATES

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
DEFAULT_CONFIG = ROOT / "config.example.json"
ASSETS = ROOT / "assets"
LOCATION_DATA = ROOT / "data" / "us_locations.json"
EMAIL_KEYS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "ALERT_TO")
TASK_NAME = "JobSignalWatcherUI"
ANY_CITY = "Any city"
ANY_COUNTY = "Any county"


def load_config():
    with DEFAULT_CONFIG.open(encoding="utf-8-sig") as file:
        defaults = json.load(file)
    if not CONFIG.exists():
        return defaults
    with CONFIG.open(encoding="utf-8-sig") as file:
        config = json.load(file)
    existing = config.get("boards", []) + config.get("ui_disabled_boards", [])
    known = {(board["type"], board["name"]) for board in existing}
    config["boards"] = config.get("boards", []) + [
        board for board in defaults.get("boards", []) if (board["type"], board["name"]) not in known
    ]
    return config


def load_locations():
    with LOCATION_DATA.open(encoding="utf-8") as file:
        locations = json.load(file)["states"]
    if set(locations) != set(STATES):
        raise ValueError("The city and county data is incomplete.")
    return locations


def save_config(config):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=ROOT,
                                         prefix=".config-", suffix=".tmp", delete=False) as file:
            temp = Path(file.name)
            json.dump(config, file, indent=2, ensure_ascii=False)
            file.write("\n")
        temp.replace(CONFIG)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def keywords_from_config(config):
    if "ui_keywords" in config:
        return config["ui_keywords"]
    match = re.fullmatch(r"\\b\(([\w |\-]+)\)\\b", config.get("title_pattern", ""))
    return ", ".join(term.strip() for term in match.group(1).split("|")) if match else ""


def config_with_preferences(config, terms, remote_only, us_only, boards, selected, all_titles=False, us_state="",
                            us_city="", us_county=""):
    if not any(selected):
        raise ValueError("Choose at least one job source.")
    if us_state and us_state not in STATES:
        raise ValueError("Choose a valid U.S. state.")
    result = dict(config)
    keywords = [term.strip() for term in terms.split(",") if term.strip()]
    if keywords and not all_titles:
        result["title_pattern"] = r"(?<!\w)(?:" + "|".join(re.escape(term) for term in keywords) + r")(?!\w)"
        result["ui_keywords"] = ", ".join(keywords)
    elif not all_titles and result.get("ui_keywords"):
        raise ValueError("Enter at least one job title keyword.")
    result["all_titles"] = all_titles
    result["remote_only"] = remote_only
    result["us_only"] = us_only
    result["us_state"] = us_state
    result["us_city"] = us_city.strip()
    result["us_county"] = us_county.strip()
    result["boards"] = [board for board, enabled in zip(boards, selected) if enabled]
    result["ui_disabled_boards"] = [board for board, enabled in zip(boards, selected) if not enabled]
    return result


def windows_email_settings():
    if sys.platform != "win32":
        return {}
    import winreg

    values = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            for name in EMAIL_KEYS:
                try:
                    values[name] = winreg.QueryValueEx(key, name)[0]
                except FileNotFoundError:
                    pass
    except FileNotFoundError:
        pass
    return values


def process_environment():
    env = os.environ.copy()
    env.update(windows_email_settings())
    return env


def add_existing_gmail_account(config, env):
    if config.get("email_enabled", True) and "gmail_account" not in config:
        recipient = env.get("ALERT_TO") or env.get("SMTP_USER", "")
        if re.fullmatch(r"[^@\s]+@(?:gmail\.com|googlemail\.com)", recipient, re.I):
            config["gmail_account"] = recipient


def save_gmail(address, password):
    if sys.platform != "win32":
        raise OSError("Gmail setup in this app is available on Windows only.")
    if not re.fullmatch(r"[^@\s]+@(?:gmail\.com|googlemail\.com)", address, re.I):
        raise ValueError("Enter a valid Gmail address.")
    password = password.replace(" ", "")
    if not password:
        raise ValueError("Enter your Gmail app password.")
    import winreg

    values = {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587", "SMTP_USER": address,
              "SMTP_PASSWORD": password, "ALERT_TO": address}
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    os.environ.update(values)


def parse_result(line):
    if not line.startswith("- "):
        return None
    parts = line[2:].rstrip("\r\n").split(" | ", 3)
    if len(parts) != 4:
        return None
    return tuple(parts)


def validate_daily_time(value):
    if not re.fullmatch(r"\d{2}:\d{2}", value):
        raise ValueError("Enter a time in 24-hour format, such as 07:00 or 18:30.")
    try:
        time.fromisoformat(value)
    except ValueError:
        raise ValueError("Enter a valid time between 00:00 and 23:59.") from None
    return value


def schedule_command(at, replace=False):
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-File", str(ROOT / "scripts" / "register_task.ps1"), "-At", validate_daily_time(at), "-TaskName", TASK_NAME]
    if not replace:
        command.append("-NoReplace")
    return command


class JobWatcherApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Job Signal Watcher")
        self.root.geometry("1020x760")
        self.root.minsize(720, 600)
        self.first_run = not CONFIG.exists()
        self.config = load_config()
        self.locations = load_locations()
        self.boards = self.config.get("boards", []) + self.config.get("ui_disabled_boards", [])
        enabled_count = len(self.config.get("boards", []))
        self.source_vars = [tk.BooleanVar(value=i < enabled_count) for i in range(len(self.boards))]
        self.terms = tk.StringVar(value=keywords_from_config(self.config))
        self.all_titles = tk.BooleanVar(value=self.config.get("all_titles", False))
        self.remote = tk.BooleanVar(value=self.config.get("remote_only", False))
        self.us_only = tk.BooleanVar(value=self.config.get("us_only", False))
        state_code = self.config.get("us_state", "")
        if state_code and state_code not in STATES:
            raise ValueError(f"Unknown U.S. state in saved settings: {state_code}")
        self.state = tk.StringVar(value=STATES.get(state_code, "All states"))
        self.city = tk.StringVar(value=self.config.get("us_city", "") or ANY_CITY)
        self.county = tk.StringVar(value=self.config.get("us_county", "") or ANY_COUNTY)
        self.status = tk.StringVar(value="Ready. Preview results without sending alerts, or search for new jobs.")
        self.email_status = tk.StringVar()
        self.events = queue.Queue()
        self.process = None
        self.results = {}
        self.create_widgets()
        self.all_titles.trace_add("write", self.update_filter_controls)
        self.remote.trace_add("write", self.update_filter_controls)
        self.us_only.trace_add("write", self.update_filter_controls)
        self.state.trace_add("write", self.update_locality_options)
        self.update_locality_options(preserve=True)
        self.update_filter_controls()
        self.refresh_email_status()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self.handle_events)

    def show_first_run(self):
        if self.first_run:
            messagebox.showinfo(
                "Welcome to Job Signal Watcher",
                "Choose your job titles, location, and sources, then select Save search. "
                "Your choices will be available the next time you open the app.\n\n"
                "For email alerts, choose Email setup and enter your own Gmail address and app password. "
                "Email is optional and is not enabled until you set it up.",
                parent=self.root,
            )

    def close(self):
        if self.process is not None:
            if not messagebox.askyesno(
                    "Search in progress",
                    "Stop the search and close? An alert may already have been sent, "
                    "and searching again might send it twice.",
                    parent=self.root):
                return
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass
        self.root.destroy()

    def create_widgets(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI", 19, "bold"))
        style.configure("Subtitle.TLabel", font=("Segoe UI", 10))
        header = ttk.Frame(self.root, padding=(18, 14, 18, 8))
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="Job Signal Watcher", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="Find new opportunities without checking every job board.",
                  style="Subtitle.TLabel").pack(anchor="w")

        preferences = ttk.LabelFrame(self.root, text="Your search", padding=12)
        preferences.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 10))
        preferences.columnconfigure(1, weight=1)
        ttk.Checkbutton(preferences, text="All job titles", variable=self.all_titles).grid(
            row=0, column=1, sticky="w")
        ttk.Label(preferences, text="Job title keywords").grid(row=1, column=0, sticky="w", padx=(0, 10))
        self.terms_entry = ttk.Entry(preferences, textvariable=self.terms)
        self.terms_entry.grid(row=1, column=1, sticky="ew")
        ttk.Label(preferences, text="Separate words or phrases with commas.").grid(
            row=2, column=1, sticky="w", pady=(3, 5))
        checks = ttk.Frame(preferences)
        checks.grid(row=3, column=1, sticky="w")
        ttk.Checkbutton(checks, text="Remote jobs only", variable=self.remote).pack(side="left", padx=(0, 20))
        ttk.Checkbutton(checks, text="United States only (strict)", variable=self.us_only).pack(side="left")
        self.state_frame = ttk.Frame(preferences)
        self.state_frame.grid(row=4, column=1, sticky="w", pady=(5, 0))
        state_row = ttk.Frame(self.state_frame)
        state_row.pack(anchor="w")
        ttk.Label(state_row, text="State").pack(side="left", padx=(0, 10))
        self.state_menu = ttk.Combobox(state_row, textvariable=self.state, state="readonly",
                                       values=["All states", *sorted(STATES.values())], width=24)
        self.state_menu.pack(side="left")
        ttk.Label(state_row, text="City").pack(side="left", padx=(12, 4))
        self.city_menu = ttk.Combobox(state_row, textvariable=self.city, state="disabled", width=24)
        self.city_menu.pack(side="left")
        county_row = ttk.Frame(self.state_frame)
        county_row.pack(anchor="w", pady=(5, 0))
        ttk.Label(county_row, text="County").pack(side="left", padx=(0, 10))
        self.county_menu = ttk.Combobox(county_row, textvariable=self.county, state="disabled", width=40)
        self.county_menu.pack(side="left")
        ttk.Label(preferences, text="Choose a state for city and county; places have over 10,000 residents.\n"
                                   "County must be listed; strict U.S. filtering excludes unclear locations.").grid(
            row=5, column=1, sticky="w", pady=(3, 5))
        ttk.Label(preferences, text="Job sources").grid(row=6, column=0, sticky="nw", padx=(0, 10))
        sources = ttk.Frame(preferences)
        sources.grid(row=6, column=1, sticky="ew")
        for index, (board, variable) in enumerate(zip(self.boards, self.source_vars)):
            ttk.Checkbutton(sources, text=board["name"], variable=variable).grid(
                row=index // 4, column=index % 4, sticky="w", padx=(0, 18))

        results = ttk.LabelFrame(self.root, text="Results", padding=10)
        results.grid(row=2, column=0, sticky="nsew", padx=18)
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(results, columns=("company", "title", "location"), show="headings", selectmode="browse")
        for key, text, width in (("company", "Company / source", 180), ("title", "Job title", 360),
                                 ("location", "Location", 240)):
            self.table.heading(key, text=text)
            self.table.column(key, width=width, minwidth=80)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(results, command=self.table.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.bind("<Double-1>", lambda event: self.open_selected())
        result_actions = ttk.Frame(results)
        result_actions.grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Button(result_actions, text="Open selected job", command=self.open_selected).pack(side="left", padx=(0, 8))
        self.history_button = ttk.Button(result_actions, text="Show saved jobs", command=self.show_saved)
        self.history_button.pack(side="left")
        ttk.Label(results, text="Select a job and open it, or double-click a row.").grid(row=2, column=0, sticky="w")

        footer = ttk.Frame(self.root, padding=(18, 10, 18, 14))
        footer.grid(row=3, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        actions = ttk.Frame(footer)
        actions.grid(row=0, column=0, sticky="w")
        self.preview_button = ttk.Button(actions, text="Preview new jobs", command=lambda: self.start_search(True))
        self.preview_button.pack(side="left", padx=(0, 8))
        self.run_button = ttk.Button(actions, text="Search and send alerts", command=lambda: self.start_search(False))
        self.run_button.pack(side="left", padx=(0, 8))
        self.save_button = ttk.Button(actions, text="Save search", command=self.save_preferences)
        self.save_button.pack(side="left", padx=(0, 8))
        setup = ttk.Frame(footer)
        setup.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.email_button = ttk.Button(setup, text="Email setup", command=self.email_setup)
        self.email_button.pack(side="left", padx=(0, 8))
        self.email_test_button = ttk.Button(setup, text="Send test email", command=self.send_test_email)
        self.email_test_button.pack(side="left", padx=(0, 8))
        self.schedule_button = ttk.Button(setup, text="Schedule daily", command=self.schedule_daily)
        self.schedule_button.pack(side="left")
        ttk.Label(footer, textvariable=self.email_status).grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Label(footer, textvariable=self.status, wraplength=950).grid(row=3, column=0, sticky="w", pady=(4, 0))

    def update_filter_controls(self, *_):
        self.terms_entry.configure(state="disabled" if self.all_titles.get() else "normal")
        if self.us_only.get() and not self.remote.get():
            self.state_frame.grid()
        else:
            self.state_frame.grid_remove()

    def update_locality_options(self, *_, preserve=False):
        state = self.selected_state()
        choices = self.locations[state] if state else {"cities": [], "counties": []}
        cities = [item["name"] for item in choices["cities"]]
        counties = choices["counties"]
        self.city_menu.configure(values=[ANY_CITY, *cities], state="readonly" if state else "disabled")
        self.county_menu.configure(values=[ANY_COUNTY, *counties], state="readonly" if state else "disabled")
        if not preserve:
            self.city.set(ANY_CITY)
            self.county.set(ANY_COUNTY)
            return
        city_matches = [name for name in cities if name.casefold() == self.city.get().strip().casefold()]
        county_matches = [name for name in counties
                          if watcher.county_name(name) == watcher.county_name(self.county.get())]
        if len(city_matches) == 1:
            self.city.set(city_matches[0])
        if len(county_matches) == 1:
            self.county.set(county_matches[0])

    def selected_state(self):
        name = self.state.get()
        if name == "All states":
            return ""
        for code, state_name in STATES.items():
            if name == state_name:
                return code
        raise ValueError("Choose a valid U.S. state.")

    def selected_localities(self):
        city = self.city.get().strip()
        county = self.county.get().strip()
        city = "" if city == ANY_CITY else city
        county = "" if county == ANY_COUNTY else county
        if self.us_only.get() and not self.remote.get():
            state = self.selected_state()
            if not state and (city or county):
                raise ValueError("Choose a state for the previously saved city or county filter.")
            if city and city not in self.city_menu["values"]:
                raise ValueError("Choose a listed city or Any city; the previously saved city is unavailable.")
            if county and county not in self.county_menu["values"]:
                raise ValueError("Choose a listed county or Any county; the previously saved county is unavailable.")
        return city, county

    def refresh_email_status(self):
        try:
            env = process_environment()
            configured = self.config.get("email_enabled", True) and all(
                env.get(key) for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))
            self.email_status.set("Email alerts: configured" if configured else "Email alerts: not configured")
        except OSError as error:
            self.email_status.set(f"Cannot read email settings: {error}")

    def save_preferences(self):
        try:
            city, county = self.selected_localities()
            config = config_with_preferences(self.config, self.terms.get(), self.remote.get(),
                                             self.us_only.get(), self.boards,
                                             [variable.get() for variable in self.source_vars],
                                             self.all_titles.get(), self.selected_state(),
                                             city, county)
            add_existing_gmail_account(config, process_environment())
            save_config(config)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save search", str(error), parent=self.root)
            return False
        self.config = config
        self.status.set("Search saved on this computer.")
        return True

    def set_busy(self, busy):
        for button in (self.preview_button, self.run_button, self.save_button, self.email_button,
                       self.email_test_button, self.schedule_button, self.history_button):
            button.configure(state="disabled" if busy else "normal")

    def send_test_email(self):
        try:
            env = process_environment()
        except OSError as error:
            messagebox.showerror("Could not read email settings", str(error), parent=self.root)
            return
        if not self.config.get("email_enabled", True) or not all(
                env.get(key) for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")):
            messagebox.showinfo("Set up email first", "Choose Email setup before sending a test.", parent=self.root)
            return
        self.set_busy(True)
        self.status.set("Sending a test email...")

        def send():
            script = ("import watcher; watcher.send_email([{'company':'Job watcher test',"
                      "'title':'Test listing','location':'United States','url':'https://example.com'}])")
            try:
                result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env,
                                        capture_output=True, text=True, timeout=60,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                error = result.stderr.strip() if result.returncode else ""
            except (OSError, subprocess.SubprocessError) as exc:
                error = str(exc)
            self.events.put(("email_test", error))

        threading.Thread(target=send, daemon=True).start()

    def start_search(self, preview):
        if self.process is not None or not self.save_preferences():
            return
        self.table.delete(*self.table.get_children())
        self.results.clear()
        command = [sys.executable, "-u", str(ROOT / "watcher.py")]
        if preview:
            command.append("--dry-run")
        try:
            env = process_environment()
            env["PYTHONIOENCODING"] = "utf-8"
            self.process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            messagebox.showerror("Could not start search", str(error), parent=self.root)
            return
        self.set_busy(True)
        self.status.set("Searching job boards. This may take several minutes; please keep this window open.")
        threading.Thread(target=self.read_process, args=(self.process, preview), daemon=True).start()

    def read_process(self, process, preview):
        for line in process.stdout:
            self.events.put(("line", line))
        process.stdout.close()
        self.events.put(("done", (process.wait(), preview)))

    def add_result(self, result):
        company, title, location, url = result
        row = self.table.insert("", "end", values=(company, title, location))
        self.results[row] = url

    def show_saved(self):
        try:
            city, county = self.selected_localities()
            path = ROOT / "matches.md"
            if not path.exists():
                self.status.set("No saved jobs yet. Use Search and send alerts to save new matches.")
                return
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not read saved jobs", str(error), parent=self.root)
            return
        self.table.delete(*self.table.get_children())
        self.results.clear()
        local = self.us_only.get() and not self.remote.get()
        state = self.selected_state() if local else None
        city = city if local else ""
        county = county if local else ""
        for line in lines:
            result = parse_result(line)
            if result and (not self.us_only.get() or watcher.is_us_location(result[2], state, city, county)):
                self.add_result(result)
        self.status.set(f"Showing {len(self.results)} saved jobs. Your current U.S. filter applies.")

    def handle_events(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "line":
                    result = parse_result(value)
                    if result:
                        self.add_result(result)
                    elif value.strip():
                        self.status.set(value.strip())
                elif kind == "done":
                    code, preview = value
                    self.process = None
                    self.set_busy(False)
                    if code:
                        self.status.set("Search finished with errors. Some sources or alerts may have failed; see watcher.log.")
                        messagebox.showerror("Search incomplete",
                                             "The search did not finish successfully. See watcher.log for details.",
                                             parent=self.root)
                    elif preview:
                        self.status.set(f"Preview complete: {len(self.results)} new jobs. No alerts were sent.")
                    else:
                        email = "Email alerts are configured." if "configured" == self.email_status.get().split(": ")[-1] else "Email alerts are not configured."
                        self.status.set(f"Search complete: {len(self.results)} new jobs. {email}")
                elif kind == "email_test":
                    self.set_busy(False)
                    if value:
                        self.status.set("Test email failed.")
                        messagebox.showerror("Test email failed", value[-1200:], parent=self.root)
                    else:
                        self.status.set("Test email sent. Check your inbox and spam folder.")
                        messagebox.showinfo("Test email sent", "Check your inbox and spam folder.", parent=self.root)
        except queue.Empty:
            pass
        self.root.after(100, self.handle_events)

    def open_selected(self):
        selected = self.table.selection()
        if not selected:
            messagebox.showinfo("Select a job", "Select a job first.", parent=self.root)
            return
        url = self.results.get(selected[0], "")
        if urlparse(url).scheme.lower() not in ("http", "https"):
            messagebox.showerror("No job link", "This listing does not have a usable web link.", parent=self.root)
            return
        webbrowser.open(url)

    def email_setup(self):
        if sys.platform != "win32":
            messagebox.showinfo("Email setup", "Gmail setup in the app is available on Windows. "
                                "See README.md for other systems.", parent=self.root)
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Set up Gmail alerts")
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Set up Gmail alerts", font=("Segoe UI", 15, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="1. Turn on Google 2-Step Verification and create an app password.\n"
                  "2. Enter your Gmail address and app password below.\n"
                  "The password is saved as readable Windows user environment data; other apps\n"
                  "running as your user may be able to read it.", justify="left").grid(
                      row=1, column=0, columnspan=2, sticky="w", pady=10)
        ttk.Button(frame, text="Create a Google app password",
                   command=lambda: webbrowser.open("https://myaccount.google.com/apppasswords")).grid(
                       row=2, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(frame, text="Gmail address").grid(row=3, column=0, sticky="w")
        address = ttk.Entry(frame, width=38)
        address.grid(row=3, column=1, sticky="ew", pady=3)
        if self.config.get("email_enabled", True):
            address.insert(0, process_environment().get("SMTP_USER", ""))
        ttk.Label(frame, text="App password").grid(row=4, column=0, sticky="w")
        password = ttk.Entry(frame, show="*", width=38)
        password.grid(row=4, column=1, sticky="ew", pady=3)

        def save():
            try:
                save_gmail(address.get().strip(), password.get())
                config = {**self.config, "gmail_account": address.get().strip(), "email_enabled": True}
                save_config(config)
                self.config = config
            except (OSError, ValueError) as error:
                messagebox.showerror("Could not save email settings", str(error), parent=dialog)
                return
            password.delete(0, "end")
            self.refresh_email_status()
            self.status.set("Gmail settings saved. New searches can send email alerts.")
            dialog.destroy()

        ttk.Button(frame, text="Save Gmail settings", command=save).grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))

    def schedule_daily(self):
        if sys.platform != "win32":
            messagebox.showinfo("Schedule daily", "Automatic scheduling in the app is available on Windows only.",
                                parent=self.root)
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Schedule daily searches")
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Schedule a daily search", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(frame, text="The computer must be on or wake later to catch up.\n"
                  "Windows notifications need you to be signed in. Other scheduled copies\n"
                  "of the watcher can also send alerts, so check for duplicates.", justify="left").pack(anchor="w", pady=10)
        row = ttk.Frame(frame)
        row.pack(anchor="w")
        ttk.Label(row, text="Time (24-hour, e.g. 07:00)").pack(side="left", padx=(0, 10))
        entry = ttk.Entry(row, width=8)
        entry.insert(0, "07:00")
        entry.pack(side="left")

        def save():
            try:
                at = validate_daily_time(entry.get().strip())
                existing = subprocess.run(["schtasks.exe", "/Query", "/TN", TASK_NAME], capture_output=True,
                                          text=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
                if existing.returncode == 0 and not messagebox.askyesno(
                        "Replace existing schedule?",
                        "A Job Signal Watcher UI schedule already exists. Replace it?",
                        parent=dialog):
                    return
                if not self.save_preferences():
                    return
                command = schedule_command(at, replace=existing.returncode == 0)
                result = subprocess.run(
                    command,
                    capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
                if result.returncode:
                    raise OSError(result.stderr.strip() or result.stdout.strip() or "Windows refused the schedule.")
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                messagebox.showerror("Could not schedule search", str(error), parent=dialog)
                return
            self.status.set(f"Daily search scheduled for {at}. Other watcher schedules were not changed.")
            dialog.destroy()

        ttk.Button(frame, text="Save daily schedule", command=save).pack(anchor="e", pady=(12, 0))


def show_splash(root, icon):
    splash = tk.Toplevel(root, background="#0b1631")
    splash.withdraw()
    splash.overrideredirect(True)
    frame = tk.Frame(splash, background="#0b1631", highlightbackground="#24496c", highlightthickness=1)
    frame.pack(fill="both", expand=True)
    splash.logo = icon.subsample(2)
    tk.Label(frame, image=splash.logo, background="#0b1631").pack(pady=(15, 2))
    tk.Label(frame, text="Job Signal Watcher", font=("Segoe UI", 20, "bold"),
             foreground="#ffffff", background="#0b1631").pack()
    tk.Label(frame, text="Find your next opportunity.", font=("Segoe UI", 11),
             foreground="#b8d2df", background="#0b1631").pack(pady=(4, 0))
    tk.Label(frame, text="Starting up...", font=("Segoe UI", 9),
             foreground="#56e3cd", background="#0b1631").pack(pady=(18, 0))
    root.update_idletasks()
    width, height = max(460, frame.winfo_reqwidth()), max(310, frame.winfo_reqheight())
    x = max(0, (splash.winfo_screenwidth() - width) // 2)
    y = max(0, (splash.winfo_screenheight() - height) // 2)
    splash.geometry(f"{width}x{height}+{x}+{y}")
    splash.deiconify()
    root.update()
    return splash


def finish_startup(root, splash):
    splash.destroy()
    root.deiconify()


def main():
    root = tk.Tk()
    root.withdraw()
    splash = None
    try:
        icon = tk.PhotoImage(file=str(ASSETS / "app-icon.png"))
        root.iconphoto(True, icon)
        if sys.platform == "win32":
            root.iconbitmap(str(ASSETS / "app-icon.ico"))
        splash = show_splash(root, icon)
        application = JobWatcherApp(root)
    except (OSError, ValueError, KeyError, tk.TclError) as error:
        if splash is not None:
            splash.destroy()
        messagebox.showerror("Could not open Job Signal Watcher", str(error), parent=root)
        root.destroy()
        return 1
    def start():
        finish_startup(root, splash)
        application.show_first_run()

    root.after(800, start)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
