; Inno Setup script for the sunReeview installer (Windows, x64). Not run on a Mac: CI only.
;
;   iscc /DMyAppVersion=0.1.0 [/DMyBundleDir=<dist\sunreeview>] [/O<output dir>] sunReeview.iss
;
; Output: sunReeview-Setup-<version>-win-x64.exe. A per-user install, so no administrator
; rights are needed. The installer is NOT signed; SmartScreen warns on first run.
; Updating means running a newer installer over the old one: the AppId below must never
; change, because Inno Setup finds the earlier install through it.

#ifndef MyAppVersion
  #error Pass the version with /DMyAppVersion=<version>
#endif
#ifndef MyBundleDir
  #define MyBundleDir "..\..\dist\sunreeview"
#endif

; The Korean translation is an official file only in newer Inno Setup 6 releases; older ones
; ship it as an unofficial file. Use whichever exists. Without it the wizard is English only.
#define KoreanIsl AddBackslash(CompilerPath) + "Languages\Korean.isl"
#if !FileExists(KoreanIsl)
  #define KoreanIsl AddBackslash(CompilerPath) + "Languages\Unofficial\Korean.isl"
#endif
#define HasKorean FileExists(KoreanIsl)
#if !HasKorean
  #pragma message "Korean.isl was not found: the installer will be English only"
#endif

#define MyAppName "sunReeview"
#define MyAppExe "sunReeview.exe"

[Setup]
; Fixed identifier (the double brace is Inno Setup's escape for a literal brace).
AppId={{4FA1488D-105C-4031-9EC4-EC20A18A7333}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=sunReeview
DefaultDirName={localappdata}\Programs\sunReeview
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\icons\sunReeview.ico
UninstallDisplayIcon={app}\{#MyAppExe}
OutputBaseFilename=sunReeview-Setup-{#MyAppVersion}-win-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Ask to close a running sunReeview before files are replaced (a silent install closes it).
CloseApplications=yes
RestartApplications=no

[Languages]
#if HasKorean
Name: "korean"; MessagesFile: "{#KoreanIsl}"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#MyBundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
