; Instalador do Claude Usage (Inno Setup 6) — https://jrsoftware.org/isinfo.php
; Compile com:  ISCC.exe /DMyAppVersion=1.0.0 installer\ClaudeUsage.iss

#define MyAppName "Claude Usage"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppExe "ClaudeUsage.exe"

[Setup]
AppId={{8C3A2F7E-5B1D-4E2A-9F6C-2D7B1A9E4C11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Claude Usage
DefaultDirName={localappdata}\Programs\Claude Usage
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ClaudeUsage-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=..\assets\wizard-side-1x.bmp,..\assets\wizard-side-2x.bmp
WizardSmallImageFile=..\assets\wizard-small-1x.bmp,..\assets\wizard-small-2x.bmp
DisableWelcomePage=no
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription=Instalador do {#MyAppName}
VersionInfoProductName={#MyAppName}
CloseApplications=force
MinVersion=10.0.17763

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
ptbr.WelcomeLabel1=Bem-vindo ao {#MyAppName}
ptbr.WelcomeLabel2=Este assistente vai instalar o {#MyAppName} {#MyAppVersion} no seu computador.%n%nEle mostra o uso da sua conta do Claude (sessão e semana) num ícone perto do relógio e avisa quando você estiver chegando no limite.%n%nClique em Avançar para continuar.
ptbr.FinishedHeadingLabel=Tudo pronto!
ptbr.FinishedLabel=O {#MyAppName} foi instalado.%n%nO ícone aparece perto do relógio. Clique nele e depois em "Conectar ao Claude". Se não encontrar o ícone, clique na setinha ^ ao lado do relógio.

[Tasks]
Name: "autostart"; Description: "Iniciar o Claude Usage junto com o Windows"; GroupDescription: "Opções:"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; a 1.0.0/1.0.1 era um arquivo único; a pasta _internal da versão nova substitui tudo
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\ClaudeUsage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; o mesmo valor que o botão "Iniciar com o Windows" do app usa
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Claude Usage"; ValueData: """{app}\{#MyAppExe}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM {#MyAppExe} /F"; Flags: runhidden; RunOnceId: "FecharApp"
