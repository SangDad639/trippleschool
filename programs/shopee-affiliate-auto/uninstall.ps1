# Removes the program from its own folder: every file build.json lists (updates included) and the folders made while
# it ran. Run hidden by the uninstaller (tools\installer\setup.iss), which then removes the shortcuts and the rest.
# data\ (accounts, Flow, phones, history) is never touched here: the uninstaller asks the person about it.
# Nothing outside this folder is touched. A link inside it is never followed.
param([string] $Root = $PSScriptRoot)
$ErrorActionPreference = 'Stop'
$Slug = 'shopee-affiliate-auto'
$Keep = 'data', 'dev-data'
$MadeFolders = '.venv', '.deps', 'python', 'build', '__pycache__'
$MadeFiles = 'auth-config.json', 'install.log', 'อ่านก่อนติดตั้ง.txt', 'เปิด Shopee Affiliate Auto.cmd.next', 'build.json'

$script:Left = 0

function Write-Left([string] $Path, $Why) {
    $script:Left++
    Write-Host "ลบไม่ได้: $Path · $($Why.Exception.Message)"
}

function Test-Link([string] $Path) {
    return [bool]([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint)
}

function Read-Release([string] $Folder) {
    # The list of a sold copy, or $null: a developer's checkout or any other folder is left alone.
    $file = Join-Path $Folder 'build.json'
    if (-not (Test-Path -LiteralPath $file) -or (Test-Path -LiteralPath (Join-Path $Folder 'dev.py')) -or
        (Test-Path -LiteralPath (Join-Path $Folder '.git'))) { return $null }
    try { $release = [IO.File]::ReadAllText($file) | ConvertFrom-Json } catch { return $null }
    if ($release.slug -ne $Slug -or -not $release.files) { return $null }
    return $release
}

function Test-OwnPath([string] $Name) {
    # A plain relative path that does not start in a folder that is the person's.
    $parts = $Name -split '/'
    if ($Name -match '[\\:*?"<>|]' -or $parts -contains '' -or $parts -contains '.' -or $parts -contains '..') { return $false }
    return $Keep -notcontains $parts[0].TrimEnd('.', ' ')
}

function Test-BehindLink([string] $Folder, [string] $Name) {
    $at = $Folder
    foreach ($part in ($Name -split '/' | Select-Object -SkipLast 1)) {
        $at = Join-Path $at $part
        if ((Test-Path -LiteralPath $at) -and (Test-Link $at)) { return $true }
    }
    return $false
}

function Remove-OneFile([string] $Path) {
    if (-not [IO.File]::Exists($Path)) { return }
    try {
        [IO.File]::SetAttributes($Path, 'Normal')
        [IO.File]::Delete($Path)
    } catch { Write-Left $Path $_ }
}

function Remove-Links([string] $Folder) {
    # A folder link is taken away by itself first: what it points to is somebody else's.
    foreach ($path in [IO.Directory]::GetDirectories($Folder)) {
        if (Test-Link $path) { [IO.Directory]::Delete($path, $false) } else { Remove-Links $path }
    }
}

function Remove-Folder([string] $Path) {
    if (-not [IO.Directory]::Exists($Path)) { return }
    try {
        if (Test-Link $Path) { [IO.Directory]::Delete($Path, $false); return }
        Remove-Links $Path
        [IO.Directory]::Delete($Path, $true)
    } catch { Write-Left $Path $_ }
}

function Stop-OwnAdb([string] $Folder) {
    # Windows cannot delete a running program. Only the adb started from this folder; another program's stays.
    $exe = Join-Path $Folder 'bin\adb\adb.exe'
    foreach ($process in @(Get-Process -Name adb -ErrorAction SilentlyContinue)) {
        if ($process.Path -eq $exe) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            [void]$process.WaitForExit(5000)
        }
    }
}

function Remove-EmptyFolders([string] $Folder, [string[]] $Names) {
    # Deepest first. A folder that still holds something the program did not put there stays.
    $folders = foreach ($name in $Names) {
        $parts = $name -split '/'
        for ($n = $parts.Count - 1; $n -gt 0; $n--) { $parts[0..($n - 1)] -join '/' }
    }
    foreach ($name in ($folders | Sort-Object -Unique | Sort-Object { ($_ -split '/').Count } -Descending)) {
        $path = Join-Path $Folder $name
        if ((Test-BehindLink $Folder "$name/x") -or -not [IO.Directory]::Exists($path)) { continue }
        Remove-Folder (Join-Path $path '__pycache__')
        if (-not [IO.Directory]::EnumerateFileSystemEntries($path).GetEnumerator().MoveNext()) { Remove-Folder $path }
    }
}

function Remove-Program([string] $Folder) {
    $Folder = [IO.Path]::GetFullPath($Folder).TrimEnd('\')
    $release = Read-Release $Folder
    if (-not $release) {
        Write-Host 'ไม่ใช่โฟลเดอร์ของโปรแกรมที่ติดตั้ง จึงไม่ลบอะไร'
        return $false
    }
    Stop-OwnAdb $Folder
    $names = @($release.files.PSObject.Properties.Name | Where-Object { (Test-OwnPath $_) -and -not (Test-BehindLink $Folder $_) })
    foreach ($name in $names) { Remove-OneFile (Join-Path $Folder $name) }
    foreach ($name in $MadeFolders) { Remove-Folder (Join-Path $Folder $name) }
    Remove-EmptyFolders $Folder $names
    foreach ($name in $MadeFiles) { Remove-OneFile (Join-Path $Folder $name) }
    return $true
}

# Dot-sourcing (tests) only defines the functions above.
if ($MyInvocation.InvocationName -ne '.') {
    try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { }
    if (-not (Remove-Program $Root)) { exit 1 }
    if ($Left) { exit 2 }       # setup.iss tells the person
}
