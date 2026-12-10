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
; Used only while Setup runs (see PrepareToInstall); never copied to the PC.
Source: "installer\stop-app.ps1"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\Chrome Multi Launcher"; Filename: "{app}\ChromeMultiLauncher.exe"
Name: "{autodesktop}\Chrome Multi Launcher"; Filename: "{app}\ChromeMultiLauncher.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ChromeMultiLauncher.exe"; Description: "Open Chrome Multi Launcher"; Flags: nowait postinstall skipifsilent

[Code]
// Setup would otherwise stop at "The following applications are using files that
// need to be updated" whenever any copy of the app is still alive, including one
// that is hung or has no window. Stop it first, before Windows' Restart Manager
// looks, so an update just goes through. Runs before the files are replaced.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Script: String;
begin
  Result := '';
  try
    ExtractTemporaryFile('stop-app.ps1');
    Script := ExpandConstant('{tmp}\stop-app.ps1');
    if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
        '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + Script + '" -InstallDir "' + ExpandConstant('{app}') + '"',
        '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      Log('stop-app.ps1 finished with code ' + IntToStr(ResultCode) +
        ' (0 = nothing running, 10 = closed normally, 11 = had to be forced, 12 = still in use)')
    else
      Log('Could not start stop-app.ps1: ' + SysErrorMessage(ResultCode));
  except
    // Never block an install because this convenience step failed; Setup's own
    // check still runs afterwards.
    Log('stop-app.ps1 step failed: ' + GetExceptionMessage);
  end;
end;
