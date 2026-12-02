; DayTrace · 昼迹 Inno Setup 6 Windows 标准安装包脚本
; 编译命令（由 scripts/build_release_bundle.py 自动调用，支持普通用户权限免管理员安装且绝不注册开机自启）：
;   ISCC.exe /DMyAppVersion=1.1.0 /DSourceStageDir=..\dist_release\DayTrace-Portable-v1.1.0 /DOutputDir=..\dist_release DayTrace.iss

#ifndef MyAppVersion
  #define MyAppVersion "1.1.0"
#endif
#ifndef SourceStageDir
  #define SourceStageDir "..\dist_release\DayTrace-Portable-v1.1.0"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist_release"
#endif

[Setup]
AppId={{8D4F62C1-52B9-47E2-9B24-7D18E903A410}
AppName=DayTrace 昼迹
AppVersion={#MyAppVersion}
AppPublisher=DayTrace Open Source
DefaultDirName={autopf}\DayTrace
DefaultGroupName=DayTrace 昼迹
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#OutputDir}
OutputBaseFilename=DayTrace-Setup-v{#MyAppVersion}-Win64
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=DayTrace 昼迹

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标:"

[Files]
Source: "{#SourceStageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DayTrace 昼迹桌面端"; Filename: "{app}\启动昼迹桌面端.bat"; WorkingDir: "{app}"
Name: "{group}\初始化环境与下载声学模型"; Filename: "{app}\一键初始化环境与模型.bat"; WorkingDir: "{app}"
Name: "{autodesktop}\DayTrace 昼迹"; Filename: "{app}\启动昼迹桌面端.bat"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\一键初始化环境与模型.bat"; Description: "运行首次环境自检与配置向导"; Flags: postinstall shellexec skipifsilent unchecked
