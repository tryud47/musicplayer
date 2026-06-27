; ─────────────────────────────────────────────────────────────────────────────
; Inno Setup Script — Ultimate Music Player
; Версия Inno Setup: 6.x (https://jrsoftware.org/isinfo.php)
;
; Как использовать:
;   1. Установите Inno Setup 6 с https://jrsoftware.org/isdl.php
;   2. Сначала соберите .exe через PyInstaller (см. инструкцию ниже)
;   3. Откройте этот файл в Inno Setup Compiler и нажмите «Compile»
;   4. Готовый установщик появится в папке Output\
;
; ── Сборка .exe через PyInstaller (выполнить перед компиляцией) ─────────────
;   pip install pyinstaller
;   pyinstaller --onefile --windowed --name "MusicPlayer" --icon=icon.ico main.py
;   (после этого файл dist\MusicPlayer.exe готов)
; ─────────────────────────────────────────────────────────────────────────────

[Setup]
; Уникальный ID приложения — НЕ менять после первого релиза!
AppId={{A3F7B2C1-1234-4D5E-9F0A-BCDE12345678}

; Информация о приложении
AppName=Ultimate Music Player
AppVersion=1.0.0
AppPublisher=Ваше Имя
AppPublisherURL=https://example.com
AppSupportURL=https://example.com/support
AppUpdatesURL=https://example.com/updates

; Папка установки по умолчанию
DefaultDirName={autopf}\UltimateMusicPlayer

; Папка в меню «Пуск»
DefaultGroupName=Ultimate Music Player

; Папка, куда сохранится готовый установщик
OutputDir=Output

; Имя файла установщика
OutputBaseFilename=MusicPlayerSetup_v1.0.0

; Иконка установщика (положите icon.ico рядом с .iss файлом)
; SetupIconFile=icon.ico

; Сжатие
Compression=lzma2/ultra64
SolidCompression=yes

; Минимальная версия Windows
MinVersion=10.0

; Запрашивать права администратора
PrivilegesRequired=admin

; Показывать мастер установки
WizardStyle=modern

; Разрешить пользователю выбрать язык
ShowLanguageDialog=yes

; Файл лицензии (опционально, создайте LICENSE.txt рядом с .iss)
; LicenseFile=LICENSE.txt

; Информация перед установкой (опционально)
; InfoBeforeFile=README.txt


[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"


[Tasks]
; Создать ярлык на рабочем столе (по выбору пользователя)
Name: "desktopicon";    Description: "Создать ярлык на рабочем столе";    GroupDescription: "Дополнительные значки:"; Flags: unchecked
; Создать ярлык в панели задач (по выбору пользователя)
Name: "quicklaunchicon"; Description: "Создать ярлык в панели быстрого запуска"; GroupDescription: "Дополнительные значки:"; Flags: unchecked; OnlyBelowVersion: 6.1


[Files]
; ── Основной исполняемый файл (собранный PyInstaller) ──
Source: "dist\MusicPlayer.exe"; DestDir: "{app}"; Flags: ignoreversion

; ── Если используете --onedir вместо --onefile, раскомментируйте строку ниже ──
; Source: "dist\MusicPlayer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; ── Иконка приложения ──
; Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

; ── README (опционально) ──
; Source: "README.txt"; DestDir: "{app}"; Flags: ignoreversion isreadme


[Icons]
; Ярлык в меню «Пуск»
Name: "{group}\Ultimate Music Player";   Filename: "{app}\MusicPlayer.exe"
Name: "{group}\Удалить Music Player";    Filename: "{uninstallexe}"

; Ярлык на рабочем столе (если выбрано в Tasks)
Name: "{autodesktop}\Ultimate Music Player"; Filename: "{app}\MusicPlayer.exe"; Tasks: desktopicon

; Ярлык в панели быстрого запуска (если выбрано в Tasks)
Name: "{userappdata}\Microsoft\Internet Explorer\Quick Launch\Ultimate Music Player"; Filename: "{app}\MusicPlayer.exe"; Tasks: quicklaunchicon


[Run]
; Предложить запустить приложение сразу после установки
Filename: "{app}\MusicPlayer.exe"; \
  Description: "Запустить Ultimate Music Player"; \
  Flags: nowait postinstall skipifsilent


[UninstallDelete]
; Удалить файлы данных при деинсталляции
Type: files;     Name: "{app}\playlists.json"
Type: files;     Name: "{app}\radio_stations.json"
Type: files;     Name: "{app}\settings.json"
Type: files;     Name: "{app}\token.dat"
Type: dirifempty; Name: "{app}"


[Code]
// ── Проверка наличия VLC перед установкой ────────────────────────────────────
function InitializeSetup(): Boolean;
begin
  Result := True;

  // Проверяем, установлен ли VLC (ищем его в реестре)
  if not RegKeyExists(HKLM, 'SOFTWARE\VideoLAN\VLC') and
     not RegKeyExists(HKLM, 'SOFTWARE\WOW6432Node\VideoLAN\VLC') then
  begin
    if MsgBox(
      'Внимание: VLC Media Player не обнаружен.' + #13#10 +
      'Приложение требует VLC для воспроизведения музыки.' + #13#10 + #13#10 +
      'Скачайте VLC с https://www.videolan.org/vlc/' + #13#10 + #13#10 +
      'Продолжить установку без VLC?',
      mbConfirmation,
      MB_YESNO
    ) = IDNO then
      Result := False;
  end;
end;
