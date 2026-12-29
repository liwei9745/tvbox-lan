@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 TVBox-LAN 服务端...
if exist "%~dp0ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%~dp0ms-playwright"
if exist "%~dp0ms-playwright" if exist "%~dp0tools\browser-probe.py" (
  if not defined BROWSER_PROBE_TOKEN set "BROWSER_PROBE_TOKEN=tvboxlan-internal"
  start /b "" python "%~dp0tools\browser-probe.py" --host 127.0.0.1 --port 18093 >nul 2>&1
  set "BROWSER_PROBE=http://127.0.0.1:18093"
)
start "" "%~dp0tvbox-lan-server.exe"
echo 浏览器将自动打开工作台; 若没有自动打开，请访问 http://127.0.0.1:18090/app
pause
