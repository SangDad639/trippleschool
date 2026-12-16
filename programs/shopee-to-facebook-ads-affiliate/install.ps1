param([switch]$StartWithWindows)

$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    & py -3.13 -m venv (Join-Path $PSScriptRoot ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Python 3.13 is required." }
}
& $python -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

if ($StartWithWindows) {
    $startup = [Environment]::GetFolderPath("Startup")
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $startup "Shopee to Facebook Ads Affiliate.lnk"))
    $shortcut.TargetPath = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Arguments = '"{0}" --quiet' -f (Join-Path $PSScriptRoot "start.py")
    $shortcut.Save()
}
