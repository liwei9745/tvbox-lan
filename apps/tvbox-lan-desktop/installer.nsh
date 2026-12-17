; TVBox-LAN NSIS 自定义钩子：解决「TVBox-LAN 无法关闭」导致无法安装
; 原因：安装器默认只温和关闭（不带 /F），旧进程/子进程（tvbox-lan-server）仍占用文件。
; 修法：覆盖 customInit / customUnInit / customCheckAppRunning，用 taskkill /F /T 强制结束整棵进程树。

!macro tvboxlanKillApp
  DetailPrint "正在关闭正在运行的 TVBox-LAN…"
  ; 温和关一次
  nsExec::Exec `"$SYSDIR\cmd.exe" /C taskkill /IM "TVBox-LAN.exe" >nul 2>&1`
  Pop $0
  Sleep 1000
  ; 强制结束进程树（含 tvbox-lan-server 子进程）
  nsExec::Exec `"$SYSDIR\cmd.exe" /C taskkill /F /T /IM "TVBox-LAN.exe" >nul 2>&1`
  Pop $0
  Sleep 300
  nsExec::Exec `"$SYSDIR\cmd.exe" /C taskkill /F /T /IM "tvbox-lan-server.exe" >nul 2>&1`
  Pop $0
  Sleep 300
  nsExec::Exec `"$SYSDIR\cmd.exe" /C taskkill /F /T /IM "tvbox-lan-desktop.exe" >nul 2>&1`
  Pop $0
  Sleep 100
!macroend

!macro customInit
  !insertmacro tvboxlanKillApp
!macroend

!macro customUnInit
  !insertmacro tvboxlanKillApp
!macroend

!macro customCheckAppRunning
  !insertmacro tvboxlanKillApp
!macroend
