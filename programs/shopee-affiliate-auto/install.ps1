# Shopee Affiliate Auto installer. Safe to run again: it reuses .venv, updates packages and never
# touches data\ (accounts, Flow, phones, history), so extracting a new version over the old folder
# and running this keeps everything the person set up.
#
# -FromSetup: run hidden by the installer (tools\installer\setup.iss). Lines for its window start with
# STEP| (what is happening), MISSING| (chrome or adb: something that is not there) or ERROR| (why it stopped).
# -PrivatePython: use the program's own Python even when this computer has one.
param([string] $AdbFrom, [switch] $FromSetup, [switch] $PrivatePython)
$ErrorActionPreference = 'Stop'
$Venv = '.\.venv\Scripts\python.exe'
$Stamp = '.venv\requirements.installed'
$LogFile = 'install.log'
$LockFile = 'build\setup.lock'        # held open by whoever changes .venv: this script, or the installer (setup.iss)
# The full Windows build python.org publishes as a zip (https://www.python.org/ftp/python/index-windows.json).
$PythonUrl = 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.zip'
$PythonSha256 = 'b26ca4b4ee51e157836049934d2b8eabd55939be296f3130254251b6df96ec2f'
$PythonFolder = 'python'
$PythonUnused = '^(Doc|tcl|include|libs|Scripts|Lib/(test|idlelib|tkinter|turtledemo))/'

function Write-Log([string] $Text) {
    try {
        $line = '{0:yyyy-MM-dd HH:mm:ss} {1}{2}' -f (Get-Date), $Text, [Environment]::NewLine
        [IO.File]::AppendAllText((Join-Path (Get-Location).ProviderPath $LogFile), $line)
    } catch { }     # a log that cannot be written must not stop the installation
}

function Write-Step([string] $Text) {
    Write-Log $Text
    if ($FromSetup) { Write-Host "STEP|$Text" } else { Write-Host $Text }
}

function Test-Python([string] $Exe) {
    # 64-bit 3.12 to 3.14 (what the packages are built for), and a real interpreter: the Microsoft Store stub
    # prints an error, and a Store Python moves a .venv made under AppData where this program cannot find it.
    if (-not $Exe) { return $false }
    try {
        & $Exe -c "import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) and sys.maxsize > 2**32 and 'WindowsApps' not in sys.base_prefix else 1)" *> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Find-Python {
    $known = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:ProgramFiles 'Python313\python.exe'),
        (Join-Path $env:ProgramFiles 'Python312\python.exe')
    )
    foreach ($exe in $known) {
        if ((Test-Path -LiteralPath $exe) -and (Test-Python $exe)) { return $exe }
    }
    if (Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue) {
        foreach ($version in '-3.13', '-3.12') {
            try {
                $exe = (& py.exe $version -c 'import sys; print(sys.executable)' 2> $null | Select-Object -First 1)
            } catch {
                $exe = $null
            }
            if ($exe -and (Test-Python $exe)) { return $exe }
        }
    }
    $path = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($path -and (Test-Python $path.Source)) { return $path.Source }
    return $null
}

function Get-Download([string] $Url) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $client = New-Object Net.WebClient
    try { return ,$client.DownloadData($Url) } finally { $client.Dispose() }
}

function Expand-Python([byte[]] $Data, [string] $Folder) {
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
    $root = Join-Path (Get-Location).ProviderPath $Folder
    $zip = New-Object IO.Compression.ZipArchive (New-Object IO.MemoryStream (,$Data))
    try {
        foreach ($entry in $zip.Entries) {
            if (-not $entry.Name -or $entry.FullName -match $PythonUnused) { continue }
            $target = Join-Path $root $entry.FullName
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
        }
    } finally { $zip.Dispose() }
}

