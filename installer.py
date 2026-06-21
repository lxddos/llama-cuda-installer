#!/usr/bin/env python3
"""
LLaMA.cpp CUDA Auto-Installer for Windows 11
============================================
A robust 1-click installer that handles dependency verification,
toolchain setup, CUDA detection, and optimized compilation.
"""

import os
import sys
import subprocess
import shutil
import ctypes
import winreg
import urllib.request
import zipfile
import json
import re
import time
from pathlib import Path
from datetime import datetime

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "llama-cpp"
BUILD_DIR = INSTALL_DIR / "build"
MODELS_DIR = INSTALL_DIR / "models"
LOGS_DIR = INSTALL_DIR / "logs"
LLAMA_REPO = "https://github.com/ggerganov/llama.cpp"
SCRIPT_DIR = Path(__file__).resolve().parent

# CUDA Toolkit latest version URL (adjust as needed)
CUDA_DOWNLOAD_URL = "https://developer.download.nvidia.com/compute/cuda/12.6.0/local_installers/cuda_12.6.0_560.76_windows.exe"

# Required tools
REQUIRED_PACKAGES = {
    "git": {
        "winget": "Git.Git",
        "choco": "git",
        "check_cmd": "git --version",
    },
    "cmake": {
        "winget": "Kitware.CMake",
        "choco": "cmake",
        "check_cmd": "cmake --version",
    },
}

# Visual Studio Build Tools components (vs_BuildTools.exe silent args)
VS_BUILD_TOOLS_URL = (
    "https://aka.ms/vs/17/release/vs_BuildTools.exe"
)
VS_BUILD_TOOLS_ARGS = [
    "--quiet",
    "--wait",
    "--norestart",
    "--nocache",
    "--installPath", str(INSTALL_DIR / "VS-BuildTools"),
    "--add", "Microsoft.VisualStudio.Workload.VCTools",
    "--add", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
    "--add", "Microsoft.VisualStudio.Component.Windows11SDK.22621",
]

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
class Logger:
    def __init__(self):
        self.filepath = LOGS_DIR / f"install_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        LOGS_DIR.mkdir(parents=True, exist_ok=True)

    def info(self, msg):
        self._log("INFO", msg)

    def error(self, msg):
        self._log("ERROR", msg)

    def warning(self, msg):
        self._log("WARNING", msg)

    def _log(self, level, msg):
        line = f"[{datetime.now().isoformat()}] [{level}] {msg}"
        print(line, flush=True)
        with open(self.filepath, "a", encoding="utf-8") as f:
            f.write(line + "\n")

LOG = Logger()

# ---------------------------------------------------------------------------
# Admin check
# ---------------------------------------------------------------------------
def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False

def require_admin():
    if not is_admin():
        LOG.warning("Installer needs administrative privileges. Attempting elevation...")
        script = sys.executable
        params = " ".join([f'"{a}"' for a in sys.argv])
        try:
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", script, params, None, 1
            )
            sys.exit(0)
        except Exception as e:
            LOG.error(f"Failed to elevate privileges: {e}")
            sys.exit(1)

# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------
def run_hidden(cmd, **kwargs):
    """Run a command with a hidden console window on Windows."""
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    kwargs.setdefault("startupinfo", startupinfo)
    kwargs.setdefault("shell", True)
    return subprocess.run(cmd, **kwargs)

