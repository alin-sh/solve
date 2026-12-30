@echo off
setlocal EnableExtensions
rem ===================================================================
rem  Solve - LAN / colleague access launcher (token required)
rem  Usage: set WB_ACCESS_TOKEN=your-long-random-secret && 启动工作台-局域网.bat
rem  Colleague URL: http://<your-LAN-IP>:8090/?token=<your-secret>
rem  Security: lower permission to "ask" before sharing.
rem ===================================================================
set "WB_HOST=0.0.0.0"
set "WB_PORT=8090"
if not defined WB_ACCESS_TOKEN (
  echo [Solve] ERROR: please set WB_ACCESS_TOKEN first, e.g.:
  echo   set WB_ACCESS_TOKEN=your-long-random-secret
  exit /b 1
)
echo [Solve] LAN mode : http://^<your-LAN-IP^>:%WB_PORT%/?token=%WB_ACCESS_TOKEN%
call "%~dp0启动工作台.bat"
