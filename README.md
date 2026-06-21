# LLaMA.cpp CUDA Auto-Installer & GUI for Windows 11

A production-ready, one-click installer and modern desktop GUI for running LLaMA.cpp with NVIDIA CUDA acceleration on Windows 11.

## What's Included

- `installer.py` — dependency bootstrapper (Git, CMake, VS Build Tools, CUDA), repo clone, CMake + CUDA build
- `gui_app.py` — dark-mode CustomTkinter desktop app with chat, model downloader, VRAM estimator, system prompt editor, multi-model tabs, KV cache control, system tray
- `requirements.txt` — Python packages for the GUI
- `build_exe.bat` — one-click PyInstaller build script
- `llama_cpp.spec` — PyInstaller spec file
- `setup_script.iss` — Inno Setup installer script

## Quick Start (3 steps)

### 1. Prerequisites (one-time)
- Windows 11
- NVIDIA GPU with updated drivers
- An internet connection

### 2. Run the Installer (elevated)
Double-click **`run_installer.bat`** or run from an elevated PowerShell/Command Prompt:

```powershell
python installer.py
```

The installer will:
1. Check for Git, CMake, and Visual Studio Build Tools — install silently if missing.
2. Detect or install the NVIDIA CUDA Toolkit (prompts if absent).
3. Auto-detect your GPU's compute capability and configure optimized `-DCMAKE_CUDA_ARCHITECTURES` flags.
4. Clone the latest `llama.cpp` repository.
5. Build `llama-server.exe` and `llama-cli.exe` with `-DLLAMA_CUDA=ON`.
6. Drop a `config.json` pointing to the executables and `./models` folder.

Build output is logged to `%LOCALAPPDATA%\llama-cpp\logs\install_*.log` to keep the UI clean.

### 3. Launch the GUI
Double-click **`run_gui.bat`** or run:

```powershell
python gui_app.py
```

## Packaging into a Windows Installer (Setup.exe)

This project includes everything needed to produce a classic Windows installer with a start menu shortcut, desktop link, progress bar, and finish button.

### 1. Install build tools
```powershell
cd C:\Users\c0re\llama-cuda-installer
pip install -r requirements.txt
pip install pyinstaller
```

### 2. Build the executable
Double-click **`build_exe.bat`** or run:
```powershell
pyinstaller llama_cpp.spec
```
This creates a folder:
```
dist\LLaMA Desktop\
├── LLaMA Desktop.exe   ← main GUI executable
└── (other bundled files)
```

### 3. Compile the Inno Setup script (produces Setup.exe)
1. Download and install **Inno Setup** from https://jrsoftware.org/isdl.php
2. Open **`setup_script.iss`** in Inno Setup Compiler.
3. The script references the PyInstaller output folder (`dist\LLaMA Desktop`).
4. Edit these defines at the top if needed:
   ```
   #define MyAppName "LLaMA.cpp Desktop"
   #define MyAppVersion "1.0.0"
   ```
5. Click **Build → Compile** (or press `Ctrl+F9`).
6. When complete, you’ll find:
   ```
   installer_output\LLaMA_Desktop_Setup.exe
   ```

### 4. What the installer does
- Creates the program folder under `Program Files\LLaMA.cpp Desktop`
- Copies all files from `dist\LLaMA Desktop\` there
- **Start Menu**: creates `LLaMA.cpp Desktop → LLaMA Desktop` shortcut (and Uninstall)
- **Desktop shortcut**: optionally created during install (unchecked by default — user can enable)
- **Progress bar**: standard Inno Setup install progress bar with "Installing..." status
- **Finish page**: has a checkbox to launch the app immediately, and a `Finish` button

### 5. Distribute
Just ship `LLaMA_Desktop_Setup.exe`. Your users double-click it and get a normal Windows installation flow:
1. Welcome screen
2. License
3. Select destination folder
4. Select Start Menu folder
5. Select additional tasks (desktop icon, quick launch)
6. Ready to install (progress bar)
7. Finish (with launch option)

## GUI Features

### Sidebar Navigation
- **💬 Chat** — multi-tab chat area; open multiple models side by side
- **📦 Models** — dropdown, VRAM estimator, per-model "Open in Tab"
- **⬇ Download** — paste a direct HuggingFace GGUF resolve URL; live streaming progress bar with MB/s
- **⚙ Settings** — GPU layer offload (`-ngl`), context size, KV cache quantization, TurboQuant toggle, server port

### Chat Sessions & Multi-Model Tabs
- Each **New Model Tab** is its own `llama-server` subprocess on a unique port.
- Tabs are fully independent: different models, different chats.
- Session list in Models tab shows active ports and lets you close them.

### System Prompt Editor
- Preset dropdown: **Default, Creative, Code Expert, Concise, Roleplay**.
- Click **Edit System Prompt** on any tab to write a custom system message.
- The prompt is sent as the first message on every request and updates live.

### GPU VRAM / RAM Estimator
- In the **Models** tab, pick any `.gguf` and the estimator parses parameter size (1B–400B) and quantization (Q2–F16/BF16) from the filename.
- It reports estimated VRAM + overhead in MB/GB, with a warning banner for large models (>8 GB).

### Model Downloader
Paste a link like:
```
https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf
```
Then click **Download**. The app saves the file into:
```
%LOCALAPPDATA%\llama-cpp\models\
```

### KV Cache / Context-Size Control
- **Context size**: Slider from 512 to 32768 tokens.
- **KV cache types**: Separate dropdowns for K and V using any supported quantization (f16, q8_0, q4_0, etc.) to reduce VRAM usage.
- **TurboQuant**: Experimental toggle for extreme KV cache compression (requires a fork that supports TurboQuant flags).

### System Tray Icon
- The app minimizes to the system tray when you close the window.
- Click the tray icon to **Show**, **Hide**, or **Quit** the app.

## Directory Layout

```
%LOCALAPPDATA%\llama-cpp\
├── build/               ← CMake output + binaries
├── models/              ← drop your GGUF files here
├── logs/                ← installer build logs
├── config.json          ← generated paths + flags
└── llama.cpp/           ← cloned repository
```

## Extending to OpenClaw / Autonomous Agents

The architecture is deliberately modular:

- **`LlamaServer`** — owns the subprocess lifecycle, exposes `start()`, `stop()`, `is_ready()`
- **`ChatClient`** — thin HTTP client for `/v1/chat/completions`, supports streaming
- **`ChatSession`** — per-model conversation state + system prompt handling
- **`ModelDownloader`** — standalone class, easily mockable for tests or batch downloads
- **`installer.py`** — isolated build pipeline; call `build_llama_cpp()` and `write_config()` from any orchestrator

To integrate into an autonomous agent framework:
1. Import `LlamaServer` and `ChatClient`.
2. Spawn a server for a chosen model.
3. Use `ChatClient.stream_chat()` to feed tool-plan prompts through `messages` context.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `llama-server` won't start | Ensure Visual Studio Build Tools are installed; re-run the installer |
| No GPU acceleration | Check `logs/` for CUDA compile errors; verify `nvidia-smi` works |
| Out of VRAM | Lower **GPU layers** in Settings (`-ngl`), increase KV cache quant (e.g., `q4_0`), or use a smaller quant |
| TurboQuant toggle has no effect | You must use a llama.cpp fork with TurboQuant support |
| System tray icon missing | Ensure `pystray` and `Pillow` are installed; check logs |

## License
MIT — use, fork, and ship it.
