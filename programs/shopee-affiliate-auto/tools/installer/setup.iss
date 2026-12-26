; The one file a customer downloads. Built by tools/setup_exe.py from the folder tools/package.py made:
;   ISCC /DFolder=<dist\shopee-affiliate-auto> /DVersion=1.0.0 /DChannel=rc /O<out> /F<name> setup.iss
;
; Per user, no administrator: %LOCALAPPDATA%\Programs\Shopee Affiliate Auto, shortcuts and the uninstall entry of
; this person only. The files are copied here; Python and the packages are install.ps1's work, run hidden.
; data\ is not in the package, so installing over an older copy keeps it.
;
; For tests: /TESTROOT=<folder> puts the shortcuts there and names the registry key ShopeeAffiliateAuto-TEST_is1;
; /PRIVATEPYTHON=1 ignores the Python of this computer; the uninstaller takes /DELETEDATA=1 when it is silent.

#ifndef Folder
  #error Build this with tools/package.py
#endif
#define App "Shopee Affiliate Auto"
#define Launcher "เปิด Shopee Affiliate Auto.cmd"
#define Guide "อ่านก่อนติดตั้ง.txt"
#define Adb(str Name) 'Source: "' + Folder + '\bin\adb\' + Name + '"; DestDir: "{app}\bin\adb"; Flags: ignoreversion; ' + \
  'Check: Differs(''' + Name + ''', ''' + GetSHA256OfFile(Folder + "\bin\adb\" + Name) + '''); BeforeInstall: SetAside(''' + Name + ''')'

[Setup]
AppId={code:AppKey}
AppName={#App}
AppVersion={#Version}
AppVerName={#App} {#Version}
AppPublisher=Triple School
VersionInfoVersion={#Version}
VersionInfoDescription={#App} Setup ({#Channel})
UninstallDisplayName={#App}
UninstallDisplayIcon={app}\assets\icon.ico
DefaultDirName={localappdata}\Programs\{#App}
DisableWelcomePage=no
DisableDirPage=auto
; FolderProblem below asks a better question.
DirExistsWarning=no
DisableProgramGroupPage=yes
DisableReadyPage=yes
UsePreviousLanguage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; .venv and, when this computer has no Python, python\
ExtraDiskSpaceRequired=300000000
Compression=lzma2/max
SolidCompression=yes
; The program is a console window; Differs, SetAside and AskToClose below handle files in use.
CloseApplications=no
SetupLogging=yes
WizardStyle=modern
WizardSmallImageFile=wizard.png
SetupIconFile={#Folder}\assets\icon.ico

[Languages]
Name: th; MessagesFile: "compiler:Languages\Thai.isl"

[Messages]
WelcomeLabel1=ติดตั้ง [name]
WelcomeLabel2=ตัวติดตั้งนี้จะใส่ [name/ver] ลงในคอมพิวเตอร์ของคุณ%n%nใช้เวลาประมาณ 3 ถึง 10 นาที และต้องต่ออินเทอร์เน็ต ถ้าเคยติดตั้งแล้ว บัญชี ชุดงาน และประวัติเดิมจะอยู่ครบ
SelectDirLabel3=โปรแกรมจะอยู่ในโฟลเดอร์นี้ ไม่ต้องเปลี่ยนก็ได้
SelectDirBrowseLabel=กดถัดไปเพื่อเริ่มติดตั้ง หรือกดเรียกดูเพื่อเลือกโฟลเดอร์อื่น
FinishedHeadingLabel=ติดตั้ง [name] เสร็จแล้ว
FinishedLabel=เปิดโปรแกรมได้จากไอคอน [name] บนหน้าจอหลัก หรือในเมนูเริ่มของ Windows
ClickFinish=กดเสร็จสิ้นเพื่อปิดหน้าต่างนี้
ConfirmUninstall=ต้องการถอนการติดตั้ง %1 ใช่ไหม%n%nขั้นต่อไปจะถามว่าจะเก็บบัญชี ชุดงาน และประวัติของคุณไว้หรือไม่

[InstallDelete]
; An update that was cut off: every file is written again now, so the launcher must not put old ones back.
Type: files; Name: "{app}\build\update.incomplete"

[Files]
Source: "{#Folder}\*"; DestDir: "{app}"; Excludes: "\bin\adb\adb.exe,\bin\adb\AdbWinApi.dll,\bin\adb\AdbWinUsbApi.dll"; Flags: ignoreversion recursesubdirs
{#Adb("adb.exe")}
{#Adb("AdbWinApi.dll")}
{#Adb("AdbWinUsbApi.dll")}

[Icons]
Name: "{code:Desktop}\{#App}"; Filename: "{app}\{#Launcher}"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"; Comment: "เปิดโปรแกรม"
Name: "{code:Menu}\{#App}"; Filename: "{app}\{#Launcher}"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"; Comment: "เปิดโปรแกรม"
Name: "{code:Menu}\คู่มือและวิธีแก้ปัญหา"; Filename: "{app}\{#Guide}"
Name: "{code:Menu}\ถอนการติดตั้ง {#App}"; Filename: "{uninstallexe}"

[Run]
Filename: "https://www.google.com/chrome/"; Description: "เปิดหน้าดาวน์โหลด Google Chrome"; Flags: postinstall nowait skipifsilent shellexec; Check: NoChrome
Filename: "{app}\{#Launcher}"; WorkingDir: "{app}"; Description: "เปิด {#App}"; Flags: postinstall nowait skipifsilent shellexec; Check: HasChrome

[UninstallDelete]
; What uninstall.ps1 removes too, for a computer that does not let it run. Links are not followed.
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\build"
Type: files; Name: "{app}\install.log"

[Code]
const
  PartsFailed = 9;  { exit code of a silent installation whose packages are not in yet }

var
  ChromeMissing, PhoneToolMissing, PartsMissing, DeleteData, NotAllRemoved: Boolean;
  Reason: String;
  Lock: TFileStream;

{ ----- where things go ----- }

function TestRoot: String;
begin
  Result := ExpandConstant('{param:TESTROOT|}');
end;

function AppKey(Param: String): String;
begin
  Result := 'ShopeeAffiliateAuto';
  if TestRoot <> '' then
    Result := Result + '-TEST';
end;

function Desktop(Param: String): String;
begin
  Result := ExpandConstant('{userdesktop}');
  if TestRoot <> '' then
    Result := TestRoot + '\Desktop';
end;

function Menu(Param: String): String;
begin
  Result := ExpandConstant('{userprograms}\{#App}');
  if TestRoot <> '' then
    Result := TestRoot + '\StartMenu';
end;

{ ----- a copy that is open ----- }

{ The open file, or nil while any other program has it open. }
function OpenAlone(Name: String): TFileStream;
begin
  try
    Result := TFileStream.Create(Name, fmOpenReadWrite or fmShareExclusive);
  except
    Result := nil;
  end;
end;

{ start.py and updater.py keep data\app.lock open for as long as they run (storage.lock_folder); install.ps1 and
  this installer keep build\setup.lock open while they change the program. }
function IsHeld(Name: String): Boolean;
var
  Opened: TFileStream;
begin
  Result := False;
  if not FileExists(Name) then
    Exit;
  Opened := OpenAlone(Name);
  Result := Opened = nil;
  if not Result then
    Opened.Free;
end;

function IsOpen: Boolean;
begin
  Result := IsHeld(ExpandConstant('{app}\data\app.lock')) or IsHeld(ExpandConstant('{app}\build\setup.lock'));
end;

procedure LetGo;
begin
  if Lock <> nil then
    Lock.Free;
  Lock := nil;
end;

{ From here until the parts are in, the launcher does not start the program. }
procedure Hold;
var
  Name: String;
begin
  Name := ExpandConstant('{app}\build\setup.lock');
  if ForceDirectories(ExtractFileDir(Name)) and (FileExists(Name) or SaveStringToFile(Name, '', False)) then
    Lock := OpenAlone(Name);
end;

{ True once no copy is open. A silent run does not wait. }
function AskToClose: Boolean;
begin
  Result := not IsOpen;
  while not Result do
  begin
    if SuppressibleMsgBox('{#App} เปิดอยู่' + #13#10#13#10 +
        'ปิดหน้าต่างของโปรแกรมก่อน รอสักครู่ แล้วกดลองใหม่' + #13#10 +
        'ถ้ากำลังโพสต์หรือสร้างคลิปอยู่ รอให้ขั้นตอนนั้นจบก่อน', mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
      Exit;
    Result := not IsOpen;
  end;
end;

{ ----- installing ----- }

{ adb keeps running after the program closes, and Triple Bot may be using it. The same build is left alone;
  another one is moved aside, which Windows allows for a running file. build\ is emptied by later updates. }
function AdbFile(Name: String): String;
begin
  Result := ExpandConstant('{app}\bin\adb\') + Name;
end;

function Differs(Name, Hash: String): Boolean;
begin
  Result := True;
  if FileExists(AdbFile(Name)) then
    try
      Result := CompareText(GetSHA256OfFile(AdbFile(Name)), Hash) <> 0;
    except
      Log(GetExceptionMessage);
    end;
end;

procedure SetAside(Name: String);
var
  Folder: String;
begin
  Folder := ExpandConstant('{app}\build\old-adb-') + GetDateTimeString('yyyymmddhhnnss', #0, #0);
  if FileExists(AdbFile(Name)) and ForceDirectories(Folder) then
    RenameFile(AdbFile(Name), Folder + '\' + Name);
end;

function InstalledVersion: String;
var
  Text: AnsiString;
begin
  Result := '';
  if LoadStringFromFile(ExpandConstant('{app}\VERSION'), Text) then
    Result := Trim(String(Text));
end;

function IsOlderThanInstalled: Boolean;
var
  Mine, Theirs: Int64;
begin
  Result := StrToVersion('{#Version}', Mine) and StrToVersion(InstalledVersion, Theirs) and
    (ComparePackedVersion(Mine, Theirs) < 0);
end;

{ Nothing in it but these folders (names between bars: '|data|build|'); an empty text asks for an empty folder. }
function HoldsOnly(Folder, Names: String): Boolean;
var
  Found: TFindRec;
begin
  Result := True;
  if not FindFirst(Folder + '\*', Found) then
    Exit;
  try
    repeat
      if (Found.Name <> '.') and (Found.Name <> '..') and (Pos('|' + Lowercase(Found.Name) + '|', Names) = 0) then
        Result := False;
    until not Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

{ A folder with somebody's own files is refused, whatever its name: installing would overwrite and uninstalling would
  delete files with the same names. Ours are: a copy with our build.json, one uninstalled with its data kept, one of the
  usual name where an installation was cut off (it has our program, but not yet the list), and the folder this installer
  itself chooses when an uninstallation could not clear all of it. }
function FolderProblem(Folder: String): String;
var
  Text: AnsiString;
begin
  Result := '';
  if HoldsOnly(Folder, '') or (FileExists(Folder + '\data\app.lock') and FileExists(Folder + '\data\state.sqlite')) then
    Exit;
  if (CompareText(RemoveBackslashUnlessRoot(Folder), ExpandConstant('{localappdata}\Programs\{#App}')) = 0) and
      HoldsOnly(Folder, '|data|build|bin|python|.venv|') then
    Exit;
  if (CompareText(ExtractFileName(RemoveBackslashUnlessRoot(Folder)), '{#App}') = 0) and
      FileExists(Folder + '\shopee_chrome.py') then
    Exit;
  if LoadStringFromFile(Folder + '\build.json', Text) and (Pos('"shopee-affiliate-auto"', String(Text)) > 0) then
    Exit;
  Result := 'โฟลเดอร์นี้มีไฟล์อื่นอยู่แล้ว เลือกโฟลเดอร์ว่าง หรือใช้โฟลเดอร์ที่ตัวติดตั้งเลือกให้';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Problem: String;
begin
  Result := True;
  if CurPageID <> wpSelectDir then
    Exit;
  Problem := FolderProblem(WizardDirValue);
  Result := Problem = '';
  if not Result then
    SuppressibleMsgBox(Problem, mbError, MB_OK, IDOK);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  LetGo;
  Result := FolderProblem(ExpandConstant('{app}'));
  if Result <> '' then
    Exit;
  if IsOlderThanInstalled then
    Result := 'เครื่องนี้มี {#App} รุ่น ' + InstalledVersion + ' ซึ่งใหม่กว่าไฟล์ติดตั้งนี้ ({#Version}) จึงไม่ติดตั้งทับ ใช้โปรแกรมที่มีอยู่ได้เลย'
  else if not AskToClose then
    Result := '{#App} ยังเปิดอยู่ ปิดโปรแกรมแล้วเปิดไฟล์ติดตั้งนี้อีกครั้ง ยังไม่มีอะไรเปลี่ยน'
  else
    Hold;
end;

procedure DeinitializeSetup;
begin
  LetGo;
end;

{ One line from install.ps1 -FromSetup. Anything without a mark is pip's own output. }
procedure ShowLine(const S: String; const Error, FirstLine: Boolean);
begin
  Log(S);
  if Pos('STEP|', S) = 1 then
  begin
    WizardForm.StatusLabel.Caption := Copy(S, 6, Length(S));
    WizardForm.FilenameLabel.Caption := '';
  end
  else if S = 'MISSING|chrome' then
    ChromeMissing := True
  else if S = 'MISSING|adb' then
    PhoneToolMissing := True
  else if Pos('ERROR|', S) = 1 then
    Reason := Copy(S, 7, Length(S))
  else
    WizardForm.FilenameLabel.Caption := Copy(Trim(S), 1, 90);
end;

function PowerShell(Script, Params: String; OnLine: TOnLog): Boolean;
var
  Code: Integer;
begin
  Result := False;
  try
    Result := ExecAndLogOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\') + Script + '"' + Params,
      ExpandConstant('{app}'), SW_SHOWNORMAL, ewWaitUntilTerminated, Code, OnLine) and (Code = 0);
  except
    Log(GetExceptionMessage);
  end;
end;

procedure InstallParts;
var
  Params: String;
begin
  Params := ' -FromSetup';
  if ExpandConstant('{param:PRIVATEPYTHON|0}') = '1' then
    Params := Params + ' -PrivatePython';
  WizardForm.ProgressGauge.Style := npbstMarquee;
  repeat
    Reason := 'Windows หรือโปรแกรมป้องกันไวรัสไม่ให้ตัวติดตั้งทำงาน';
    PhoneToolMissing := False;
    PartsMissing := not PowerShell('install.ps1', Params, @ShowLine);
    if not PartsMissing then
      Break;
  until SuppressibleMsgBox('ติดตั้งส่วนประกอบไม่สำเร็จ' + #13#10#13#10 + Reason + #13#10#13#10 +
      'กดลองใหม่ หรือกดยกเลิกแล้วเปิดโปรแกรมภายหลัง โปรแกรมจะติดตั้งส่วนที่เหลือให้เอง' + #13#10#13#10 +
      'ไฟล์รายละเอียดสำหรับส่งให้ทีมงาน:' + #13#10 + ExpandConstant('{app}\install.log') + #13#10 + ExpandConstant('{log}'),
      mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY;
  WizardForm.ProgressGauge.Style := npbstNormal;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssPostInstall then
    Exit;
  InstallParts;
  LetGo;
end;

function NoChrome: Boolean;
begin
  Result := ChromeMissing;
end;

function HasChrome: Boolean;
begin
  Result := not ChromeMissing;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Text: String;
begin
  if CurPageID <> wpFinished then
    Exit;
  Text := '';
  if PartsMissing then
    Text := Text + #13#10#13#10 + 'ยังติดตั้งส่วนประกอบไม่ครบ ต่ออินเทอร์เน็ตแล้วเปิดโปรแกรมจากไอคอน โปรแกรมจะติดตั้งต่อให้เอง';
  if ChromeMissing then
    Text := Text + #13#10#13#10 + 'ไม่พบ Google Chrome ในเครื่องนี้ ติดตั้ง Chrome ก่อนเปิดโปรแกรม เพราะต้องใช้เข้าสู่ระบบ Shopee, Facebook และ YouTube';
  if PhoneToolMissing then
    Text := Text + #13#10#13#10 + 'เครื่องมือเชื่อมมือถือยังไม่พร้อม โปรแกรมป้องกันไวรัสอาจกันไว้ ส่วนอื่นใช้ได้ตามปกติ';
  if Text <> '' then
  begin
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + Text;
    WizardForm.AdjustLabelHeight(WizardForm.FinishedLabel);
    WizardForm.RunList.Top := WizardForm.FinishedLabel.Top + WizardForm.FinishedLabel.Height + ScaleY(12);
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if PartsMissing then
    Result := PartsFailed;
end;

{ ----- uninstalling ----- }

function InitializeUninstall: Boolean;
begin
  Result := AskToClose;
end;

{ Keeping is the first button and what a silent run does. Deleting is asked twice. }
function AskToDeleteData: Boolean;
begin
  Result := False;
  if not DirExists(ExpandConstant('{app}\data')) then
    Exit;
  if UninstallSilent then
    Result := ExpandConstant('{param:DELETEDATA|0}') = '1'
  else if MsgBox('เก็บข้อมูลของคุณไว้ไหม' + #13#10#13#10 +
      'ข้อมูลคือบัญชีที่เชื่อมไว้ ชุดงาน มือถือ คลิป และประวัติการโพสต์' + #13#10#13#10 +
      'กด ใช่ เพื่อเก็บไว้ (แนะนำ) ติดตั้งใหม่แล้วใช้ต่อได้ทันที' + #13#10 +
      'กด ไม่ เพื่อลบข้อมูลทั้งหมด', mbConfirmation, MB_YESNO) = IDNO then
    Result := MsgBox('ลบข้อมูลทั้งหมดถาวร กู้คืนไม่ได้ ยืนยันไหม', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure LogLine(const S: String; const Error, FirstLine: Boolean);
begin
  Log(S);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    DeleteData := AskToDeleteData;
    if not AskToClose then      { opened while the question was on the screen }
      Abort;
    NotAllRemoved := not PowerShell('uninstall.ps1', '', @LogLine);
  end
  else if CurUninstallStep = usPostUninstall then
  begin
    if DeleteData and not DelTree(ExpandConstant('{app}\data'), True, True, True) then
      SuppressibleMsgBox('ลบข้อมูลบางส่วนไม่ได้ ปิด Chrome ที่โปรแกรมเปิดไว้ แล้วลบโฟลเดอร์นี้เอง' + #13#10 +
        ExpandConstant('{app}\data'), mbInformation, MB_OK, IDOK);
    RemoveDir(ExpandConstant('{app}'));
    if NotAllRemoved and DirExists(ExpandConstant('{app}')) then
      SuppressibleMsgBox('ลบไฟล์บางส่วนไม่ได้ อาจมีโปรแกรมอื่นใช้อยู่ รีสตาร์ตคอมแล้วเปิดโฟลเดอร์นี้' + #13#10 +
        ExpandConstant('{app}') + #13#10#13#10 + 'ลบทุกอย่างในนั้นได้ ยกเว้นโฟลเดอร์ data ถ้ายังต้องการเก็บข้อมูลไว้', mbInformation, MB_OK, IDOK);
  end;
end;
