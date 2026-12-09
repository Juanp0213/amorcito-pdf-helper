@echo off
REM Double-click to choose a PDF, or drag PDF files onto this file.
"%~dp0.venv\Scripts\python.exe" -m amorcito %*
if "%~1"=="" exit /b
pause
