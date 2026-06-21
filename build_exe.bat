@echo off
:: Build LLaMA.cpp Desktop with PyInstaller
:: 1. Ensure dependencies are installed:
::    pip install -r requirements.txt pyinstaller
:: 2. Run this script
:: 3. Output: dist\LLaMA Desktop\LLaMA Desktop.exe

echo.
echo [1/2] Building executable with PyInstaller...
pyinstaller --onedir --windowed ^
  --name "LLaMA Desktop" ^
  --hidden-import customtkinter ^
  --hidden-import customtkinter.windows.widgets ^
  --hidden-import requests ^
  --hidden-import pystray ^
  --hidden-import PIL ^
  --hidden-import PIL._tkinter_finder ^
  --add-data "%LOCALAPPDATA%\llama-cpp\config.json;." ^
  gui_app.py

if %errorlevel% neq 0 (
    echo PyInstaller failed. See output above.
    pause
    exit /b 1
)

echo.
echo [2/2] Build complete.
echo Executable: %CD%\dist\LLaMA Desktop\LLaMA Desktop.exe
echo.
echo Next step: open setup_script.iss with Inno Setup Compiler and click Build.
echo.
pause
