# -*- coding: utf-8 -*-
"""
AutoClicker Pro — автокликер для любых приложений и игр.
Режимы: Клик | Зажим (держим кнопку мыши) | Тап (нажатие-отпускание)
Горячая клавиша запускает и останавливает работу.
"""

import os
import json
import random
import threading
import time
import queue
import sys

import tkinter as tk
from tkinter import ttk, messagebox

from pynput.mouse import Controller as MouseController, Button as MouseButton
from pynput.keyboard import Listener, Key, KeyCode

APP_NAME = "AutoClicker Pro"
SETTINGS_PATH = os.path.join(os.path.expanduser("~"), ".autoclicker_pro.json")

# ---------- Палитра ----------
BG          = "#0f1420"   # фон окна
CARD        = "#1a2233"   # карточка
CARD_LIGHT  = "#222c42"   # вложенная панель
ACCENT      = "#38bdf8"   # акцент (голубой)
ACCENT_DK   = "#0284c7"   # darker accent для нажатого
GREEN       = "#22c55e"
RED         = "#ef4444"
ORANGE      = "#f59e0b"
TEXT        = "#e5e7eb"
TEXT_DIM    = "#94a3b8"
BORDER      = "#2d3a55"

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI", 20, "bold")
FONT_SMALL = ("Segoe UI", 9)


# ---------- Помогаторы для клавиш ----------
def key_id(key):
    """Нормализованный идентификатор клавиши."""
    if isinstance(key, KeyCode):
        ch = key.char
        if ch is not None:
            return ch.lower()
        return key.name.lower()
    n = key.name.lower()
    if n in ("ctrl_l", "ctrl_r"):
        n = "ctrl"
    if n in ("shift_l", "shift_r"):
        n = "shift"
    if n in ("alt_l", "alt_r", "alt_gr"):
        n = "alt"
    return n


def pretty(kid):
    pretty_map = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "cmd": "Win"}
    return pretty_map.get(kid, kid.upper())


def combo_display(ids):
    return " + ".join(sorted(pretty(i) for i in ids))


def mouse_button_name(idx):
    return {0: MouseButton.left, 1: MouseButton.right,
            2: MouseButton.middle}[idx]