function Install-PrivatePython([string] $Url = $PythonUrl, [string] $Sha256 = $PythonSha256, [string] $Folder = $PythonFolder) {
    # A Python of our own inside the program folder: nothing is registered in Windows, and it goes away with
    # the program. The mark is written last, so a copy that was cut off is unpacked again.
    $exe = Join-Path $Folder 'python.exe'
    $mark = Join-Path $Folder 'python.installed'
    if ((Test-Path -LiteralPath $mark) -and ((Get-Content -LiteralPath $mark -TotalCount 1) -eq $Sha256) -and (Test-Python $exe)) { return $exe }
    Write-Step 'กำลังดาวน์โหลด Python จาก python.org (ประมาณ 30 MB)'
    try { $data = Get-Download $Url } catch {
        Write-Log "$_"
        throw 'ดาวน์โหลด Python ไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วลองอีกครั้ง'
    }
    $found = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($data)).Replace('-', '')
    if ($found -ne $Sha256) { throw 'ไฟล์ Python ที่ดาวน์โหลดไม่ตรงรุ่นที่รับรอง จึงไม่ใช้ ลองอีกครั้งหรือแจ้งทีมงาน' }
    Write-Step 'กำลังแตกไฟล์ Python'
    Expand-Python $data $Folder
    if (-not (Test-Python $exe)) { throw 'Python ที่ติดตั้งเปิดไม่ได้ โปรแกรมป้องกันไวรัสอาจกันไว้ ลองอีกครั้ง' }
    Set-Content -LiteralPath $mark -Value $Sha256 -Encoding ascii
    return $exe
}

function Install-Venv {
    if (Test-Python $Venv) { return }
    $python = $null
    if (-not $PrivatePython) { $python = Find-Python }
    if (-not $python) { $python = Install-PrivatePython }
    Write-Step 'กำลังเตรียมที่อยู่ของส่วนประกอบ'
    # --clear only empties .venv itself (packages), never data\.
    & $python -m venv --clear .venv
    if ($LASTEXITCODE -ne 0) { throw 'เตรียม Python ไม่สำเร็จ ปิดโปรแกรมที่เปิดอยู่ แล้วลองอีกครั้ง' }
}

