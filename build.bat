@echo off
cd /d %~dp0
echo PC Asistant - PyInstaller tek dosyalik derleme
echo ----------------------------------------------
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --name "PC Asistant" main.py
echo.
echo Derleme tamamlandi. Cikti: dist\PC Asistant.exe
pause