def download_file(url, dest, progress_callback=None):
    """Stream-download a file with optional progress reporting."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    LOG.info(f"Downloading: {url} -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req) as response:
        total = int(response.headers.get("Content-Length", 0))
        downloaded = 0
        chunk_size = 1024 * 1024  # 1 MB
        with open(dest, "wb") as f:
            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                if progress_callback and total:
                    progress_callback(downloaded, total)
    LOG.info(f"Download complete: {dest} ({downloaded} bytes)")
    return dest

def unzip_file(zip_path, extract_to):
    extract_to = Path(extract_to)
    extract_to.mkdir(parents=True, exist_ok=True)
    LOG.info(f"Extracting {zip_path} -> {extract_to}")
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(extract_to)
    LOG.info("Extraction complete.")

# ---------------------------------------------------------------------------
# Tool detection & installation
# ---------------------------------------------------------------------------
def which(cmd):
    return shutil.which(cmd)

def ensure_package(name):
    cfg = REQUIRED_PACKAGES.get(name)
    if not cfg:
        raise ValueError(f"Unknown package: {name}")
    if which(name):
        LOG.info(f"{name} already installed.")
        return True

    LOG.warning(f"{name} not found. Attempting silent install...")

    # Try winget (Windows 11 default)
    if which("winget"):
        try:
            r = run_hidden(
                f"winget install --id {cfg['winget']} --accept-package-agreements --accept-source-agreements --silent",
                capture_output=True, text=True
            )
            if r.returncode == 0 and which(name):
                LOG.info(f"{name} installed via winget.")
                return True
        except Exception as e:
            LOG.error(f"winget install failed for {name}: {e}")

    # Try choco
    if which("choco"):
        try:
            r = run_hidden(
                f"choco install {cfg['choco']} -y --no-progress",
                capture_output=True, text=True
            )
            if r.returncode == 0 and which(name):
                LOG.info(f"{name} installed via Chocolatey.")
                return True
        except Exception as e:
            LOG.error(f"choco install failed for {name}: {e}")

    LOG.error(f"Could not install {name}. Please install it manually.")
    return False

def ensure_vs_build_tools():
    # Quick check: cl.exe present?
    vs_installs = list(INSTALL_DIR.glob("VS-BuildTools/VC/Tools/MSVC/*/bin/Hostx64/x64/cl.exe"))
    if vs_installs:
        LOG.info("Visual Studio Build Tools already installed.")
        return True

    LOG.warning("Visual Studio Build Tools missing. Downloading and installing...")
    installer = INSTALL_DIR / "vs_buildtools.exe"
    download_file(VS_BUILD_TOOLS_URL, installer)
    LOG.info("Running Visual Studio Build Tools installer (this may take several minutes)...")
    cmd = [str(installer)] + VS_BUILD_TOOLS_ARGS
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        LOG.error(f"VS Build Tools install failed: {r.stderr[-500:]}")
        return False
    LOG.info("Visual Studio Build Tools installation complete. A reboot may be required.")
    return True

def check_cuda():
    """Check CUDA Toolkit presence via nvcc and nvidia-smi."""
    nvcc = which("nvcc")
    if nvcc:
        LOG.info(f"CUDA Toolkit detected at {nvcc}")
        return True, nvcc

    # Fallback check: nvidia-smi exists
    if which("nvidia-smi"):
        LOG.warning("nvcc not found, but nvidia-smi exists. GUI will still function. Build may rely on driver headers.")
        return False, None

    LOG.warning("No CUDA Toolkit detected.")
    return False, None

def install_cuda():
    """Attempt silent CUDA Toolkit install."""
    installer = INSTALL_DIR / "cuda_installer.exe"
    LOG.info("Downloading CUDA Toolkit installer...")
    download_file(CUDA_DOWNLOAD_URL, installer)
    LOG.info("Installing CUDA Toolkit (this may take several minutes)...")
    cmd = f'"{installer}" -s nvcc_12.6 cuobjdump_12.6 nvprune_12.6'
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode == 0 or which("nvcc"):
        LOG.info("CUDA Toolkit installed successfully.")
        return True
    LOG.error(f"CUDA install failed: {r.stderr[-500:] if r.stderr else 'unknown'}")
    return False

# ---------------------------------------------------------------------------
# GPU architecture detection
# ---------------------------------------------------------------------------
def detect_gpu_architectures():
    """Detect installed NVIDIA GPU compute capabilities via nvidia-smi."""
    try:
        r = subprocess.run(
            ["nvidia-smi", "-q", "-x"], capture_output=True, text=True, shell=True
        )
        if r.returncode != 0:
            LOG.warning("Could not query nvidia-smi. Defaulting to common architectures.")
            return ["70", "75", "86", "89", "90"]

        # Parse XML for compute capabilities
        import xml.etree.ElementTree as ET
        root = ET.fromstring(r.stdout)
        arches = set()
        for gpu in root.findall(".//gpu"):
            cc = gpu.find("compute_cap")
            if cc is not None and cc.text:
                major, minor = cc.text.strip().split(".")
                sm = f"{major}{int(minor) * 10 + int(major)}" if False else cc.text.replace(".", "")
                std = {"7.0": "70", "7.5": "75", "8.0": "80", "8.6": "86", "8.9": "89", "9.0": "90"}
                arches.add(std.get(cc.text.strip(), "80"))
        if not arches:
            arches = {"80"}
        LOG.info(f"Detected GPU compute capabilities: {sorted(arches)}")
        return sorted(arches)

    except Exception as e:
        LOG.warning(f"GPU detection failed ({e}). Defaulting to sm_80.")
        return ["80"]

# ---------------------------------------------------------------------------
# Build LLaMA.cpp
# ---------------------------------------------------------------------------
def clone_repo(dest):
    if dest.exists() and (dest / ".git").exists():
        LOG.info("Repository already cloned. Pulling latest...")
        subprocess.run(["git", "pull"], cwd=dest, capture_output=True, text=True)
    else:
        LOG.info(f"Cloning llama.cpp -> {dest}")
        subprocess.run(
            ["git", "clone", "--depth=1", LLAMA_REPO, str(dest)],
            capture_output=True, text=True
        )
    if not (dest / "CMakeLists.txt").exists():
        raise RuntimeError("Clone failed or CMakeLists.txt missing")
    LOG.info("Repository ready.")

def build_llama_cpp(repo_dir, cuda_arch):
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    # Build GGML with CUDA and the detected architectures
    arch_flags = " ".join([f"-DCMAKE_CUDA_ARCHITECTURES={a}" for a in cuda_arch])
    cmake_args = [
        f"-B {BUILD_DIR}",
        f"-S {repo_dir}",
        "-DLLAMA_CUDA=ON",
        arch_flags,
        "-DLLAMA_CUBLAS=ON",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_SHARED_LIBS=OFF",
    ]

    cmake_cmd = f"cmake {' '.join(cmake_args)}"
    LOG.info(f"Configuring build: {cmake_cmd}")
    r = subprocess.run(cmake_cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        LOG.error(f"CMake configure failed:\n{r.stdout}\n{r.stderr}")
        return False

    # Build with multiple cores
    cores = os.cpu_count() or 4
    build_cmd = f"cmake --build {BUILD_DIR} --config Release -- -j {cores}"
    LOG.info(f"Building: {build_cmd}")
    r = subprocess.run(build_cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        LOG.error(f"Build failed:\n{r.stdout[-1000:]}\n{r.stderr[-1000:]}")
        return False

    LOG.info("Build complete.")
    return True

def locate_executables():
    """Find llama-server and llama-cli."""
    exes = {}
    candidates = list(BUILD_DIR.rglob("llama-server.exe")) + list(BUILD_DIR.rglob("llama-server"))
    if candidates:
        exes["server"] = str(candidates[0])
    candidates = list(BUILD_DIR.rglob("llama-cli.exe")) + list(BUILD_DIR.rglob("llama-cli"))
    if candidates:
        exes["cli"] = str(candidates[0])
    return exes

def write_config(exes):
    config = {
        "install_dir": str(INSTALL_DIR),
        "build_dir": str(BUILD_DIR),
        "models_dir": str(MODELS_DIR),
        "server_exe": exes.get("server", ""),
        "cli_exe": exes.get("cli", ""),
        "cuda_enabled": True,
        "installed_at": datetime.now().isoformat(),
    }
    config_path = INSTALL_DIR / "config.json"
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    LOG.info(f"Config written to {config_path}")

# ---------------------------------------------------------------------------
# Main installation flow
# ---------------------------------------------------------------------------
def run_installer():
    LOG.info("=" * 60)
    LOG.info("  LLaMA.cpp CUDA Auto-Installer for Windows 11")
    LOG.info("=" * 60)

    # Prepare directories
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)

    # Step 1: Dependencies
    LOG.info("\n[Step 1/5] Checking dependencies...")
    for pkg in ["git", "cmake"]:
        if not ensure_package(pkg):
            LOG.error(f"Critical dependency missing: {pkg}")
            return False

    LOG.info("\n[Step 2/5] Ensuring Visual Studio Build Tools...")
    if not ensure_vs_build_tools():
        LOG.error("VS Build Tools could not be installed.")
        # Allow continuation if cl already exists (user pre-installed)
        if not which("cl"):
            return False

    LOG.info("\n[Step 3/5] Checking NVIDIA CUDA Toolkit...")
    has_cuda, nvcc_path = check_cuda()
    if not has_cuda:
        LOG.warning("CUDA Toolkit not detected.")
        print("\nCUDA Toolkit is required for GPU acceleration.")
        choice = input("Would you like to install it now? (Y/N): ").strip().lower()
        if choice == "y":
            if not install_cuda():
                LOG.error("Please install CUDA manually from https://developer.nvidia.com/cuda-downloads")
                return False
        else:
            LOG.warning("Continuing without CUDA. Build will be CPU-only.")

    LOG.info("\n[Step 4/5] Cloning and building llama.cpp...")
    try:
        repo_dir = INSTALL_DIR / "llama.cpp"
        clone_repo(repo_dir)
    except Exception as e:
        LOG.error(f"Clone failed: {e}")
        return False

    arches = detect_gpu_architectures()
    if not build_llama_cpp(repo_dir, arches):
        return False

    LOG.info("\n[Step 5/5] Writing configuration...")
    exes = locate_executables()
    if not exes.get("server"):
        LOG.error("llama-server.exe not found after build. Build may have failed.")
        return False
    write_config(exes)

    # Ensure we can launch the built server
    LOG.info("\n" + "=" * 60)
    LOG.info("  Installation complete!")
    LOG.info(f"  Executables: {exes}")
    LOG.info(f"  Models dir: {MODELS_DIR}")
    LOG.info("=" * 60)
    input("\nPress Enter to exit...")
    return True

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if not is_admin():
        # Elevate
        script = sys.executable
        params = " ".join([f'"{a}"' for a in sys.argv])
        try:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", script, params, None, 1)
            sys.exit(0)
        except Exception as e:
            print(f"Failed to elevate: {e}")
            input("Press Enter...")
            sys.exit(1)
    success = run_installer()
    sys.exit(0 if success else 1)