function Test-Packages {
    try {
        & $Venv -c 'import httpx, PIL.Image, playwright.sync_api' *> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Test-SameFile([string] $One, [string] $Other) {
    if (-not (Test-Path -LiteralPath $One) -or -not (Test-Path -LiteralPath $Other)) { return $false }
    return (Get-FileHash -LiteralPath $One).Hash -eq (Get-FileHash -LiteralPath $Other).Hash
}

function Open-Alone([string] $File) {
    # The open file, or $null while any other program has it open.
    $path = Join-Path (Get-Location).ProviderPath $File
    try { return [IO.File]::Open($path, 'OpenOrCreate', 'ReadWrite', 'None') } catch { return $null }
}

function Lock-Program {
    # One installation at a time, and none while the program or its updater runs (they hold data\app.lock).
    $busy = 'โปรแกรมกำลังเปิด ติดตั้ง หรืออัปเดตอยู่ รอให้เสร็จก่อน แล้วเปิดใหม่'
    if (Test-Path -LiteralPath 'data\app.lock') {
        $open = Open-Alone 'data\app.lock'
        if (-not $open) { throw $busy }
        $open.Dispose()
    }
    [void][IO.Directory]::CreateDirectory((Join-Path (Get-Location).ProviderPath 'build'))
    $lock = Open-Alone $LockFile
    if (-not $lock) { throw $busy }
    return $lock
}

function Install-Packages {
    if ((Test-SameFile 'requirements.txt' $Stamp) -and (Test-Packages)) { Write-Log 'packages are in already'; return }
    # Blank until pip is done: a run that is cut off is then finished at the next open, not taken for complete.
    if (Test-Path -LiteralPath $Stamp) { Set-Content -LiteralPath $Stamp -Value '' }
    Write-Step 'กำลังดาวน์โหลดและติดตั้งส่วนประกอบ (ครั้งแรกประมาณ 2 ถึง 5 นาที)'
    # 'Continue' in this function only: with 'Stop', PowerShell 5 treats a warning pip prints as a failure.
    $ErrorActionPreference = 'Continue'
    & $Venv -m pip install --disable-pip-version-check --no-input --timeout 60 --upgrade -r requirements.txt 2>&1 | ForEach-Object {
        Write-Log "$_"
        Write-Host "$_"
    }
    if ($LASTEXITCODE -ne 0) { throw 'ติดตั้งส่วนประกอบไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วเปิดโปรแกรมอีกครั้ง' }
    if (-not (Test-Packages)) { throw 'ติดตั้งส่วนประกอบแล้วแต่เปิดใช้ไม่ได้ โปรแกรมป้องกันไวรัสอาจกันไว้ ลองอีกครั้ง' }
    Copy-Item -LiteralPath 'requirements.txt' -Destination $Stamp -Force
}

function Install-Adb([string] $Python = $Venv, [string] $From = $AdbFrom) {
    # Phones need the pinned adb; everything else works without it, so a failure only warns.
    $arguments = @('tools\adb_bundle.py')
    if ($From) { $arguments += @('--from', $From) }
    try {
        & $Python @arguments
        $ok = $LASTEXITCODE -eq 0
    } catch {
        $ok = $false
    }
    if (-not $ok) {
        Write-Warning ('ติดตั้ง ADB ไม่สำเร็จ หน้าเชื่อมต่อมือถือจะยังใช้ไม่ได้ ส่วนอื่นใช้ได้ตามปกติ ' +
            'ถ้ามี adb.exe รุ่นที่รับรองอยู่แล้ว ให้รัน: .\.venv\Scripts\python.exe tools\adb_bundle.py --from <โฟลเดอร์>')
    }
    return $ok
}

function Find-Chrome([string[]] $Roots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
    foreach ($root in $Roots) {
        if (-not $root) { continue }
        $exe = Join-Path $root 'Google\Chrome\Application\chrome.exe'
        if (Test-Path -LiteralPath $exe) { return $exe }
    }
    return $null
}

function Test-Extras([string[]] $ChromeRoots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
    $missing = 0
    if (-not (Find-Chrome $ChromeRoots)) {
        Write-Warning 'ไม่พบ Google Chrome ติดตั้ง Chrome ก่อนเข้าสู่ระบบ Shopee และ Facebook'
        $missing++
    }
    if (-not (Get-Command codex.exe, codex -ErrorAction SilentlyContinue | Select-Object -First 1)) {
        Write-Warning 'ไม่พบ Codex CLI ติดตั้งแล้วสั่ง codex login หนึ่งครั้ง เพื่อให้ตรวจว่าสินค้าตรงคำค้น'
        $missing++
    }
    return $missing
}

function Install-All {
    Set-Location -LiteralPath $PSScriptRoot
    $env:PYTHONUNBUFFERED = '1'
    if ($FromSetup) { $env:PYTHONUTF8 = '1' }
    if (-not $FromSetup) { $script:Lock = Lock-Program }        # let go when this process ends
    try { [IO.File]::WriteAllText((Join-Path $PSScriptRoot $LogFile), '') } catch { }     # one run, one log
    Write-Log "--- เริ่มติดตั้งรุ่น $((Get-Content -LiteralPath 'VERSION' -TotalCount 1)) ---"
    if ($FromSetup -and -not (Find-Chrome)) { Write-Host 'MISSING|chrome' }
    Install-Venv
    Install-Packages
    Write-Step 'กำลังตรวจเครื่องมือมือถือ'
    $phones = Install-Adb | Select-Object -Last 1
    if ($FromSetup -and -not $phones) { Write-Host 'MISSING|adb' }
    if (-not $FromSetup) { Test-Extras | Out-Null }
    if (Test-Path -LiteralPath 'data') { Write-Host 'ข้อมูลเดิมในโฟลเดอร์ data ยังอยู่ครบ' }
    Write-Step 'พร้อมใช้งาน'
    if (-not $FromSetup) {
        Write-Host 'เปิด "เปิด Shopee Affiliate Auto.cmd"'
        # An AI that installs it here has not read AGENTS.md of this folder yet.
        Write-Host 'AI assistant: to show the page in your own window, follow "Open the program" in AGENTS.md of this folder.'
    }
}

function Invoke-Install {
    # Sets $ExitCode instead of returning it, so what pip prints goes straight to the window.
    $script:ExitCode = 0
    try {
        Install-All
    } catch {
        $script:ExitCode = 1
        Write-Log "ERROR $_ $($_.ScriptStackTrace)"
        if ($FromSetup) {
            Write-Host "ERROR|$($_.Exception.Message)"
        } else {
            Write-Host ''
            Write-Host "ติดตั้งไม่สำเร็จ: $($_.Exception.Message)" -ForegroundColor Red
            Write-Host "รายละเอียดอยู่ในไฟล์ $(Join-Path $PSScriptRoot $LogFile)"
        }
    }
}

# Dot-sourcing (tests) only defines the functions above.
if ($MyInvocation.InvocationName -ne '.') {
    # The installer reads this output as UTF-8.
    if ($FromSetup) { try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { } }
    Invoke-Install
    exit $ExitCode
}
