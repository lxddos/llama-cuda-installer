#!/usr/bin/env python3
"""
LLaMA.cpp Desktop GUI — Dark Mode, Modern Aesthetic
====================================================
Enhanced features:
  - System prompt editor with presets
  - GPU VRAM / RAM estimator
  - Multi-model tabbed sessions (concurrent llama-server instances)
  - KV cache / context-size control
  - System tray (quick show/hide/quit)
  - TurboQuant KV cache toggle
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
import subprocess
import threading
import json
import requests
import os
import sys
import time
import re
from pathlib import Path
from typing import Optional, Dict, List
import pystray
from PIL import Image, ImageDraw

# ---------------------------------------------------------------------------
# Paths & config
# ---------------------------------------------------------------------------
BASE_DIR = Path(os.environ["LOCALAPPDATA"]) / "llama-cpp"
MODELS_DIR = BASE_DIR / "models"
CONFIG_FILE = BASE_DIR / "config.json"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

# ---------------------------------------------------------------------------
# Utils
# ---------------------------------------------------------------------------
def load_config() -> Dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_config(cfg: Dict):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

def scan_models() -> List[str]:
    if not MODELS_DIR.exists():
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        return []
    return sorted([p.name for p in MODELS_DIR.glob("*.gguf")])

# ---------------------------------------------------------------------------
# VRAM / RAM estimator
# ---------------------------------------------------------------------------
def estimate_model_vram_mb(filename: str) -> Optional[int]:
    if not filename.lower().endswith(".gguf"):
        return None
    name = filename.lower()
    param_multipliers = {
        "1b": 1, "1.5b": 1.5, "2b": 2, "3b": 3, "5b": 5, "7b": 7,
        "8b": 8, "9b": 9, "10b": 10, "11b": 11, "13b": 13,
        "14b": 14, "20b": 20, "30b": 30, "32b": 32, "34b": 34,
        "40b": 40, "70b": 70, "100b": 100, "120b": 120,
        "180b": 180, "270b": 270, "400b": 400,
    }
    params_b = None
    for token, val in param_multipliers.items():
        if token in name:
            params_b = val
            break
    if params_b is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*b[^a-z]", name + " ")
        if m:
            params_b = float(m.group(1))
    if params_b is None:
        return None
    quant_bytes = {
        "q2_k": 0.28, "q2_k_s": 0.28,
        "q3_k_s": 0.34, "q3_k_m": 0.38, "q3_k_l": 0.42,
        "q4_0": 0.45, "q4_1": 0.50, "q4_k_s": 0.44, "q4_k_m": 0.46, "q4_k_l": 0.49,
        "q5_0": 0.56, "q5_1": 0.61, "q5_k_s": 0.55, "q5_k_m": 0.57, "q5_k_l": 0.60,
        "q6_k": 0.68,
        "q8_0": 0.75, "q8_1": 0.80, "q8_k_m": 0.79,
        "f16": 2.0, "f32": 4.0, "bf16": 2.0,
    }
    bytes_per_param = None
    for token, val in quant_bytes.items():
        if token in name:
            bytes_per_param = val
            break
    if bytes_per_param is None:
        bytes_per_param = 0.50
    weights_mb = params_b * 1000 * bytes_per_param
    if params_b <= 7:
        overhead_mb = 250
    elif params_b <= 13:
        overhead_mb = 500
    elif params_b <= 34:
        overhead_mb = 1100
    else:
        overhead_mb = 1800
    return int(weights_mb + overhead_mb)

# ---------------------------------------------------------------------------
# LLaMA server wrapper (supports multiple instances on different ports)
# ---------------------------------------------------------------------------
class LlamaServer:
    _next_port = 8080

    def __init__(self, config: Dict):
        self.server_exe = config.get("server_exe", "")
        self.models_dir = config.get("models_dir", str(MODELS_DIR))
        self.process: Optional[subprocess.Popen] = None
        self.port = LlamaServer._next_port
        LlamaServer._next_port += 1
        self.running = False

    def start(self, model_path: str, ngl: int = 99,
              ctx_size: int = 4096,
              cache_type_k: str = "f16",
              cache_type_v: str = "f16",
              turboquant: bool = False) -> bool:
        self.stop()
        if self.port >= 8200:
            LlamaServer._next_port = 8080
            self.port = LlamaServer._next_port
            LlamaServer._next_port += 1
        if not self.server_exe or not Path(self.server_exe).exists():
            return False
        cmd = [
            self.server_exe,
            "-m", model_path,
            "--port", str(self.port),
            "-ngl", str(ngl),
            "--ctx-size", str(ctx_size),
            "--embedding",
            "-no-cnv",
            "--cache-type-k", cache_type_k,
            "--cache-type-v", cache_type_v,
        ]
        if turboquant:
            # TurboQuant is experimental and depends on fork support.
            # We pass a hint flag; if unsupported, server will ignore or error.
            cmd += ["--speculative", "turbo3"]
            # Or add custom TurboQuant KV flags if your fork supports them:
            # cmd += ["--kvq", "3"]
        try:
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            self.running = True
            return True
        except Exception as e:
            print(f"Failed to start server on port {self.port}: {e}")
            return False

    def stop(self):
        if self.process:
            try:
                self.process.terminate()
                self.process.wait(timeout=5)
            except Exception:
                try:
                    self.process.kill()
                except Exception:
                    pass
            self.process = None
        self.running = False

    def is_ready(self, timeout: float = 20.0) -> bool:
        start = time.time()
        while time.time() - start < timeout:
            try:
                r = requests.get(f"http://localhost:{self.port}/health", timeout=1)
                if r.status_code == 200:
                    return True
            except requests.exceptions.ConnectionError:
                time.sleep(0.5)
            except Exception:
                pass
        return False

# ---------------------------------------------------------------------------
# Chat client
# ---------------------------------------------------------------------------
class ChatClient:
    def __init__(self, port: int = 8080):
        self.base_url = f"http://localhost:{port}/v1"
        self.port = port

    def stream_chat(self, messages: List[Dict], on_token=None) -> str:
        payload = {
            "model": "local",
            "messages": messages,
            "stream": True,
            "max_tokens": 1024,
        }
        full = ""
        try:
            r = requests.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                stream=True,
                timeout=120,
            )
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line:
                    continue
                line = line.strip()
                if line.startswith("data: "):
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                        delta = obj["choices"][0].get("delta", {})
                        token = delta.get("content", "")
                        if token:
                            full += token
                            if on_token:
                                on_token(token)
                    except Exception:
                        pass
        except Exception as e:
            full = f"\n[Error: {e}]"
        return full

    def stop(self):
        try:
            requests.post(f"{self.base_url}/stop", timeout=2)
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Model downloader
# ---------------------------------------------------------------------------
class ModelDownloader:
    def __init__(self, target_dir: Path):
        self.target_dir = target_dir

    def download(self, url: str, filename: Optional[str] = None,
                 progress_callback=None, log_callback=None) -> Optional[Path]:
        if not filename:
            filename = url.split("/")[-1].split("?")[0]
            if not filename.endswith(".gguf"):
                filename += ".gguf"
        dest = self.target_dir / filename
        try:
            with requests.get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length", 0))
                downloaded = 0
                chunk_size = 1024 * 1024
                start = time.time()
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(chunk_size=chunk_size):
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback and total:
                            elapsed = time.time() - start
                            speed = (downloaded / 1024 / 1024) / elapsed if elapsed > 0 else 0
                            progress_callback(downloaded, total, speed)
                if log_callback:
                    log_callback(f"Saved to {dest.name} ({downloaded/1024/1024:.2f} MB)")
                return dest
        except Exception as e:
            if log_callback:
                log_callback(f"Download failed: {e}")
            return None

# ---------------------------------------------------------------------------
# Chat bubbles
# ---------------------------------------------------------------------------
class UserBubble(ctk.CTkFrame):
    def __init__(self, master, text: str, **kwargs):
        super().__init__(master, **kwargs)
        self.configure(fg_color="transparent")
        inner = ctk.CTkFrame(self, fg_color="#1f1f1f", corner_radius=16)
        inner.pack(fill="x", anchor="w", padx=(80, 0), pady=2)
        lbl = ctk.CTkLabel(inner, text=text, wraplength=520, anchor="nw", justify="left",
                           text_color="white", font=ctk.CTkFont(size=13))
        lbl.pack(padx=14, pady=8, anchor="w")


class AssistantBubble(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.configure(fg_color="transparent")
        inner = ctk.CTkFrame(self, fg_color="#2d2d2d", corner_radius=16)
        inner.pack(fill="x", anchor="e", padx=(0, 80), pady=2)
        self.label = ctk.CTkLabel(inner, text="", wraplength=520, anchor="nw", justify="left",
                                  text_color="white", font=ctk.CTkFont(size=13))
        self.label.pack(padx=14, pady=8, anchor="w")

    def append(self, token: str):
        self.label.configure(text=self.label.cget("text") + token)
        self.label._parent.update()

    def finalize(self, text: str):
        self.label.configure(text=text)

# ---------------------------------------------------------------------------
# System prompt presets
# ---------------------------------------------------------------------------
SYSTEM_PROMPT_PRESETS = {
    "Default": "You are a helpful assistant.",
    "Creative": "You are a creative writing assistant. Use vivid language and imaginative scenarios.",
    "Code Expert": "You are an expert programmer. Provide clean, well-commented code with brief explanations.",
    "Concise": "You are a concise assistant. Answer in as few words as possible while remaining accurate.",
    "Roleplay": "You are a roleplay character. Stay in character and respond naturally to the user's persona.",
}

# ---------------------------------------------------------------------------
# Chat session — one per model tab
# ---------------------------------------------------------------------------
class ChatSession(ctk.CTkScrollableFrame):
    def __init__(self, master, server: LlamaServer, chat_client: ChatClient,
                 system_prompt: str = "You are a helpful assistant.",
                 ctx_size: int = 4096, cache_type_k: str = "f16",
                 cache_type_v: str = "f16", turboquant: bool = False, **kwargs):
        super().__init__(master, **kwargs)
        self.server = server
        self.chat_client = chat_client
        self.system_prompt = system_prompt
        self.ctx_size = ctx_size
        self.cache_type_k = cache_type_k
        self.cache_type_v = cache_type_v
        self.turboquant = turboquant
        self.messages: List[Dict] = [{"role": "system", "content": system_prompt}]
        self.is_generating = False

        # Toolbar
        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", padx=12, pady=(8, 0))

        self.preset_menu = ctk.CTkOptionMenu(toolbar, values=list(SYSTEM_PROMPT_PRESETS.keys()),
                                             width=140, command=self._apply_preset)
        self.preset_menu.set("Default")
        self.preset_menu.pack(side="left")

        self.system_btn = ctk.CTkButton(toolbar, text="Edit System Prompt", width=150,
                                         command=self._toggle_system_editor)
        self.system_btn.pack(side="left", padx=8)

        self.stop_btn = ctk.CTkButton(toolbar, text="■ Stop", width=70, fg_color="#c42b1c",
                                       hover_color="#a31f13", command=self._stop)
        self.stop_btn.pack(side="right")
        self.stop_btn.pack_forget()

        # History area
        self.history = ctk.CTkScrollableFrame(self, corner_radius=0)
        self.history.pack(fill="both", expand=True, padx=12, pady=8)

        # Input
        input_frame = ctk.CTkFrame(self, fg_color="transparent")
        input_frame.pack(fill="x", padx=12, pady=(0, 12), side="bottom")

        self.entry = ctk.CTkTextbox(input_frame, height=50, corner_radius=12,
                                     border_width=1, wrap="word")
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.send())

        self.send_btn = ctk.CTkButton(input_frame, text="Send", width=60, command=self.send, corner_radius=12)
        self.send_btn.pack(side="right")

        # System prompt editor (hidden)
        self.sys_frame = ctk.CTkFrame(self, corner_radius=12)
        self.sys_editor = ctk.CTkTextbox(self.sys_frame, height=90, wrap="word")
        self.sys_editor.insert("1.0", self.system_prompt)
        self.sys_editor.pack(fill="both", expand=True, padx=10, pady=10)
        ctk.CTkButton(self.sys_frame, text="Apply", command=self._apply_system).pack(pady=(0, 10))
        self.sys_frame_visible = False

        # Info bar: context size + KV cache status
        info_bar = ctk.CTkFrame(self, fg_color="transparent", height=22)
        info_bar.pack(fill="x", padx=12, pady=(0, 4), side="bottom")
        cache_info = f"Ctx: {self.ctx_size} | KV cache: K={self.cache_type_k} V={self.cache_type_v}"
        if self.turboquant:
            cache_info += " | TurboQuant: ON"
        self.info_label = ctk.CTkLabel(info_bar, text=cache_info, text_color="gray", font=ctk.CTkFont(size=10))
        self.info_label.pack(side="left")

    def _toggle_system_editor(self):
        if self.sys_frame_visible:
            self.sys_frame.pack_forget()
            self.sys_frame_visible = False
        else:
            self.sys_frame.pack(fill="x", padx=12, pady=(0, 8), side="top", before=self.history)
            self.sys_frame_visible = True

    def _apply_preset(self, choice: str):
        self.system_prompt = SYSTEM_PROMPT_PRESETS.get(choice, "")
        self.sys_editor.delete("1.0", "end")
        self.sys_editor.insert("1.0", self.system_prompt)
        self._apply_system()

    def _apply_system(self):
        new_prompt = self.sys_editor.get("1.0", "end").strip()
        self.system_prompt = new_prompt
        for msg in self.messages:
            if msg["role"] == "system":
                msg["content"] = new_prompt
                break
        else:
            self.messages.insert(0, {"role": "system", "content": new_prompt})
        if self.sys_frame_visible:
            self.sys_frame.pack_forget()
            self.sys_frame_visible = False

    def add_message(self, role: str, text: str):
        self.messages.append({"role": role, "content": text})
        if role == "user":
            UserBubble(self.history, text).pack(fill="x", pady=4, anchor="w")
        else:
            AssistantBubble(self.history).pack(fill="x", pady=4, anchor="w")

    def send(self):
        txt = self.entry.get("1.0", "end").strip()
        if not txt or self.is_generating:
            return
        self.entry.delete("1.0", "end")
        self.add_message("user", txt)
        bubble = AssistantBubble(self.history)
        bubble.pack(fill="x", pady=4, anchor="w")
        self.is_generating = True
        self.send_btn.configure(state="disabled")
        self.stop_btn.pack(side="right")

        def _stream():
            full = self.chat_client.stream_chat(self.messages, on_token=lambda t: self.after(0, bubble.append, t))
            self.messages.append({"role": "assistant", "content": full})
            self.after(0, lambda: self._finalize(bubble, full))

        threading.Thread(target=_stream, daemon=True).start()

    def _finalize(self, bubble, full: str):
        bubble.finalize(full)
        self.is_generating = False
        self.send_btn.configure(state="normal")
        self.stop_btn.pack_forget()

    def _stop(self):
        self.chat_client.stop()
        self.is_generating = False
        self.send_btn.configure(state="normal")
        self.stop_btn.pack_forget()

# ---------------------------------------------------------------------------
# Models frame
# ---------------------------------------------------------------------------
class ModelsFrame(ctk.CTkFrame):
    def __init__(self, master, config: Dict, sessions_ref, **kwargs):
        super().__init__(master, **kwargs)
        self.config = config
        self.sessions_ref = sessions_ref

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(20, 10))
        ctk.CTkLabel(header, text="Models", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=8)

        self.model_menu = ctk.CTkOptionMenu(row, values=scan_models(), width=340, dynamic_resizing=False,
                                            command=lambda _: self._update_estimator())
        self.model_menu.pack(side="left", padx=(0, 10))

        open_btn = ctk.CTkButton(row, text="Open in Tab", width=120, command=self._open_in_tab)
        open_btn.pack(side="left", padx=(0, 6))

        refresh_btn = ctk.CTkButton(row, text="↻", width=36, command=self._refresh)
        refresh_btn.pack(side="right")

        est_card = ctk.CTkFrame(self, corner_radius=12)
        est_card.pack(fill="x", padx=20, pady=(8, 12))
        self.est_label = ctk.CTkLabel(est_card, text="Select a model to estimate VRAM/RAM usage",
                                      text_color="gray", anchor="w", justify="left")
        self.est_label.pack(fill="x", padx=16, pady=12)

        ctk.CTkLabel(self, text="Active Sessions", font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=20, pady=(8, 4))
        self.sessions_list = ctk.CTkScrollableFrame(self, height=180, corner_radius=8)
        self.sessions_list.pack(fill="x", padx=20, pady=(0, 20))

    def _refresh(self):
        models = scan_models()
        self.model_menu.configure(values=models)
        if models:
            self.model_menu.set(models[0])
        self._update_estimator()

    def _update_estimator(self):
        name = self.model_menu.get()
        if not name:
            self.est_label.configure(text="Select a model to estimate VRAM/RAM usage")
            return
        mb = estimate_model_vram_mb(name)
        if mb is None:
            self.est_label.configure(text=f"{name}\nNo estimate available (unknown parameters/quant)")
        else:
            gb = mb / 1024
            txt = f"{name}\nEstimated VRAM + overhead: ~{mb} MB (~{gb:.2f} GB)"
            if gb > 8:
                txt += "\n⚠️ Large model — ensure sufficient VRAM."
            self.est_label.configure(text=txt, text_color="white" if gb <= 8 else "#ffcc00")

    def _open_in_tab(self):
        name = self.model_menu.get()
        if not name:
            messagebox.showwarning("No model", "Select a model first.")
            return
        model_path = str(MODELS_DIR / name)
        if hasattr(self.master.master, "open_session"):
            self.master.master.open_session(model_path, name)
        else:
            messagebox.showerror("Error", "Cannot open session from this context.")

    def refresh_sessions_list(self, sessions: List[Dict]):
        for child in self.sessions_list.winfo_children():
            child.destroy()
        if not sessions:
            ctk.CTkLabel(self.sessions_list, text="None").pack(anchor="w", pady=4)
            return
        for s in sessions:
            row = ctk.CTkFrame(self.sessions_list, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=f"{s['name']}  —  {s.get('info','')}  —  {'Ready' if s.get('ready') else 'Loading...'}").pack(side="left")
            ctk.CTkButton(row, text="Close", width=60, fg_color="#c42b1c", hover_color="#a31f13",
                          command=lambda p=s['port']: self.master.master.close_session(p)).pack(side="right")

# ---------------------------------------------------------------------------
# Downloader
# ---------------------------------------------------------------------------
class DownloaderFrame(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(20, 4))
        ctk.CTkLabel(header, text="Download Model", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        input_frame = ctk.CTkFrame(self, fg_color="transparent")
        input_frame.pack(fill="x", padx=20, pady=12)
        ctk.CTkLabel(input_frame, text="Paste HuggingFace GGUF Link Here").pack(anchor="w")
        self.url_entry = ctk.CTkEntry(input_frame, placeholder_text="https://huggingface.co/.../resolve/main/model.gguf")
        self.url_entry.pack(fill="x", pady=(4, 10))
        self.progress = ctk.CTkProgressBar(input_frame)
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(0, 4))
        self.status_lbl = ctk.CTkLabel(input_frame, text="", text_color="gray")
        self.status_lbl.pack(anchor="w", pady=(0, 10))
        ctk.CTkButton(input_frame, text="Download", command=self._start_download, corner_radius=8).pack(anchor="w")

    def _start_download(self):
        url = self.url_entry.get().strip()
        if not url:
            messagebox.showwarning("Empty URL", "Please paste a valid GGUF download link.")
            return
        if "resolve" not in url:
            messagebox.showerror("Invalid Link", "Please use a direct HuggingFace resolve URL ending in .gguf")
            return
        self.url_entry.configure(state="disabled")
        self.progress.set(0)
        self.status_lbl.configure(text="Starting download...")
        def _run():
            downloader = ModelDownloader(MODELS_DIR)
            def _progress(downloaded, total, speed):
                pct = downloaded / total if total else 0
                self.after(0, lambda: self.progress.set(pct))
                mb = f"{downloaded/1024/1024:.1f}/{total/1024/1024:.1f} MB"
                spd = f"{speed:.1f} MB/s"
                self.after(0, lambda: self.status_lbl.configure(text=f"{mb} — {spd}"))
            def _log(msg):
                self.after(0, lambda: self.status_lbl.configure(text=msg))
            result = downloader.download(url, progress_callback=_progress, log_callback=_log)
            if result:
                _log(f"✓ Downloaded: {result.name}")
            self.after(0, lambda: self.url_entry.configure(state="normal"))
        threading.Thread(target=_run, daemon=True).start()

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class SettingsFrame(ctk.CTkFrame):
    def __init__(self, master, config: Dict, on_settings_changed=None, **kwargs):
        super().__init__(master, **kwargs)
        self.config = config
        self.on_settings_changed = on_settings_changed

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(20, 10))
        ctk.CTkLabel(header, text="Settings", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        scroll = ctk.CTkScrollableFrame(self, corner_radius=0)
        scroll.pack(fill="both", expand=True, padx=20, pady=10)

        ctk.CTkLabel(scroll, text=f"Models directory:\n{MODELS_DIR}", wraplength=600).pack(anchor="w", pady=(0, 16))

        ctk.CTkLabel(scroll, text="GPU layers to offload (ngl)").pack(anchor="w")
        self.ngl_slider = ctk.CTkSlider(scroll, from_=0, to=99, number_of_steps=99)
        self.ngl_slider.set(config.get("ngl", 99))
        self.ngl_slider.pack(fill="x", pady=(4, 4))
        self.ngl_value = ctk.CTkLabel(scroll, text=str(int(self.ngl_slider.get())))
        self.ngl_value.pack(anchor="w", pady=(0, 16))
        self.ngl_slider.configure(command=lambda v: self.ngl_value.configure(text=str(int(float(v)))))

        ctk.CTkLabel(scroll, text="Context size (tokens)").pack(anchor="w")
        self.ctx_slider = ctk.CTkSlider(scroll, from_=512, to=32768, number_of_steps=(32768-512)//256)
        self.ctx_slider.set(config.get("ctx_size", 4096))
        self.ctx_slider.pack(fill="x", pady=(4, 4))
        self.ctx_value = ctk.CTkLabel(scroll, text=f"{int(self.ctx_slider.get())}")
        self.ctx_value.pack(anchor="w", pady=(0, 16))
        self.ctx_slider.configure(command=lambda v: self.ctx_value.configure(text=str(int(float(v)))))

        # KV cache types
        cache_row1 = ctk.CTkFrame(scroll, fg_color="transparent")
        cache_row1.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(cache_row1, text="KV cache type (K):").pack(side="left")
        self.cache_k_menu = ctk.CTkOptionMenu(cache_row1, values=["f32", "f16", "bf16", "q8_0", "q4_0", "q4_1", "iq4_nl", "q5_0", "q5_1"],
                                              width=120)
        self.cache_k_menu.set(config.get("cache_type_k", "f16"))
        self.cache_k_menu.pack(side="right")

        cache_row2 = ctk.CTkFrame(scroll, fg_color="transparent")
        cache_row2.pack(fill="x", pady=(0, 16))
        ctk.CTkLabel(cache_row2, text="KV cache type (V):").pack(side="left")
        self.cache_v_menu = ctk.CTkOptionMenu(cache_row2, values=["f32", "f16", "bf16", "q8_0", "q4_0", "q4_1", "iq4_nl", "q5_0", "q5_1"],
                                              width=120)
        self.cache_v_menu.set(config.get("cache_type_v", "f16"))
        self.cache_v_menu.pack(side="right")

        self.turbo_var = ctk.BooleanVar(value=config.get("turboquant", False))
        turbo_chk = ctk.CTkCheckBox(scroll, text="Enable TurboQuant KV cache (requires fork support)",
                                    variable=self.turbo_var)
        turbo_chk.pack(anchor="w", pady=(0, 16))

        ctk.CTkLabel(scroll, text="Server port").pack(anchor="w")
        self.port_entry = ctk.CTkEntry(scroll)
        self.port_entry.insert(0, str(config.get("port", 8080)))
        self.port_entry.pack(fill="x", pady=(4, 16))

        ctk.CTkButton(scroll, text="Save Settings", command=self._save, corner_radius=8).pack(anchor="w", pady=4)
        ctk.CTkButton(scroll, text="Open Logs Folder", command=lambda: os.startfile(str(BASE_DIR / "logs"))).pack(anchor="w", pady=4)
        ctk.CTkButton(scroll, text="Re-run Installer", fg_color="#c42b1c", hover_color="#a31f13",
                      command=self._reinstall).pack(anchor="w", pady=4)

    def _save(self):
        self.config["ngl"] = int(self.ngl_slider.get())
        self.config["ctx_size"] = int(self.ctx_slider.get())
        self.config["cache_type_k"] = self.cache_k_menu.get()
        self.config["cache_type_v"] = self.cache_v_menu.get()
        self.config["turboquant"] = bool(self.turbo_var.get())
        self.config["port"] = int(self.port_entry.get())
        save_config(self.config)
        if self.on_settings_changed:
            self.on_settings_changed(self.config)
        messagebox.showinfo("Saved", "Settings saved.")

    def _reinstall(self):
        if messagebox.askyesno("Reinstall", "This will reinstall llama.cpp. Continue?"):
            installer = Path(__file__).parent / "installer.exe"
            if installer.exists():
                os.startfile(str(installer))
            else:
                subprocess.Popen([sys.executable, str(Path(__file__).parent / "installer.py")])

# ---------------------------------------------------------------------------
# Tray icon
# ---------------------------------------------------------------------------
def create_tray_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([4, 4, 60, 60], radius=14, fill="#1f6feb")
    d.ellipse([16, 16, 48, 48], fill="white")
    d.text((26, 24), "L", fill="#1f6feb", font=None)
    return img

class TrayIcon:
    def __init__(self, app):
        self.app = app
        self.icon = pystray.Icon("llama.cpp", create_tray_image(), "LLaMA.cpp", menu=pystray.Menu(
            pystray.MenuItem("Show", self._show, default=True),
            pystray.MenuItem("Hide", self._hide),
            pystray.MenuItem("Quit", self._quit),
        ))
        thread = threading.Thread(target=self.icon.run, daemon=True)
        thread.start()

    def _show(self, icon=None, item=None):
        self.app.after(0, self.app.deiconify)
        self.app.after(0, self.app.lift)

    def _hide(self, icon=None, item=None):
        self.app.after(0, self.app.withdraw)

    def _quit(self, icon=None, item=None):
        self.app.after(0, self.app.on_close)
        try:
            self.icon.stop()
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Main App
# ---------------------------------------------------------------------------
class LlamaApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("LLaMA.cpp — Local AI")
        self.geometry("1200x800")
        self.minsize(1000, 700)

        self.config = load_config()
        self.sessions: List[Dict] = []
        self.tray: Optional[TrayIcon] = None

        self._build_ui()
        self._init_tray()

    def _build_ui(self):
        sidebar = ctk.CTkFrame(self, width=220, corner_radius=0)
        sidebar.pack(side="left", fill="y")

        ctk.CTkLabel(sidebar, text="LLaMA.cpp", font=ctk.CTkFont(size=20, weight="bold")).pack(pady=(24, 4), padx=16)
        ctk.CTkLabel(sidebar, text="Local Inference", text_color="gray", font=ctk.CTkFont(size=11)).pack(pady=(0, 16), padx=16)

        nav = ctk.CTkFrame(sidebar, fg_color="transparent")
        nav.pack(fill="x", padx=12, pady=4)

        def btn(txt, cmd):
            return ctk.CTkButton(nav, text=txt, command=cmd, fg_color="transparent",
                                 anchor="w", height=40, corner_radius=8, font=ctk.CTkFont(size=14))

        self.btn_chat = btn("💬 Chat", lambda: self._switch("chat"))
        self.btn_chat.pack(fill="x", pady=2)
        self.btn_models = btn("📦 Models", lambda: self._switch("models"))
        self.btn_models.pack(fill="x", pady=2)
        self.btn_download = btn("⬇ Download", lambda: self._switch("download"))
        self.btn_download.pack(fill="x", pady=2)
        self.btn_settings = btn("⚙ Settings", lambda: self._switch("settings"))
        self.btn_settings.pack(fill="x", pady=2)

        main = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        main.pack(side="right", fill="both", expand=True)

        self.chat_frame = ctk.CTkFrame(main, corner_radius=0, fg_color="transparent")
        self.models_frame = ModelsFrame(main, self.config, self)
        self.download_frame = DownloaderFrame(main)
        self.settings_frame = SettingsFrame(main, self.config, on_settings_changed=self._apply_settings)

        self.pages = {
            "chat": self.chat_frame,
            "models": self.models_frame,
            "download": self.download_frame,
            "settings": self.settings_frame,
        }
        for p in self.pages.values():
            p.place(relx=0, rely=0, relwidth=1, relheight=1)

        self.chat_notebook = ctk.CTkTabview(self.chat_frame, corner_radius=8)
        self.chat_notebook.pack(fill="both", expand=True, padx=12, pady=12)

        new_tab_bar = ctk.CTkFrame(self.chat_frame, fg_color="transparent")
        new_tab_bar.pack(fill="x", padx=12, pady=(0, 6), side="bottom")
        ctk.CTkButton(new_tab_bar, text="+ New Model Tab", width=140, command=self._open_new_session_dialog).pack(side="left")

        self._switch("chat")

    def _init_tray(self):
        try:
            self.tray = TrayIcon(self)
        except Exception as e:
            print(f"Tray init failed: {e}")

    def _switch(self, name: str):
        for n, frame in self.pages.items():
            if n == name:
                frame.place(relx=0, rely=0, relwidth=1, relheight=1)
                frame.lift()
            else:
                frame.place_forget()
        for btn, n in [(self.btn_chat, "chat"), (self.btn_models, "models"),
                       (self.btn_download, "download"), (self.btn_settings, "settings")]:
            btn.configure(fg_color="#3a3a3a" if n == name else "transparent")

    def _apply_settings(self, cfg: Dict):
        # Apply to existing sessions (restart required for many changes)
        pass

    def open_session(self, model_path: str, model_name: str):
        server = LlamaServer(self.config)
        port = server.port
        client = ChatClient(port=port)
        tab_id = self.chat_notebook.add(model_name)
        ngl = int(self.config.get("ngl", 99))
        ctx = int(self.config.get("ctx_size", 4096))
        ck = self.config.get("cache_type_k", "f16")
        cv = self.config.get("cache_type_v", "f16")
        tq = bool(self.config.get("turboquant", False))
        session = ChatSession(self.chat_notebook.tab(tab_id), server, client,
                              ctx_size=ctx, cache_type_k=ck, cache_type_v=cv, turboquant=tq)
        session.pack(fill="both", expand=True)
        self.sessions.append({
            "name": model_name,
            "port": port,
            "server": server,
            "client": client,
            "tab_id": tab_id,
            "ready": False,
        })
        self.chat_notebook.set(tab_id)
        self.models_frame.refresh_sessions_list(self._session_summaries())

        def _start():
            ok = server.start(model_path, ngl=ngl, ctx_size=ctx,
                              cache_type_k=ck, cache_type_v=cv, turboquant=tq)
            if not ok:
                self.after(0, lambda: self._notify_fail(tab_id, model_name))
                return
            ready = server.is_ready()
            for s in self.sessions:
                if s["tab_id"] == tab_id:
                    s["ready"] = ready
                    break
            self.models_frame.refresh_sessions_list(self._session_summaries())
        threading.Thread(target=_start, daemon=True).start()

    def close_session(self, port: int):
        for s in self.sessions:
            if s["port"] == port:
                s["server"].stop()
                try:
                    self.chat_notebook.delete(s["tab_id"])
                except Exception:
                    pass
                self.sessions.remove(s)
                self.models_frame.refresh_sessions_list(self._session_summaries())
                break

    def _session_summaries(self) -> List[Dict]:
        result = []
        for s in self.sessions:
            info = f"port {s['port']}"
            result.append({
                "name": s["name"],
                "port": s["port"],
                "ready": s["ready"],
                "info": info,
            })
        return result

    def _notify_fail(self, tab_id, model_name):
        messagebox.showerror("Server Error", f"Failed to start llama-server for {model_name}")

    def _open_new_session_dialog(self):
        models = scan_models()
        if not models:
            messagebox.showinfo("No models", "Download a GGUF model first.")
            return
        dlg = ctk.CTkToplevel(self)
        dlg.title("Open Model")
        dlg.geometry("420x320")
        ctk.CTkLabel(dlg, text="Select a model to open in a new tab").pack(pady=16)
        menu = ctk.CTkOptionMenu(dlg, values=models, width=300)
        menu.pack(pady=8)
        if models:
            menu.set(models[0])
        def _ok():
            sel = menu.get()
            if sel:
                self.open_session(str(MODELS_DIR / sel), sel)
            dlg.destroy()
        ctk.CTkButton(dlg, text="Open", command=_ok).pack(pady=12)

    def on_close(self):
        for s in self.sessions:
            s["server"].stop()
        if self.tray:
            try:
                self.tray.icon.stop()
            except Exception:
                pass
        self.destroy()

# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    app = LlamaApp()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    app.mainloop()
