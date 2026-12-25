# Shopee Affiliate Auto installer. Safe to run again: it reuses .venv, updates packages and never
# touches data\ (accounts, Flow, phones, history), so extracting a new version over the old folder
# and running this keeps everything the person set up.
param([string] $AdbFrom)
$ErrorActionPreference = 'Stop'
$Venv = '.\.venv\Scripts\python.exe'
$Stamp = '.venv\requirements.installed'

function Test-Python([string] $Exe) {
    # 3.12 or newer, and a real interpreter (the Microsoft Store stub prints an error instead).
    if (-not $Exe) { return $false }
    try {
        & $Exe -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' *> $null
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

function Install-Venv {
    if (Test-Python $Venv) { return }
    $python = Find-Python
    if (-not $python) {
        throw 'ไม่พบ Python 3.12 หรือ 3.13 ติดตั้งจาก python.org (ติ๊ก Add python.exe to PATH) แล้วเปิดโปรแกรมอีกครั้ง'
    }
    # --clear only empties .venv itself (packages), never data\.
    & $python -m venv --clear .venv
    if ($LASTEXITCODE -ne 0) { throw 'สร้าง Python environment ไม่สำเร็จ ลองติดตั้ง Python ใหม่แล้วเปิดอีกครั้ง' }
}

function Install-Packages {
    & $Venv -m pip install --disable-pip-version-check --upgrade -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'ติดตั้งส่วนประกอบไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วเปิดโปรแกรมอีกครั้ง' }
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
    Install-Venv
    Install-Packages
    Install-Adb | Out-Null
    Test-Extras | Out-Null
    if (Test-Path -LiteralPath 'data') { Write-Host 'ข้อมูลเดิมในโฟลเดอร์ data ยังอยู่ครบ' }
    Write-Host 'พร้อมใช้งาน เปิด "เปิด Shopee Affiliate Auto.cmd"'
}

# Dot-sourcing (tests) only defines the functions above.
if ($MyInvocation.InvocationName -ne '.') { Install-All }
