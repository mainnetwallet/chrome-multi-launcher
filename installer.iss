; Inno Setup script: builds ChromeMultiLauncher-Setup.exe (per-user, no admin needed)
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F3B1C52-7A4E-4D0B-9C61-2E5A7B9D4F13}
AppName=Chrome Multi Launcher
AppVersion={#AppVersion}
DefaultDirName={autopf}\ChromeMultiLauncher
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer-output
OutputBaseFilename=ChromeMultiLauncher-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\ChromeMultiLauncher.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "dist\ChromeMultiLauncher.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Chrome Multi Launcher"; Filename: "{app}\ChromeMultiLauncher.exe"
Name: "{autodesktop}\Chrome Multi Launcher"; Filename: "{app}\ChromeMultiLauncher.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ChromeMultiLauncher.exe"; Description: "Open Chrome Multi Launcher"; Flags: nowait postinstall skipifsilent
