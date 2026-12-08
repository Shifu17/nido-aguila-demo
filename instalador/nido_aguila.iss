; Instalador de Nido Águila (Inno Setup 6). No se compila a mano: usa herramientas\construir.py,
; que antes arma el programa con PyInstaller y pasa Version y Origen.
;
; - Se instala para el usuario de Windows (sin permisos de administrador): así las actualizaciones se
;   instalan solas, sin la ventana de «¿Permitir cambios?».
; - Los datos del club están en %LOCALAPPDATA%\NidoAguila y el instalador nunca los toca: ni al
;   actualizar ni al desinstalar.

#ifndef Version
  #error Falta /DVersion=x.y.z (usa herramientas\construir.py)
#endif
#ifndef Origen
  #error Falta /DOrigen=<carpeta del programa armado por PyInstaller>
#endif

[Setup]
AppId={{6C2B7E0A-4F1D-4B7C-9C55-2E8A3D51A7F3}
AppName=Nido Águila
AppVersion={#Version}
AppVerName=Nido Águila {#Version}
AppPublisher=Club Nido Águila
AppPublisherURL=https://github.com/Shifu17/nido-aguila-demo
AppUpdatesURL=https://github.com/Shifu17/nido-aguila-demo/releases
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\NidoAguila
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=Nido Águila
PrivilegesRequired=lowest
OutputBaseFilename=NidoAguila-Setup-{#Version}
SetupIconFile=..\nido_aguila\recursos\icono.ico
UninstallDisplayIcon={app}\NidoAguila.exe
UninstallDisplayName=Nido Águila
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[InstallDelete]
; Al actualizar se quita el programa anterior (nunca los datos, que están en otra carpeta).
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Origen}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Nido Águila"; Filename: "{app}\NidoAguila.exe"
Name: "{autodesktop}\Nido Águila"; Filename: "{app}\NidoAguila.exe"; Tasks: escritorio

[Code]
// Al actualizar desde el programa, Nido Águila se cierra solo justo después de abrir el instalador
// (y hace su respaldo de cierre): se le espera hasta 30 segundos antes de reemplazar los archivos.
function InitializeSetup(): Boolean;
var
  Intentos: Integer;
begin
  Intentos := 0;
  while CheckForMutexes('NidoAguilaEnUso') and (Intentos < 60) do
  begin
    Sleep(500);
    Intentos := Intentos + 1;
  end;
  Result := True;
end;

// El programa pasa /ABRIR=no cuando se actualiza al cerrarlo: ya terminó el día, no se reabre.
function DebeAbrir(): Boolean;
begin
  Result := CompareText(ExpandConstant('{param:ABRIR|si}'), 'no') <> 0;
end;

[Run]
; También en las actualizaciones silenciosas el programa se vuelve a abrir solo, salvo con /ABRIR=no.
Filename: "{app}\NidoAguila.exe"; Description: "Abrir Nido Águila"; Flags: nowait postinstall; Check: DebeAbrir
