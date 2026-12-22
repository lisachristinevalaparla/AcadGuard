@echo off
setlocal enabledelayedexpansion
echo === AcadGuard AI - Windows Setup & Launch ===

REM 1. Check Ollama and pull qwen2.5:3b if available
where ollama >nul 2>nul
if %errorlevel%==0 (
    echo [1/5] Ollama found. Ensuring qwen2.5:3b is pulled...
    ollama pull qwen2.5:3b
) else (
    echo [1/5] WARNING: Ollama not found in PATH. Backend will use extractive fallback until Ollama is installed.
)

REM 2. Backend virtual environment & dependencies
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
    echo [2/5] Creating Python virtual environment...
    python -m venv .venv
)
echo [3/5] Installing backend requirements...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\pip.exe install -r requirements.txt
if %errorlevel% neq 0 (
    echo ERROR: Backend dependency installation failed.
    exit /b 1
)

REM 3. Generate sample PDFs and ingest into ChromaDB
echo [4/5] Generating sample PDFs and ingesting into ChromaDB...
.venv\Scripts\python.exe -m app.sample_data_generator
.venv\Scripts\python.exe -m app.ingest
if %errorlevel% neq 0 (
    echo ERROR: Sample data ingestion failed.
    exit /b 1
)

REM 4. Start FastAPI backend in a new window
echo [5/5] Starting FastAPI backend (port 8000) and Vite frontend (port 5173)...
start "AcadGuard Backend" cmd /k "cd /d %~dp0backend && .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"

REM 5. Install frontend dependencies if needed and start Vite dev server
cd /d "%~dp0frontend"
if not exist "node_modules" (
    call npm install
)
start "AcadGuard Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo AcadGuard AI is starting:
echo   Frontend: http://localhost:5173
echo   Backend:  http://localhost:8000/api/health
endlocal