class AutoClickerApp:
    def __init__(self, root):
        self.root = root
        self.mouse = MouseController()
        self.q = queue.Queue()
        self.hotkey_ids = None          # frozenset нормальных id
        self.capturing = False
        self._pressed = set()           # сейчас нажатые клавиши (id)
        self._capture_buffer = set()
        self.running = False
        self._thread = None
        self._stop_evt = threading.Event()
        self._action_ack = threading.Event()
        self.activations = 0
        self.start_ts = None

        self._load_settings()
        self._build_ui()
        self._apply_theme()
        self._refresh_hotkey_display()
        self._set_status("ожидание")

        # слушатель клавиш — всегда работает
        self.kb_listener = Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )
        self.kb_listener.daemon = True
        self.kb_listener.start()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(20, self._poll_queue)
        self.root.after(500, self._tick_stats)

        if self.vars_autostart.get():
            self.root.after(600, self.start_work)

    # ---------------- Настройки ----------------
    def _default_settings(self):
        return {
            "mode": "click",
            "button": 0,
            "interval": 150,
            "jitter_on": True,
            "jitter_min": 0,
            "jitter_max": 60,
            "fixed": False,
            "x": 0,
            "y": 0,
            "autostart": False,
            "hotkey": None,
        }

    def _load_settings(self):
        s = self._default_settings()
        try:
            if os.path.exists(SETTINGS_PATH):
                with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    s.update({k: v for k, v in loaded.items() if k in s})
        except Exception:
            pass
        self.settings = s
        if s["hotkey"]:
            self.hotkey_ids = frozenset(s["hotkey"])

    def _save_settings(self):
        try:
            self.settings["hotkey"] = (
                sorted(self.hotkey_ids) if self.hotkey_ids else None
            )
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ---------------- UI ----------------
    def _apply_theme(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=TEXT, font=FONT)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=FONT)
        style.configure("Dim.TLabel", background=BG, foreground=TEXT_DIM, font=FONT_SMALL)
        style.configure("TButton", font=FONT_B)
        style.configure("TScale", background=CARD, troughcolor=CARD_LIGHT,
                        troughrelief="flat")
        style.configure("TSpinbox", fieldbackground=CARD_LIGHT, background=CARD_LIGHT,
                        foreground=TEXT, arrowcolor=ACCENT, bordercolor=BORDER)
        style.configure("TEntry", fieldbackground=CARD_LIGHT, foreground=TEXT,
                        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)

    def _card(self, parent, padx=14, pady=12):
        c = ttk.Frame(parent, style="Card.TFrame")
        c.pack(fill="x", padx=padx, pady=pady)
        return c

    def _build_ui(self):
        self.root.title(APP_NAME)
        self.root.configure(bg=BG)
        self.root.minsize(430, 640)

        # ---------- Заголовок ----------
        head = ttk.Frame(self.root, style="TFrame")
        head.pack(fill="x", padx=20, pady=(18, 6))
        tk.Label(head, text="🖱️  AutoClicker Pro", bg=BG, fg=TEXT,
                 font=FONT_TITLE).pack(side="left")
        self.status_lbl = tk.Label(
            head, text="●  ОЖИДАНИЕ", bg=CARD_LIGHT, fg=TEXT_DIM,
            font=("Segoe UI", 9, "bold"), padx=10, pady=3,
            relief="flat",
        )
        self.status_lbl.pack(side="right")
        tk.Label(head, text="Автокликер для игр и любых приложений", bg=BG,
                 fg=TEXT_DIM, font=FONT_SMALL).pack(side="left", padx=10)

        main = ttk.Frame(self.root, style="TFrame")
        main.pack(fill="both", expand=True, padx=14, pady=8)

        # ---------- Режим ----------
        card = self._card(main)
        tk.Label(card, text="РЕЖИМ", bg=CARD, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        mode_row = tk.Frame(card, bg=CARD)
        mode_row.pack(fill="x", pady=(6, 4))
        self.mode_var = tk.IntVar(value=self._mode_index())
        modes = [
            ("🖱️  Клик", "click"),
            ("✊  Зажим", "hold"),
            ("👆  Тап", "press_release"),
        ]
        for i, (label, val) in enumerate(modes):
            b = tk.Button(
                mode_row, text=label, bg=CARD_LIGHT, fg=TEXT,
                font=FONT_B, relief="flat", height=2, cursor="hand2",
                activebackground=ACCENT_DK, activeforeground="#ffffff",
                borderwidth=1,
            )
            b.pack(side="left", fill="x", expand=True, padx=3)
            b.config(command=lambda i=i: self._set_mode(i))
            b._mode_value = val
        # сохраняем кнопки для перекрашивания
        self._mode_btn_widgets = list(mode_row.pack_slaves())
        self._repaint_mode()
        tk.Label(card, text="Клик — одиночное нажатие · Зажим — кнопка удерживается "
                            "до остановки · Тап — нажатие и отпускание",
                 bg=CARD, fg=TEXT_DIM, font=FONT_SMALL).pack(anchor="w", pady=(2, 0))

        # ---------- Кнопка мыши ----------
        card = self._card(main)
        tk.Label(card, text="КНОПКА МЫШИ", bg=CARD, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        btn_row = tk.Frame(card, bg=CARD)
        btn_row.pack(fill="x", pady=(6, 4))
        self.button_var = tk.IntVar(value=self.settings["button"])
        for i, label in enumerate(["🖱  Левая", "🖱  Правая", "🖱  Средняя"]):
            b = tk.Button(
                btn_row, text=label, bg=CARD_LIGHT, fg=TEXT, font=FONT,
                relief="flat", height=2, cursor="hand2",
                activebackground=ACCENT_DK, activeforeground="#ffffff",
            )
            b.pack(side="left", fill="x", expand=True, padx=3)
            b.config(command=lambda i=i: self._set_button(i))
            b._btn_index = i
        self._button_btns = list(btn_row.pack_slaves())
        self._repaint_button()

        # ---------- Интервал ----------
        card = self._card(main)
        tk.Label(card, text="ИНТЕРВАЛ МЕЖУ ДЕЙСТВИЯЯМИ (мс)", bg=CARD, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.interval_var = tk.IntVar(value=int(self.settings["interval"]))
        self.interval_lbl = tk.Label(card, text=f"{self.settings['interval']} мс",
                                     bg=CARD, fg=TEXT, font=FONT_B)
        self.interval_lbl.pack(anchor="e", pady=(6, 0))
        ttk.Scale(card, from_=1, to=5000, variable=self.interval_var,
                  command=self._on_interval).pack(fill="x", pady=(4, 6))

        # отклонение
        jitter_row = tk.Frame(card, bg=CARD)
        jitter_row.pack(fill="x", pady=(0, 2))
        self.jitter_var = tk.BooleanVar(value=self.settings["jitter_on"])
        tk.Checkbutton(jitter_row, text="Случайное отклонение (мс)", bg=CARD,
                       fg=TEXT, variable=self.jitter_var,
                       activebackground=CARD, selectcolor=CARD_LIGHT,
                       command=self._save_on_change, font=FONT).pack(side="left")
        self.jmin = tk.Spinbox(jitter_row, from_=0, to=3000, width=5,
                               bg=CARD_LIGHT, fg=TEXT, relief="flat",
                               font=FONT, buttonbackground=CARD_LIGHT)
        self.jmin.insert(0, self.settings["jitter_min"])
        self.jmin.pack(side="left", padx=(8, 4))
        tk.Label(jitter_row, text="–", bg=CARD, fg=TEXT_DIM).pack(side="left")
        self.jmax = tk.Spinbox(jitter_row, from_=0, to=3000, width=5,
                               bg=CARD_LIGHT, fg=TEXT, relief="flat",
                               font=FONT, buttonbackground=CARD_LIGHT)
        self.jmax.insert(0, self.settings["jitter_max"])
        self.jmax.pack(side="left", padx=(4, 0))
        self.jitter_var.trace_add("write", lambda *a: self._toggle_jitter_state())
        self._toggle_jitter_state()

        # ---------- Точка клика ----------
        card = self._card(main)
        tk.Label(card, text="ТОЧКА КЛИКА", bg=CARD, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.fixed_var = tk.BooleanVar(value=self.settings["fixed"])
        tk.Checkbutton(card, text="Кликать в фиксированной точке", bg=CARD, fg=TEXT,
                       variable=self.fixed_var, activebackground=CARD,
                       selectcolor=CARD_LIGHT, command=self._toggle_fixed_state,
                       font=FONT).pack(anchor="w", pady=(6, 4))

        point_row = tk.Frame(card, bg=CARD)
        point_row.pack(fill="x")
        tk.Label(point_row, text="X", bg=CARD, fg=TEXT_DIM).pack(side="left")
        self.x_sp = tk.Spinbox(point_row, from_=-99999, to=99999, width=8,
                               bg=CARD_LIGHT, fg=TEXT, relief="flat",
                               font=FONT, buttonbackground=CARD_LIGHT)
        self.x_sp.insert(0, self.settings["x"])
        self.x_sp.pack(side="left", padx=(4, 12))
        tk.Label(point_row, text="Y", bg=CARD, fg=TEXT_DIM).pack(side="left")
        self.y_sp = tk.Spinbox(point_row, from_=-99999, to=99999, width=8,
                               bg=CARD_LIGHT, fg=TEXT, relief="flat",
                               font=FONT, buttonbackground=CARD_LIGHT)
        self.y_sp.insert(0, self.settings["y"])
        self.y_sp.pack(side="left", padx=(4, 12))
        tk.Button(point_row, text="📍 Захватить позицию", bg=CARD_LIGHT, fg=ACCENT,
                  font=FONT_B, relief="flat", cursor="hand2",
                  activebackground=ACCENT_DK, activeforeground="#ffffff",
                  command=self._capture_position).pack(side="left")
        self._toggle_fixed_state()

        # ---------- Горячая клавиша ----------
        card = self._card(main)
        tk.Label(card, text="ГОРЯЧАЯ КЛАВИША  (запуск / остановка)", bg=CARD,
                 fg=ACCENT, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        hk_row = tk.Frame(card, bg=CARD)
        hk_row.pack(fill="x", pady=(6, 4))
        self.hotkey_entry = tk.Entry(hk_row, bg=CARD_LIGHT, fg=ACCENT,
                                     relief="flat", font=FONT_B, width=20,
                                     insertwidth=0, justify="center")
        self.hotkey_entry.config(state="readonly")
        self.hotkey_entry.pack(side="left", fill="x", expand=True)
        tk.Button(hk_row, text="⌨ Захватить", bg=CARD_LIGHT, fg=TEXT,
                  font=FONT_B, relief="flat", cursor="hand2",
                  activebackground=ACCENT_DK, activeforeground="#ffffff",
                  command=self._start_capture).pack(side="left", padx=(8, 0))

        # ---------- Запуск ----------
        card = self._card(main)
        btn_row2 = tk.Frame(card, bg=CARD)
        btn_row2.pack(fill="x")
        self.start_btn = tk.Button(
            btn_row2, text="▶  ЗАПУСК", bg=GREEN, fg="#06210f",
            font=("Segoe UI", 12, "bold"), relief="flat", height=2,
            cursor="hand2", activebackground="#16a34a",
            command=self.start_work,
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.stop_btn = tk.Button(
            btn_row2, text="⏹  СТОП", bg=RED, fg="#2b0a0a",
            font=("Segoe UI", 12, "bold"), relief="flat", height=2,
            cursor="hand2", activebackground="#b91c1c",
            command=self.stop_work, state="disabled",
        )
        self.stop_btn.pack(side="left", fill="x", expand=True, padx=(6, 0))

        self.vars_autostart = tk.BooleanVar(value=self.settings["autostart"])
        tk.Checkbutton(card, text="Запускать при старте приложения", bg=CARD,
                       fg=TEXT_DIM, variable=self.vars_autostart,
                       activebackground=CARD, selectcolor=CARD_LIGHT,
                       command=lambda: self._save_setting("autostart",
                                                           self.vars_autostart.get()),
                       font=FONT_SMALL).pack(anchor="w", pady=(6, 0))

        # ---------- Статистика ----------
        card = self._card(main)
        stats_row = tk.Frame(card, bg=CARD)
        stats_row.pack(fill="x")
        self.stat_clicks = tk.Label(stats_row, text="Кликов: 0", bg=CARD,
                                    fg=TEXT, font=FONT_B)
        self.stat_clicks.pack(side="left")
        self.stat_time = tk.Label(stats_row, text="Время: 00:00", bg=CARD,
                                  fg=TEXT, font=FONT_B)
        self.stat_time.pack(side="right")

        tk.Label(self.root, text="Горячая клавиша запускает и останавливает работу • "
                                 "настройки сохраняются автоматически",
                 bg=BG, fg=TEXT_DIM, font=FONT_SMALL).pack(pady=(4, 12))

    def _mode_index(self):
        return {"click": 0, "hold": 1, "press_release": 2}[self.settings["mode"]]

    def _set_mode(self, idx):
        vals = ["click", "hold", "press_release"]
        self._save_setting("mode", vals[idx])
        self._repaint_mode(idx)

    def _repaint_mode(self, idx=None):
        if idx is None:
            idx = self._mode_index()
        for i, b in enumerate(self._mode_btn_widgets):
            if i == idx:
                b.config(bg=ACCENT_DK, fg="#ffffff")
            else:
                b.config(bg=CARD_LIGHT, fg=TEXT)

    def _set_button(self, idx):
        self._save_setting("button", idx)
        self._repaint_button(idx)

    def _repaint_button(self, idx=None):
        if idx is None:
            idx = self.settings["button"]
        for i, b in enumerate(self._button_btns):
            if i == idx:
                b.config(bg=ACCENT_DK, fg="#ffffff")
            else:
                b.config(bg=CARD_LIGHT, fg=TEXT)

    def _on_interval(self, _=None):
        val = int(self.interval_var.get())
        self.interval_lbl.config(text=f"{val} мс")
        self._save_setting("interval", val)

    def _toggle_jitter_state(self):
        state = "normal" if self.jitter_var.get() else "disabled"
        for sp in (self.jmin, self.jmax):
            sp.config(state=state)

    def _save_on_change(self):
        try:
            self._save_setting("jitter_on", self.jitter_var.get())
            self._save_setting("jitter_min", int(self.jmin.get()) if self.jmin.get() else 0)
            self._save_setting("jitter_max", int(self.jmax.get()) if self.jmax.get() else 0)
        except Exception:
            pass

    def _toggle_fixed_state(self):
        state = "normal" if self.fixed_var.get() else "disabled"
        for w in (self.x_sp, self.y_sp):
            w.config(state=state)

    def _capture_position(self):
        try:
            x, y = self.mouse.position
            self.x_sp.delete(0, "end")
            self.x_sp.insert(0, x)
            self.y_sp.delete(0, "end")
            self.y_sp.insert(0, y)
            self._save_setting("x", x)
            self._save_setting("y", y)
            self._flash(self.x_sp, "captured")
        except Exception:
            pass

    def _flash(self, widget, color):
        orig = widget.cget("bg")
        widget.config(bg=color)
        self.root.after(250, lambda: widget.config(bg=orig))

    def _refresh_hotkey_display(self):
        if self.hotkey_ids:
            self.hotkey_entry.config(state="normal")
            self.hotkey_entry.delete(0, "end")
            self.hotkey_entry.insert(0, combo_display(self.hotkey_ids))
            self.hotkey_entry.config(state="readonly")
        else:
            self.hotkey_entry.config(state="normal")
            self.hotkey_entry.delete(0, "end")
            self.hotkey_entry.insert(0, "— не назначена —")
            self.hotkey_entry.config(state="readonly")

    # ---------------- Горячая клавиша ----------------
    def _start_capture(self):
        if self.running:
            messagebox.showwarning(APP_NAME, "Сначала остановите работу автокликера.")
            return
        self.capturing = True
        self.hotkey_entry.config(bg=ORANGE)
        self.root.title(f"{APP_NAME}  —  нажмите клавиши комбинации…")

    def _on_key_press(self, key):
        kid = key_id(key)
        try:
            if self.capturing:
                # каждое нажатие добавляется в комбинацию,
                # завершается она при отпускании всех клавиш
                self._capture_buffer.add(kid)
                self._pressed.add(kid)
                self.root.title(f"{APP_NAME}  —  комбинация: "
                                f"{combo_display(self._capture_buffer)}")
                return
            self._pressed.add(kid)
            if self.hotkey_ids and frozenset(self._pressed) == self.hotkey_ids:
                self.q.put(("toggle",))
        except Exception:
            pass

    def _on_key_release(self, key):
        kid = key_id(key)
        try:
            if self.capturing:
                self._pressed.discard(kid)
                # комбинация фиксируется, когда отпущены все
                # нажатые в процессе захвата клавиши
                if not self._pressed:
                    self._finish_capture(set(self._capture_buffer))
            else:
                self._pressed.discard(kid)
        except Exception:
            pass

    # корректная версия захвата комбинации
    def _finish_capture(self, ids):
        self.capturing = False
        self._capture_buffer = set()
        self._pressed = set()
        self.hotkey_entry.config(bg=CARD_LIGHT)
        self.root.title(APP_NAME)
        if ids:
            self.hotkey_ids = frozenset(ids)
            self._save_setting("hotkey", sorted(ids))
            self._refresh_hotkey_display()

    # ---------------- Работа ----------------
    def _wait_ms(self):
        cfg = self._run_cfg
        base = max(1, int(cfg["interval"]))
        if cfg["jitter_on"]:
            base += random.randint(cfg["jitter_min"], cfg["jitter_max"])
        self._stop_evt.wait(base / 1000.0)

    def _read_run_cfg(self):
        """Читает настройки таймингов (из основного потока)."""
        try:
            interval = int(self.interval_var.get())
        except Exception:
            interval = self.settings.get("interval", 150)
        jitter_on = bool(self.jitter_var.get())
        try:
            jmin = int(self.jmin.get()) if self.jmin.get() else 0
            jmax = int(self.jmax.get()) if self.jmax.get() else 0
        except Exception:
            jmin = jmax = 0
        if jmax < jmin:
            jmin, jmax = jmax, jmin
        return {"interval": interval, "jitter_on": jitter_on,
                "jitter_min": jmin, "jitter_max": jmax}

    def _do_action(self, mode):
        """Действия с мышью выполняются только в главном потоке."""
        button = mouse_button_name(self.settings["button"])
        try:
            if self.fixed_var.get():
                self._move_to_point()
            if mode == "click":
                self.mouse.click(button)
            elif mode == "press_release":
                self.mouse.press(button)
                time.sleep(random.uniform(0.005, 0.02))
                self.mouse.release(button)
            elif mode == "hold":
                self.mouse.press(button)   # удерживается до остановки
        except Exception as exc:
            import traceback
            self.q.put(("error", f"{exc}\n{traceback.format_exc()}"))

    def _move_to_point(self):
        try:
            x = int(self.x_sp.get())
            y = int(self.y_sp.get())
        except Exception:
            return
        self.mouse.move(x, y)

    def start_work(self):
        if self.running:
            return
        self.running = True
        self._stop_evt.clear()
        self.activations = 0
        self.start_ts = time.time()
        self._run_cfg = self._read_run_cfg()   # тайминги — без обращений к tkinter
        mode = self.settings["mode"]
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._set_status("работает", GREEN)
        self._thread = threading.Thread(target=self._worker, args=(mode,),
                                        daemon=True)
        self._thread.start()

    def stop_work(self):
        if not self.running:
            return
        self.running = False
        self._stop_evt.set()
        self.stop_btn.config(state="disabled")
        self.start_btn.config(state="normal")

    def _worker(self, mode):
        try:
            if mode == "hold":
                # зажать в начале, отпустить при остановке
                self.q.put(("hold_press",))
                while self.running:
                    self._stop_evt.wait(0.1)
                self.q.put(("hold_release",))
            else:
                while self.running:
                    self._action_ack.clear()
                    self.q.put(("action", mode))
                    # ждём, пока главная нить выполнит действие с мышью
                    if not self._action_ack.wait(timeout=2.0):
                        if not self.running:
                            break
                    self.activations += 1
                    self.q.put(("tick",))
                    self._wait_ms()
        except Exception as exc:
            import traceback
            self.q.put(("error", f"{exc}\n{traceback.format_exc()}"))
        finally:
            self.q.put(("done",))

    def _set_status(self, text, color=TEXT_DIM):
        self.status_lbl.config(text=f"●  {text.upper()}", fg=color)

    def _poll_queue(self):
        try:
            while True:
                kind, *payload = self.q.get_nowait()
                if kind == "toggle":
                    if self.running:
                        self.stop_work()
                    else:
                        self.start_work()
                elif kind == "action":
                    self._do_action(payload[0])
                    self._action_ack.set()
                elif kind == "hold_press":
                    self._do_action("hold")
                elif kind == "hold_release":
                    try:
                        button = mouse_button_name(self.settings["button"])
                        self.mouse.release(button)
                    except Exception as exc:
                        self.q.put(("error", str(exc)))
                elif kind == "tick":
                    self.stat_clicks.config(text=f"Кликов: {self.activations}")
                elif kind == "done":
                    self.running = False
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self._set_status("остановлен", ORANGE)
                elif kind == "error":
                    messagebox.showerror(APP_NAME, f"Ошибка: {payload[0]}")
                    self._set_status("ошибка", RED)
        except queue.Empty:
            pass
        self.root.after(20, self._poll_queue)

    def _tick_stats(self):
        if self.running and self.start_ts:
            elapsed = int(time.time() - self.start_ts)
            self.stat_time.config(text=f"Время: {elapsed // 60:02d}:{elapsed % 60:02d}")
        self.root.after(500, self._tick_stats)

    def _save_setting(self, key, value):
        self.settings[key] = value
        self._save_settings()

    def _on_close(self):
        try:
            self.running = False
            self._stop_evt.set()
            self.kb_listener.stop()
            self._save_settings()
        except Exception:
            pass
        self.root.destroy()


def main():
    root = tk.Tk()
    AutoClickerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
