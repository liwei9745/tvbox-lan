@echo off
chcp 65001 >nul
cd /d "%~dp0"
if /i "%~1"=="--jsdev-selftest" goto jscheck
echo 正在启动 TVBox-LAN 服务端...

start "" "%~dp0tvbox-lan-server.exe"
echo 浏览器将自动打开工作台; 若没有自动打开，请访问 http://127.0.0.1:18090/app
pause
exit /b 0

:jscheck
"%~dp0tvbox-lan-server.exe" --jsdev-selftest
exit /b %errorlevel%
