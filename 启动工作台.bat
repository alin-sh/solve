@echo off
setlocal EnableExtensions
rem ===================================================================
rem  Solve Code v5.5 - One-click Launcher (Windows)
rem ===================================================================
set "APP_DIR=%~dp0"
set "ROOT=%~dp0.."
if not defined WB_PORT set "WB_PORT=8090"
if not defined WB_HOST set "WB_HOST=127.0.0.1"
if not defined WB_WORK_ROOT set "WB_WORK_ROOT=%ROOT%"
if not defined OLLAMA_MODELS set "OLLAMA_MODELS=%ROOT%\ollama\models"
if not defined WB_OLLAMA_HOST set "WB_OLLAMA_HOST=127.0.0.1:11434"
set "OLLAMA_HOST=%WB_OLLAMA_HOST%"
rem 16GB 内存纯 CPU 推理：最多常驻 2 个大/小模型组合，减少切换重载；开启 FlashAttention 与 KV 量化降低内存带宽压力
if not defined OLLAMA_MAX_LOADED_MODELS set "OLLAMA_MAX_LOADED_MODELS=2"
if not defined OLLAMA_NUM_PARALLEL set "OLLAMA_NUM_PARALLEL=1"
if not defined OLLAMA_MAX_TRANSFER_STREAMS set "OLLAMA_MAX_TRANSFER_STREAMS=2"
if not defined OLLAMA_FLASH_ATTENTION set "OLLAMA_FLASH_ATTENTION=1"
if not defined OLLAMA_KV_CACHE_TYPE set "OLLAMA_KV_CACHE_TYPE=q8_0"
if not defined OLLAMA_KEEP_ALIVE set "OLLAMA_KEEP_ALIVE=60m"

echo [Solve Code] Work root : %WB_WORK_ROOT%
echo [Solve Code] App dir   : %APP_DIR%

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.9+ not found in PATH.
    pause
    exit /b 1
)

rem Install Python dependencies (Pillow only)
python -c "import PIL" >nul 2>nul
if errorlevel 1 (
    echo [Setup] Installing Python dependencies ^(Pillow^) ...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] pip install failed. Please run manually: python -m pip install -r requirements.txt
        pause
        exit /b 1
    )
)

echo [1/2] Checking local Ollama service ...
curl -s --max-time 2 http://%WB_OLLAMA_HOST%/api/version >nul 2>&1
if errorlevel 1 (
    if exist "%ROOT%\ollama\ollama.exe" (
        echo       Starting Ollama ...
        pushd "%ROOT%\ollama"
        start "" /min "%ROOT%\ollama\ollama.exe" serve
        popd
        timeout /t 3 /nobreak >nul
    ) else (
        echo       Ollama not installed. Local model unavailable; cloud providers still work.
    )
) else (
    echo       Ollama is online.
)

echo [2/2] Starting Solve Code on http://%WB_HOST%:%WB_PORT% ...
cd /d "%APP_DIR%"
if "%WB_HOST%"=="127.0.0.1" start "" "http://localhost:%WB_PORT%/"
python server.py
if errorlevel 1 (
    echo [ERROR] Server exited abnormally. Check whether port %WB_PORT% is already in use.
    pause
)
