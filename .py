import asyncio
import datetime
import math
import os
import queue
import tempfile
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape
from html.parser import HTMLParser

import edge_tts
import speech_recognition as sr
from gpt4all import GPT4All
from playsound import playsound



BOT_NAME = "Jorge"
WAKE_WORD = "jorge"
APP_TITLE = "Jorge Pro"
MODEL_NAME = "Llama-3.2-1B-Instruct-Q4_0.gguf"
ALLOW_MODEL_DOWNLOAD = True
MODEL_DEVICE = "cpu"
VOICE_NAME = "es-ES-AlvaroNeural"
MAX_TOKENS = 45
WEB_SEARCH_TIMEOUT = 3
WEB_RESULTS_LIMIT = 2
AI_GENERATE_TIMEOUT = 45
AUTO_SPEAK_RESPONSES = True
MAX_PROMPT_CHARS = 1800
MAX_MEMORY_ITEMS = 3
MAX_QUESTION_CHARS = 360
MAX_WEB_CONTEXT_CHARS = 360
MAX_MEMORY_CHARS = 360

# ── Paleta renovada ─────────────────────────────────────────────────────────
COLOR_BG          = "#050a14"   # fondo principal más profundo
COLOR_SURFACE     = "#07101f"   # área de chat
COLOR_SURFACE_2   = "#0d1f3a"   # inputs / botones secundarios
COLOR_SURFACE_3   = "#112244"   # hover / estados activos
COLOR_HEADER      = "#0a1628"   # cabecera
COLOR_BORDER      = "#1a2d50"   # bordes sutiles
COLOR_BORDER_2    = "#1e3a60"   # bordes de input

COLOR_TEXT        = "#f1f5f9"   # texto principal (más cálido que puro blanco)
COLOR_TEXT_2      = "#cbd5e1"   # texto secundario
COLOR_MUTED       = "#475569"   # metadatos / timestamps
COLOR_MUTED_2     = "#334155"   # bordes muy sutiles

# Accentos principales
COLOR_CYAN        = "#22d3ee"   # bot / acento primario
COLOR_CYAN_DIM    = "#0e7490"   # cyan oscuro para fondos
COLOR_BLUE        = "#38bdf8"   # info / links
COLOR_VIOLET      = "#7c3aed"   # badge PRO / acento secundario
COLOR_VIOLET_DIM  = "#4c1d95"   # fondo violeta
COLOR_PINK        = "#e879f9"   # usuario / acento terciario
COLOR_PINK_DIM    = "#701a75"   # fondo rosa

# Semánticos
COLOR_GREEN       = "#22c55e"   # éxito / modelo listo
COLOR_GREEN_DIM   = "#14532d"   # fondo verde
COLOR_RED         = "#f87171"   # error
COLOR_AMBER       = "#fbbf24"   # advertencia / procesando
COLOR_AMBER_DIM   = "#78350f"   # fondo ámbar

# Burbujas de chat
BUBBLE_BOT_BG     = "#0c2040"   # fondo burbuja bot
BUBBLE_BOT_BORDER = "#1e4a80"   # borde burbuja bot
BUBBLE_USR_BG     = "#1e0b40"   # fondo burbuja usuario
BUBBLE_USR_BORDER = "#4a1d8c"   # borde burbuja usuario
BUBBLE_SYS_BG     = "#0a1628"   # fondo burbuja sistema


class DuckDuckGoLiteParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results = []
        self._current = None
        self._capture = None
        self._parts = []

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        class_name = attrs.get("class", "")
        if tag == "a" and "result-link" in class_name:
            self._current = {"title": "", "url": attrs.get("href", ""), "snippet": ""}
            self._capture = "title"
            self._parts = []
        elif tag in {"td", "div", "span"} and "result-snippet" in class_name and self._current:
            self._capture = "snippet"
            self._parts = []

    def handle_data(self, data) -> None:
        if self._capture:
            clean = data.strip()
            if clean:
                self._parts.append(clean)

    def handle_endtag(self, tag) -> None:
        if not self._capture:
            return
        text = unescape(" ".join(self._parts)).strip()
        if self._capture == "title" and tag == "a" and self._current:
            self._current["title"] = text
            self._capture = None
        elif self._capture == "snippet" and tag in {"td", "div", "span"} and self._current:
            self._current["snippet"] = text
            self.results.append(self._current)
            self._current = None
            self._capture = None


class JarvisApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("1040x740")
        self.root.minsize(820, 600)
        self.root.configure(bg=COLOR_BG)

        self.model = None
        self.model_ready = False
        self.model_error = None
        self.memory = []
        self.chat_messages = []
        self.web_enabled = tk.BooleanVar(value=True)
        self.is_listening = False
        self.is_thinking = False
        self.cancel_requested = False
        self.animation_tick = 0
        self.message_queue = queue.Queue()

        self._build_ui()
        self._add_message(BOT_NAME, "Sistema listo. Escribe abajo o pulsa Activar voz.")
        self._load_model_async()
        self._drain_queue()
        self._animate_avatar()

    # ── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(1, weight=1)

        # ── Cabecera ──
        header = tk.Frame(self.root, bg=COLOR_HEADER)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        # Línea decorativa superior
        top_line = tk.Frame(self.root, bg=COLOR_CYAN, height=2)
        top_line.grid(row=0, column=0, sticky="new")

        inner_header = tk.Frame(header, bg=COLOR_HEADER)
        inner_header.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 14))
        inner_header.grid_columnconfigure(1, weight=1)

        self.avatar = tk.Canvas(
            inner_header, width=148, height=148,
            bg=COLOR_HEADER, highlightthickness=0, bd=0,
        )
        self.avatar.grid(row=0, column=0, rowspan=3, sticky="w", padx=(0, 22))

        title_row = tk.Frame(inner_header, bg=COLOR_HEADER)
        title_row.grid(row=0, column=1, sticky="ew")

        title = tk.Label(
            title_row, text=BOT_NAME.upper(),
            bg=COLOR_HEADER, fg=COLOR_TEXT,
            font=("Segoe UI", 31, "bold"),
        )
        title.pack(side=tk.LEFT)

        pro = tk.Label(
            title_row, text="PRO",
            bg=COLOR_VIOLET, fg="#e9d5ff",
            font=("Segoe UI", 10, "bold"), padx=10, pady=4,
        )
        pro.pack(side=tk.LEFT, padx=(12, 0), pady=(9, 0))

        subtitle = tk.Label(
            inner_header,
            text="Chat rápido con voz, búsqueda web opcional y respuesta de respaldo.",
            bg=COLOR_HEADER, fg=COLOR_MUTED,
            font=("Segoe UI", 11),
        )
        subtitle.grid(row=1, column=1, sticky="w", pady=(0, 4))

        self.activity_label = tk.Label(
            inner_header,
            text="Modo rápido: no se queda esperando si falla internet o el modelo.",
            bg=COLOR_HEADER, fg=COLOR_BLUE,
            font=("Segoe UI", 10, "bold"),
        )
        self.activity_label.grid(row=2, column=1, sticky="w", pady=(7, 0))

        self.status_label = tk.Label(
            inner_header,
            text="Cargando modelo...",
            bg=COLOR_SURFACE_2, fg=COLOR_AMBER,
            font=("Segoe UI", 10, "bold"), padx=14, pady=8,
        )
        self.status_label.grid(row=0, column=2, sticky="ne")

        # Separador bajo cabecera
        sep = tk.Frame(self.root, bg=COLOR_BORDER, height=1)
        sep.grid(row=0, column=0, sticky="sew")

        # ── Área de chat ──
        chat_shell = tk.Frame(self.root, bg=COLOR_SURFACE)
        chat_shell.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        chat_shell.grid_columnconfigure(0, weight=1)
        chat_shell.grid_rowconfigure(0, weight=1)

        self.chat_canvas = tk.Canvas(
            chat_shell, bg=COLOR_SURFACE,
            relief=tk.FLAT, highlightthickness=0, bd=0,
        )
        self.chat_canvas.grid(row=0, column=0, sticky="nsew")

        self.chat_scrollbar = tk.Scrollbar(
            chat_shell, orient=tk.VERTICAL, command=self.chat_canvas.yview,
        )
        self.chat_scrollbar.grid(row=0, column=1, sticky="ns")
        self.chat_canvas.configure(yscrollcommand=self.chat_scrollbar.set)
        self.chat_canvas.bind("<Configure>", lambda _e: self._redraw_chat())
        self.chat_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # ── Barra de acciones ──
        actions = tk.Frame(self.root, bg=COLOR_BG)
        actions.grid(row=2, column=0, sticky="ew", padx=24, pady=(8, 6))

        self.clear_button = self._make_button(actions, "Limpiar chat", self._clear_chat, COLOR_SURFACE_2)
        self.clear_button.pack(side=tk.LEFT)
        self.delete_button = self._make_button(actions, "Eliminar último", self._delete_last_message, COLOR_SURFACE_2)
        self.delete_button.pack(side=tk.LEFT, padx=(8, 0))
        self.reset_button = self._make_button(actions, "Reiniciar memoria", self._reset_memory, COLOR_SURFACE_2)
        self.reset_button.pack(side=tk.LEFT, padx=(8, 0))

        self.web_toggle = tk.Checkbutton(
            actions,
            text="Buscar web",
            variable=self.web_enabled,
            bg=COLOR_BG, activebackground=COLOR_BG,
            fg=COLOR_TEXT_2, activeforeground=COLOR_TEXT,
            selectcolor=COLOR_SURFACE_3,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
        )
        self.web_toggle.pack(side=tk.LEFT, padx=(14, 0))

        # ── Panel de entrada ──
        input_panel = tk.Frame(self.root, bg=COLOR_BG)
        input_panel.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 20))
        input_panel.grid_columnconfigure(0, weight=1)

        self.input_var = tk.StringVar()
        self.entry = tk.Entry(
            input_panel,
            textvariable=self.input_var,
            bg=COLOR_SURFACE_2, fg=COLOR_TEXT,
            insertbackground=COLOR_CYAN,
            relief=tk.FLAT,
            font=("Segoe UI", 12),
            highlightthickness=1,
            highlightbackground=COLOR_BORDER_2,
            highlightcolor=COLOR_CYAN,
        )
        self.entry.grid(row=0, column=0, sticky="ew", ipady=13)
        self.entry.bind("<Return>", self._send_from_entry)
        self.entry.focus_set()

        self.send_button = self._make_button(
            input_panel, "Enviar", self._send_from_entry,
            COLOR_CYAN, fg="#01111f",
        )
        self.send_button.grid(row=0, column=1, padx=(10, 0))

        self.mic_button = self._make_button(
            input_panel, "Activar voz", self._start_microphone, COLOR_SURFACE_2,
        )
        self.mic_button.grid(row=0, column=2, padx=(8, 0))

    def _make_button(self, parent, text: str, command, bg: str, fg: str = COLOR_TEXT) -> tk.Button:
        return tk.Button(
            parent,
            text=text, command=command,
            bg=bg, activebackground=COLOR_VIOLET,
            fg=fg, activeforeground=COLOR_TEXT,
            relief=tk.FLAT, borderwidth=0,
            font=("Segoe UI", 10, "bold"),
            padx=17, pady=10, cursor="hand2",
        )

    def _on_mousewheel(self, event) -> None:
        self.chat_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    # ── Modelo ─────────────────────────────────────────────────────────────

    def _load_model_async(self) -> None:
        threading.Thread(target=self._load_model, daemon=True).start()

    def _load_model(self) -> None:
        try:
            start = time.perf_counter()
            self.message_queue.put(("status", "Cargando/descargando modelo", COLOR_AMBER))
            self.model = GPT4All(MODEL_NAME, allow_download=ALLOW_MODEL_DOWNLOAD, device=MODEL_DEVICE, n_ctx=1024)
            self.model_ready = True
            elapsed = time.perf_counter() - start
            self.message_queue.put(("status", f"Modelo listo ({elapsed:.1f}s)", COLOR_GREEN))
        except Exception as error:
            self.model = None
            self.model_ready = False
            self.model_error = str(error)
            self.message_queue.put(("status", "Modo rápido sin IA", COLOR_AMBER))
            self.message_queue.put(("chat", "Sistema", "El modelo local no está listo. Igual puedo responder comandos y resumir búsquedas web."))

    # ── Cola de mensajes ────────────────────────────────────────────────────

    def _drain_queue(self) -> None:
        while not self.message_queue.empty():
            item = self.message_queue.get()
            if item[0] == "chat":
                _, speaker, text = item
                self._add_message(speaker, text)
            elif item[0] == "status":
                _, text, color = item
                self._set_status(text, color)
            elif item[0] == "thinking":
                _, active = item
                self._set_thinking(active)
            elif item[0] == "searching":
                _, active = item
                self._set_searching(active)
            elif item[0] == "replace_thinking":
                _, text = item
                if not self._replace_last_thinking(text):
                    self._add_message(BOT_NAME, text)
        self.root.after(60, self._drain_queue)

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.config(text=text, fg=color)

    def _set_thinking(self, active: bool) -> None:
        self.is_thinking = active
        if active:
            self.activity_label.config(text=f"{BOT_NAME} está trabajando...", fg=COLOR_AMBER)
            self.status_label.config(text="Procesando", fg=COLOR_AMBER)
            self.send_button.config(state=tk.DISABLED, bg=COLOR_SURFACE_3, fg=COLOR_MUTED)
        else:
            self.activity_label.config(
                text="Modo rápido: no se queda esperando si falla internet o el modelo.",
                fg=COLOR_BLUE,
            )
            if self.model_ready:
                self.status_label.config(text="Modelo listo", fg=COLOR_GREEN)
            self.send_button.config(state=tk.NORMAL, bg=COLOR_CYAN, fg="#01111f")

    def _set_searching(self, active: bool) -> None:
        if active:
            self.activity_label.config(text=f"{BOT_NAME} busca información actual...", fg=COLOR_CYAN)
            self.status_label.config(text="Buscando web", fg=COLOR_CYAN)

    # ── Chat (mensajes) ─────────────────────────────────────────────────────

    def _add_message(self, speaker: str, text: str, save: bool = True) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M")
        if save:
            self.chat_messages.append((speaker, text, timestamp))
        self._redraw_chat()
        self._flash_status_bar(self._role_for_speaker(speaker))

    def _replace_last_thinking(self, text: str) -> bool:
        if not self.chat_messages:
            return False
        speaker, old_text, timestamp = self.chat_messages[-1]
        if speaker == BOT_NAME and old_text == "Estoy pensando...":
            self.chat_messages[-1] = (BOT_NAME, text, timestamp)
            self._redraw_chat()
            self._flash_status_bar("bot")
            return True
        return False

    def _role_for_speaker(self, speaker: str) -> str:
        if speaker == "Tú":
            return "user"
        if speaker == BOT_NAME:
            return "bot"
        return "system"

    def _redraw_chat(self) -> None:
        if not hasattr(self, "chat_canvas"):
            return
        self.chat_canvas.delete("all")
        width = max(self.chat_canvas.winfo_width(), 620)
        y = 18
        for speaker, text, timestamp in self.chat_messages:
            y = self._draw_message_bubble(speaker, text, timestamp, y, width)
        self.chat_canvas.configure(scrollregion=(0, 0, width, y + 20))
        self.chat_canvas.yview_moveto(1.0)

    def _draw_message_bubble(self, speaker: str, text: str, timestamp: str, y: int, width: int) -> int:
        role = self._role_for_speaker(speaker)
        max_width = int(width * 0.65)
        pad_x, pad_y, gap = 16, 12, 20

        if role == "user":
            fill    = BUBBLE_USR_BG
            outline = BUBBLE_USR_BORDER
            meta    = COLOR_PINK
            speaker_color = COLOR_PINK
            x1      = width - max_width - 28
            meta_x  = width - 28
            meta_anchor = "ne"
        elif role == "bot":
            fill    = BUBBLE_BOT_BG
            outline = BUBBLE_BOT_BORDER
            meta    = COLOR_CYAN
            speaker_color = COLOR_CYAN
            x1      = 28
            meta_x  = 28
            meta_anchor = "nw"
        else:
            # sistema: centrado, más pequeño
            center_x = width // 2
            self.chat_canvas.create_rectangle(
                center_x - 240, y - 2, center_x + 240, y + 22,
                fill=BUBBLE_SYS_BG, outline=COLOR_BORDER, width=1,
            )
            self.chat_canvas.create_text(
                center_x, y + 10,
                text=f"◆  {text}  ·  {timestamp}",
                fill=COLOR_MUTED, font=("Segoe UI", 9), anchor="center",
            )
            return y + 36

        # Etiqueta speaker + timestamp
        self.chat_canvas.create_text(
            meta_x, y,
            text=f"{speaker.upper()}   {timestamp}",
            fill=meta, font=("Segoe UI", 9, "bold"), anchor=meta_anchor,
        )
        y += 18

        # Texto de la burbuja
        text_color = COLOR_TEXT if role != "system" else COLOR_MUTED
        text_id = self.chat_canvas.create_text(
            x1 + pad_x, y + pad_y,
            text=text, fill=text_color,
            font=("Segoe UI", 11), anchor="nw",
            width=max_width - pad_x * 2,
        )
        self.chat_canvas.update_idletasks()
        bbox = self.chat_canvas.bbox(text_id) or (x1, y, x1 + max_width, y + 40)
        bubble_width = min(max_width, max(120, bbox[2] - bbox[0] + pad_x * 2))

        if role == "user":
            x1 = width - bubble_width - 28
            self.chat_canvas.coords(text_id, x1 + pad_x, y + pad_y)

        x2 = x1 + bubble_width
        y2 = bbox[3] + pad_y

        bubble = self._rounded_rectangle(
            x1, y, x2, y2, radius=14,
            fill=fill, outline=outline, width=1,
        )
        self.chat_canvas.tag_lower(bubble, text_id)

        # Puntito de acento en la esquina de la burbuja
        accent_r = 3
        if role == "bot":
            ax, ay = x1 - 1, y2 - accent_r
            self.chat_canvas.create_oval(ax - accent_r, ay - accent_r, ax + accent_r, ay + accent_r,
                                         fill=COLOR_CYAN, outline="")
        elif role == "user":
            ax, ay = x2 + 1, y2 - accent_r
            self.chat_canvas.create_oval(ax - accent_r, ay - accent_r, ax + accent_r, ay + accent_r,
                                         fill=COLOR_PINK, outline="")

        return y2 + gap

    def _rounded_rectangle(self, x1, y1, x2, y2, radius=14, **kwargs):
        points = [
            x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
            x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
            x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
        ]
        return self.chat_canvas.create_polygon(points, smooth=True, splinesteps=18, **kwargs)

    # ── Memoria ─────────────────────────────────────────────────────────────

    def _remember(self, text: str) -> None:
        self.memory.append(self._shorten(text, 260))
        if len(self.memory) > MAX_MEMORY_ITEMS:
            self.memory.pop(0)

    def _context(self) -> str:
        return self._shorten("\n".join(self.memory[-MAX_MEMORY_ITEMS:]), MAX_MEMORY_CHARS)

    def _shorten(self, text: str, limit: int) -> str:
        clean = " ".join((text or "").split())
        if len(clean) <= limit:
            return clean
        return clean[: limit - 3].rstrip() + "..."

    # ── Entrada / comandos ──────────────────────────────────────────────────

    def _send_from_entry(self, _event=None) -> None:
        if self.is_thinking:
            text = self.input_var.get().strip().lower()
            if text in {"cancelar", "para", "detener"}:
                self.input_var.set("")
                self._cancel_current_task()
            else:
                self._add_message("Sistema", "Jorge sigue procesando. Escribe 'cancelar' si quieres liberar el chat.")
            return
        text = self.input_var.get().strip()
        if not text:
            return
        self.input_var.set("")
        self._handle_user_text(text)

    def _handle_user_text(self, text: str) -> None:
        self._add_message("Tú", text)
        command_response = self._run_command(text)
        if command_response:
            self._add_message(BOT_NAME, command_response)
            self._speak(command_response)
            return
        self._add_message(BOT_NAME, "Estoy pensando...", save=True)
        self.message_queue.put(("thinking", True))
        threading.Thread(target=self._answer_with_ai, args=(text,), daemon=True).start()

    def _run_command(self, text: str) -> str | None:
        normalized = text.lower()
        if "hora" in normalized:
            return f"La hora actual es {datetime.datetime.now().strftime('%H:%M')}."
        if "fecha" in normalized:
            return f"Hoy es {datetime.datetime.now().strftime('%Y-%m-%d')}."
        if "estado" in normalized:
            model = "listo" if self.model_ready else "no listo"
            web = "activa" if self.web_enabled.get() else "apagada"
            return f"Modelo: {model}. Búsqueda web: {web}. Voz: {'activa' if self.is_listening else 'apagada'}."
        if "activar web" in normalized or "prender web" in normalized or "web on" in normalized:
            self.web_enabled.set(True)
            return "Búsqueda web activada."
        if "apagar web" in normalized or "desactivar web" in normalized or "web off" in normalized:
            self.web_enabled.set(False)
            return "Búsqueda web apagada."
        if normalized in {"cancelar", "para", "detener"}:
            self._cancel_current_task()
            return "Tarea cancelada."
        if "limpiar" in normalized:
            self._clear_chat()
            return None
        if "reiniciar" in normalized:
            self._reset_memory(show_message=False)
            return "Memoria reiniciada."
        return None

    def _cancel_current_task(self) -> None:
        self.cancel_requested = True
        self.is_thinking = False
        self.message_queue.put(("thinking", False))
        self.message_queue.put(("status", "Cancelado", COLOR_AMBER))

    # ── IA / búsqueda web ───────────────────────────────────────────────────

    def _generate_with_timeout(self, prompt: str) -> tuple[str | None, str | None]:
        try:
            answer = self.model.generate(
                prompt,
                max_tokens=MAX_TOKENS,
                temp=0.3, top_k=30, top_p=0.6, repeat_penalty=1.12,
            )
            return self._clean_model_answer(answer), None
        except Exception as error:
            return None, str(error)

    def _clean_model_answer(self, answer: str) -> str:
        clean = (answer or "").strip()
        for marker in ["Usuario:", "User:", "Jorge:", "Assistant:"]:
            if marker in clean:
                clean = clean.split(marker, 1)[0].strip()
        return clean

    def _should_search_web(self, question: str) -> bool:
        if not self.web_enabled.get():
            return False
        normalized = question.lower()
        keywords = [
            "actual", "actualidad", "ahora", "hoy", "ayer", "mañana", "2026",
            "ultimo", "ultima", "reciente", "noticia", "noticias", "precio",
            "dolar", "clima", "presidente", "ceo", "version", "lanzamiento",
            "resultado", "buscar", "busca", "web", "internet", "consulta",
        ]
        return any(kw in normalized for kw in keywords)

    def _search_web(self, query: str) -> tuple[list[dict[str, str]], str | None]:
        news_results, news_error = self._search_google_news(query)
        if news_results:
            return news_results, None
        wiki_results, wiki_error = self._search_wikipedia(query)
        if wiki_results:
            return wiki_results, None
        duck_results, duck_error = self._search_duckduckgo_lite(query)
        if duck_results:
            return duck_results, None
        errors = [e for e in [news_error, wiki_error, duck_error] if e]
        return [], " | ".join(errors) if errors else None

    def _search_google_news(self, query: str) -> tuple[list[dict[str, str]], str | None]:
        encoded = urllib.parse.urlencode({"q": query, "hl": "es-419", "gl": "US", "ceid": "US:es-419"})
        url = f"https://news.google.com/rss/search?{encoded}"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 JorgePro/2.0"})
        try:
            with urllib.request.urlopen(request, timeout=WEB_SEARCH_TIMEOUT) as response:
                xml_text = response.read().decode("utf-8", errors="replace")
            root = ET.fromstring(xml_text)
        except Exception as error:
            return [], f"Google News: {error}"
        results = []
        for item in root.findall(".//item"):
            title    = (item.findtext("title") or "").strip()
            link     = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            source   = item.find("source")
            src_name = source.text.strip() if source is not None and source.text else "Google News"
            if title and link:
                results.append({"title": title, "url": link, "snippet": f"Fuente: {src_name}. Fecha: {pub_date or 'sin fecha'}."})
            if len(results) >= WEB_RESULTS_LIMIT:
                break
        return results, None

    def _search_wikipedia(self, query: str) -> tuple[list[dict[str, str]], str | None]:
        encoded = urllib.parse.urlencode({"action": "opensearch", "search": query, "limit": WEB_RESULTS_LIMIT, "namespace": 0, "format": "xml"})
        url = f"https://es.wikipedia.org/w/api.php?{encoded}"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 JorgePro/2.0"})
        try:
            with urllib.request.urlopen(request, timeout=WEB_SEARCH_TIMEOUT) as response:
                xml_text = response.read().decode("utf-8", errors="replace")
            root = ET.fromstring(xml_text)
        except Exception as error:
            return [], f"Wikipedia: {error}"
        ns = {"os": "http://opensearch.org/searchsuggest2"}
        results = []
        for item in root.findall(".//os:Item", ns):
            title   = item.findtext("os:Text", default="", namespaces=ns).strip()
            snippet = item.findtext("os:Description", default="", namespaces=ns).strip()
            url_    = item.findtext("os:Url", default="", namespaces=ns).strip()
            if title and url_:
                results.append({"title": title, "url": url_, "snippet": snippet or "Resultado de Wikipedia."})
        return results[:WEB_RESULTS_LIMIT], None

    def _search_duckduckgo_lite(self, query: str) -> tuple[list[dict[str, str]], str | None]:
        encoded = urllib.parse.urlencode({"q": query})
        url = f"https://lite.duckduckgo.com/lite/?{encoded}"
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 JorgePro/2.0", "Accept-Language": "es-ES,es;q=0.9"},
        )
        try:
            with urllib.request.urlopen(request, timeout=WEB_SEARCH_TIMEOUT) as response:
                html = response.read().decode("utf-8", errors="replace")
        except Exception as error:
            return [], f"DuckDuckGo: {error}"
        parser = DuckDuckGoLiteParser()
        parser.feed(html)
        results, seen = [], set()
        for result in parser.results:
            title   = result.get("title", "").strip()
            href    = self._clean_duckduckgo_url(result.get("url", "").strip())
            snippet = result.get("snippet", "").strip()
            if title and href and href not in seen:
                seen.add(href)
                results.append({"title": title, "url": href, "snippet": snippet})
            if len(results) >= WEB_RESULTS_LIMIT:
                break
        return results, None

    def _clean_duckduckgo_url(self, href: str) -> str:
        if href.startswith("//duckduckgo.com/l/?"):
            href = "https:" + href
        parsed = urllib.parse.urlparse(href)
        params = urllib.parse.parse_qs(parsed.query)
        if "uddg" in params:
            return urllib.parse.unquote(params["uddg"][0])
        return href

    def _format_web_context(self, results: list[dict[str, str]]) -> str:
        if not results:
            return "No se encontraron resultados web útiles."
        lines = []
        for i, r in enumerate(results, start=1):
            title   = self._shorten(r["title"], 120)
            snippet = self._shorten(r["snippet"] or "Sin fragmento disponible.", 180)
            lines.append(f"{i}. {title}. {snippet}")
        return self._shorten("\n".join(lines), MAX_WEB_CONTEXT_CHARS)

    def _fallback_answer(self, question: str, results: list[dict[str, str]], search_error: str | None) -> str:
        if results:
            lines = ["No tengo el modelo local listo, pero encontré esto en la web:"]
            for r in results[:3]:
                lines.append(f"- {r['title']} ({r['snippet']})")
            return "\n".join(lines)
        if search_error:
            return "No pude consultar la web ahora mismo, pero el chat sigue funcionando. Prueba una pregunta sin actualidad o desactiva Buscar web."
        normalized = question.lower()
        if "hola" in normalized or "buenas" in normalized:
            return "Hola, soy Jorge. Estoy en modo rápido porque el modelo local no está listo, pero puedo ayudarte con comandos como hora, fecha, estado, limpiar y reiniciar."
        if "que puedes" in normalized or "ayuda" in normalized:
            return "Puedo responder comandos rápidos, escuchar 'Ok Jorge' si el micrófono funciona, y buscar en la web cuando la conexión esté disponible."
        return "Estoy en modo rápido porque el modelo local no está respondiendo. Escribe 'estado' para ver qué falla o prueba una pregunta corta."

    def _build_prompt(self, question: str, web_context: str, now: datetime.datetime) -> str:
        context        = self._context()
        short_question = self._shorten(question, MAX_QUESTION_CHARS)
        short_web      = self._shorten(web_context, MAX_WEB_CONTEXT_CHARS)
        web_line    = "" if short_web == "Busqueda web no usada." else f"\nFuentes web:\n{short_web}\n"
        memory_line = "" if not context else f"\nMemoria:\n{context}\n"
        prompt = (
            f"Hoy es {now.strftime('%Y-%m-%d')} y estamos en 2026.\n"
            f"Eres {BOT_NAME}, asistente breve en español.\n"
            "Responde directamente en 1 o 2 frases. No continues la conversación por el usuario.\n"
            f"{web_line}{memory_line}"
            f"Pregunta: {short_question}\n"
            "Respuesta:"
        )
        if len(prompt) <= MAX_PROMPT_CHARS:
            return prompt
        return (
            f"Hoy es {now.strftime('%Y-%m-%d')} y estamos en 2026.\n"
            f"Eres {BOT_NAME}. Responde en 1 frase, en español.\n"
            f"Pregunta: {short_question}\n"
            "Respuesta:"
        )

    def _safe_chat_error(self, error: Exception) -> str:
        message = str(error).strip() or error.__class__.__name__
        if "context window" in message.lower() or "prompt size" in message.lower():
            self.memory.clear()
            return "La conversación se hizo muy larga para el modelo local. Ya limpié la memoria breve; intenta la pregunta otra vez."
        return f"Ocurrió un problema al responder: {message}. Puedes escribir 'estado' o desactivar Buscar web para probar de nuevo."

    def _answer_with_ai(self, question: str) -> None:
        self.cancel_requested = False
        results = []
        search_error = None
        web_context = "Busqueda web no usada."
        try:
            if self._should_search_web(question):
                self.message_queue.put(("searching", True))
                results, search_error = self._search_web(question)
                self.message_queue.put(("searching", False))
                web_context = self._format_web_context(results) if results else f"No se pudo obtener información web actual. {search_error or ''}".strip()

            if not self.model_ready or self.model is None:
                self.message_queue.put(("replace_thinking", self._fallback_answer(question, results, search_error)))
                return
            if self.cancel_requested:
                return

            self._remember(f"Usuario: {question}")
            now    = datetime.datetime.now()
            prompt = self._build_prompt(question, web_context, now)
            start  = time.perf_counter()
            answer, generate_error = self._generate_with_timeout(prompt)

            if generate_error:
                self.model_ready = False
                self.message_queue.put(("status", "Modo rápido sin IA", COLOR_AMBER))
                self.message_queue.put(("replace_thinking", self._fallback_answer(question, results, generate_error)))
                return
            if self.cancel_requested:
                return

            elapsed = time.perf_counter() - start
            self._remember(f"{BOT_NAME}: {answer}")
            self.message_queue.put(("replace_thinking", answer or "No tengo una respuesta clara para eso."))
            self.message_queue.put(("status", f"Respuesta en {elapsed:.1f}s", COLOR_GREEN))
            if AUTO_SPEAK_RESPONSES:
                self._speak(answer)
        except Exception as error:
            self.message_queue.put(("replace_thinking", self._safe_chat_error(error)))
        finally:
            self.message_queue.put(("searching", False))
            self.message_queue.put(("thinking", False))

    # ── Micrófono / voz ─────────────────────────────────────────────────────

    def _start_microphone(self) -> None:
        if self.is_listening:
            self.is_listening = False
            self.mic_button.config(text="Activar voz", fg=COLOR_TEXT, bg=COLOR_SURFACE_2)
            self._add_message("Sistema", "Micrófono apagado.")
            return
        self.is_listening = True
        self.mic_button.config(text="Escuchando…", fg=COLOR_CYAN, bg=COLOR_SURFACE_3)
        threading.Thread(target=self._listen_loop, daemon=True).start()
        self._add_message("Sistema", f"Micrófono activo. Di 'Ok {BOT_NAME}' y tu solicitud.")

    def _is_wake_phrase(self, text: str) -> bool:
        normalized = text.lower()
        return WAKE_WORD in normalized and any(w in normalized for w in ["ok", "okay", "o que", "oye"])

    def _extract_voice_command(self, text: str) -> str:
        normalized = text.lower()
        for token in ["okay", "ok", "o que", "oye", WAKE_WORD]:
            normalized = normalized.replace(token, " ")
        return " ".join(normalized.split()).strip()

    def _listen_loop(self) -> None:
        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        while self.is_listening:
            try:
                with sr.Microphone() as source:
                    self.message_queue.put(("status", "Oyendo…", COLOR_CYAN))
                    recognizer.adjust_for_ambient_noise(source, duration=0.25)
                    audio = recognizer.listen(source, timeout=4, phrase_time_limit=6)
                self.message_queue.put(("status", "Reconociendo voz", COLOR_AMBER))
                text = recognizer.recognize_google(audio, language="es-ES").lower()
                if not self._is_wake_phrase(text):
                    continue
                command = self._extract_voice_command(text)
                if not command:
                    self._speak("Sí, dime.")
                    self.message_queue.put(("chat", BOT_NAME, "Sí, dime."))
                    continue
                self.message_queue.put(("chat", "Tú", command))
                command_response = self._run_command(command)
                if command_response:
                    self.message_queue.put(("chat", BOT_NAME, command_response))
                    self._speak(command_response)
                else:
                    self.message_queue.put(("thinking", True))
                    threading.Thread(target=self._answer_with_ai, args=(command,), daemon=True).start()
            except sr.WaitTimeoutError:
                continue
            except sr.UnknownValueError:
                self.message_queue.put(("status", "No entendí la voz", COLOR_AMBER))
            except Exception as error:
                self.message_queue.put(("chat", "Micrófono", f"No pude escuchar correctamente: {error}"))
                time.sleep(1)

    def _speak(self, text: str) -> None:
        if not text:
            return
        threading.Thread(target=lambda: asyncio.run(self._speak_async(text)), daemon=True).start()

    async def _speak_async(self, text: str) -> None:
        path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as f:
                path = f.name
            await edge_tts.Communicate(text, voice=VOICE_NAME).save(path)
            playsound(path)
        except Exception as error:
            self.message_queue.put(("chat", "Voz", f"No pude reproducir audio: {error}"))
        finally:
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass

    # ── Acciones de chat ────────────────────────────────────────────────────

    def _clear_chat(self) -> None:
        self.chat_messages.clear()
        self.chat_canvas.delete("all")
        self._add_message("Sistema", "Chat limpio. Seguimos desde aquí.")

    def _delete_last_message(self) -> None:
        if not self.chat_messages:
            self._add_message("Sistema", "No hay mensajes para eliminar.")
            return
        self.chat_messages.pop()
        self._redraw_chat()

    def _reset_memory(self, show_message: bool = True) -> None:
        self.memory.clear()
        if show_message:
            self._add_message("Sistema", "Memoria reiniciada.")

    # ── Animación ───────────────────────────────────────────────────────────

    def _flash_status_bar(self, role: str) -> None:
        color = COLOR_CYAN if role == "bot" else COLOR_PINK if role == "user" else COLOR_MUTED
        self.status_label.config(bg=COLOR_SURFACE_3, fg=color)
        self.root.after(230, lambda: self.status_label.config(bg=COLOR_SURFACE_2))

    def _draw_avatar(self, pulse: float) -> None:
        self.avatar.delete("all")
        t  = self.animation_tick
        cx = cy = 74
        outer = 60 + pulse

        primary   = COLOR_AMBER  if self.is_thinking  else COLOR_GREEN if self.model_ready else COLOR_CYAN
        secondary = COLOR_PINK   if self.is_listening else COLOR_VIOLET

        # Hexágono exterior
        pts = []
        for i in range(6):
            angle = math.pi / 6 + i * math.pi / 3
            pts.extend((cx + outer * math.cos(angle), cy + outer * math.sin(angle)))
        self.avatar.create_polygon(pts, outline=primary, width=2, fill=COLOR_SURFACE)

        # Círculo interior
        self.avatar.create_oval(cx - 44, cy - 44, cx + 44, cy + 44,
                                outline=secondary, width=2, fill=COLOR_SURFACE_2)

        # Arcos giratorios
        self.avatar.create_arc(20, 20, 128, 128, start=t * 5, extent=100,
                               outline=COLOR_CYAN, width=3, style=tk.ARC)
        self.avatar.create_arc(30, 30, 118, 118, start=210 - t * 4, extent=80,
                               outline=COLOR_PINK, width=2, style=tk.ARC)

        # Onda de sonido (forma de cara/chip)
        self.avatar.create_line(46, 68, 62, 59, 78, 68, 100, 56,
                                fill=primary, width=2, smooth=True)
        self.avatar.create_line(48, 86, 100, 86, fill=COLOR_TEXT_2, width=1)

        # Puntos LED
        for x in (48, 74, 100):
            self.avatar.create_oval(x - 4, 82, x + 4, 90, fill=primary, outline="")

        # Etiqueta de estado
        label = "THINK" if self.is_thinking else "ONLINE" if self.model_ready else "FAST"
        self.avatar.create_text(cx, 128, text=label, fill=COLOR_MUTED,
                                font=("Segoe UI", 8, "bold"))

    def _animate_avatar(self) -> None:
        self.animation_tick += 1
        speed = 4 if self.is_thinking else 9
        pulse = math.sin(self.animation_tick / speed) * (6 if self.is_thinking else 3)
        self._draw_avatar(pulse)
        self.root.after(55 if self.is_thinking else 80, self._animate_avatar)

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    JarvisApp().run()