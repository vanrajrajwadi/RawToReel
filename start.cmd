@echo off
rem Starts the backend and frontend, each in its own window. Close a window to stop it.
start "Editor backend" /D "%~dp0backend" cmd /k .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
start "Editor frontend" /D "%~dp0frontend" cmd /k npm run dev
echo Open http://localhost:3000 once both windows are ready.
