; Anshlif — установщик (Inno Setup). Ставится в профиль пользователя, права администратора не нужны.
#ifndef AppVersion
  #define AppVersion "2.0"
#endif
[Setup]
AppId={{6E0C3B8A-4A1D-4F6B-9C55-A2A51E0B7E31}
AppName=Anshlif
AppVersion={#AppVersion}
AppPublisher=Rustamov_Oybek
AppCopyright=(c) 2026 Rustamov_Oybek. Разработчик: Rustamov_Oybek
DefaultDirName={localappdata}\Programs\Anshlif
DefaultGroupName=Anshlif
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Anshlif-Setup
SetupIconFile=assets\anshlif.ico
UninstallDisplayIcon={app}\Anshlif.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Ярлык на рабочем столе"; GroupDescription: "Ярлыки:"

[Files]
Source: "dist_dir\Anshlif\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Anshlif"; Filename: "{app}\Anshlif.exe"
Name: "{group}\Удалить Anshlif"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Anshlif"; Filename: "{app}\Anshlif.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Anshlif.exe"; Description: "Запустить Anshlif"; Flags: nowait postinstall skipifsilent
