@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set ADMIN=http://192.168.100.5:18090
set KEY=py_1155e56e
echo 正在打开 B站 登录页并生成二维码…
start "" "http://192.168.100.5:18080/qr/%KEY%.png"
node tools\qrlogin.mjs --site bilibili --key %KEY% --admin %ADMIN% --out "%~dp0..\..\.shots\qr-bilibili.png" --timeout 1800
pause