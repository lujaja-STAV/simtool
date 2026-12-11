; Inno Setup 6 script of the Windows installer (REQ-GEN-077): packs dist\simtool (built by packaging\simtool.spec)
; into dist\simtool-<version>-setup.exe. Installs for the current user only, without administrator rights.
; Usage, from the root of the repository:
;   ISCC.exe /DAppVersion=0.1.0 packaging\simtool.iss
; packaging\build_windows.bat and the release workflow pass the version of src/simtool/__init__.py.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\simtool"
#endif

[Setup]
; Never change AppId: Windows uses it to recognise an installed simtool and update it in place.
AppId={{075B0BE6-3B6C-4879-AFAF-D10EB5BC6702}
AppName=simtool
AppVersion={#AppVersion}
AppVerName=simtool {#AppVersion}
AppPublisher=simtool
AppComments=Electrical modelling of railway vehicles
VersionInfoVersion={#AppVersion}
VersionInfoProductName=simtool
VersionInfoDescription=simtool {#AppVersion} setup
; Current user only: no administrator rights, no UAC prompt (managed company computers)
PrivilegesRequired=lowest
; {autopf} is %LOCALAPPDATA%\Programs for a per-user installation
DefaultDirName={autopf}\simtool
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=simtool-{#AppVersion}-setup
SetupIconFile=simtool.ico
UninstallDisplayIcon={app}\simtool.exe
UninstallDisplayName=simtool {#AppVersion}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
; A running simtool is closed (after asking) before its files are replaced
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; An update removes the libraries of the old version first; files the user put next to the program (branding\) stay
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\simtool"; Filename: "{app}\simtool.exe"; Comment: "Electrical modelling of railway vehicles"
Name: "{autodesktop}\simtool"; Filename: "{app}\simtool.exe"; Comment: "Electrical modelling of railway vehicles"; Tasks: desktopicon

[Run]
Filename: "{app}\simtool.exe"; Description: "Launch simtool"; Flags: nowait postinstall skipifsilent

; The user folder (%APPDATA%\simtool: settings, logo, recent projects, models, logs) is never touched by the
; uninstaller: it only removes what it installed.
