; TVBox-LAN 独立服务端 Windows 安装包（Inno Setup）
; 产物：TVBox-LAN-<版本>-server-windows-x64-setup.exe
; 与 zip 并存发布；数据目录 ~/.tvbox-lan 不受安装位置影响。
#define AppName "TVBox-LAN Server"
#define AppExe "tvbox-lan-server.exe"
#ifndef AppVersion
#define AppVersion "0.0.0"
#endif

[Setup]
AppId={{7E1A2C64-9B3F-4E8D-A51C-5A0B7C9E0001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=TVBox-LAN
DefaultDirName={autopf}\TVBox-LAN-Server
DefaultGroupName=TVBox-LAN Server
UninstallDisplayName=TVBox-LAN Server
OutputBaseFilename=TVBox-LAN-{#AppVersion}-server-windows-x64-setup
OutputDir=setup-out
; 相对 .iss 所在目录（server/）→ 仓库根 dist/tvbox-lan-server
SourceDir=..\dist\tvbox-lan-server
DisableDirPage=no
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
WizardStyle=modern
SetupIconFile=setup-icon.ico

[Languages]
#ifdef BundleChineseMessages
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\TVBox-LAN Server"; Filename: "{app}\Start-TVBox-LAN.bat"; WorkingDir: "{app}"
Name: "{group}\卸载 TVBox-LAN Server"; Filename: "{uninstallexe}"
Name: "{autodesktop}\TVBox-LAN Server"; Filename: "{app}\Start-TVBox-LAN.bat"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "其他："
Name: "autostart"; Description: "开机自动启动 TVBox-LAN 服务端"; GroupDescription: "其他："

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TVBox-LAN Server"; ValueData: """{app}\Start-TVBox-LAN.bat"""; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Start-TVBox-LAN.bat"; Flags: postinstall skipifsilent runasoriginaluser; Description: "立即启动 TVBox-LAN 服务端"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\data"
