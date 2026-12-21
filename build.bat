@echo off
rem Creates dist\iSayangPDF\iSayangPDF.exe
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name iSayangPDF --icon assets\isayangpdf.ico ^
  --collect-all pypdfium2 --collect-all pypdfium2_raw --collect-data pptx ^
  --hidden-import win32com.client --hidden-import pythoncom %* main.py
