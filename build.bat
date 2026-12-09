@echo off
REM Local build on Windows (GitHub Actions does the same thing automatically).
REM Needs Python 3.10+ installed with "Add python.exe to PATH" ticked.

python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error

python -m unittest discover -s tests
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name ChromeMultiLauncher ^
  --icon assets\icon.ico ^
  --add-data "assets\icon.ico;assets" ^
  --collect-all customtkinter ^
  main.py
if errorlevel 1 goto :error

echo.
echo Done: dist\ChromeMultiLauncher.exe
pause
exit /b 0

:error
echo.
echo Build failed - see the messages above.
pause
exit /b 1
