param([string] $TripleViralApp, [switch] $StartWithWindows)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if ($TripleViralApp) {
    $appPath = (Resolve-Path -LiteralPath $TripleViralApp).Path
} elseif ($env:TRIPLE_VIRAL_APP) {
    $appPath = $env:TRIPLE_VIRAL_APP
} elseif (Test-Path -LiteralPath (Join-Path $PSScriptRoot "runtime/app")) {
    $appPath = Join-Path $PSScriptRoot "runtime/app"
} else {
    $appPath = Join-Path $PSScriptRoot "../../../trippleviral/app"
}
if (-not (Test-Path -LiteralPath (Join-Path $appPath "triple_bot_app/viral_motion_clip.py"))) {
    throw "Pass -TripleViralApp with the path of the Triple Viral merge-1.2 app folder."
}
$appPath = (Resolve-Path -LiteralPath $appPath).Path
Set-Content -LiteralPath "triple-viral-app.local.txt" -Value $appPath -Encoding utf8
if (-not (Test-Path -LiteralPath ".venv/Scripts/python.exe")) {
    $knownPython = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "Programs/Python/Python313/python.exe"
    if (Test-Path -LiteralPath $knownPython) {
        & $knownPython -m venv .venv
    } else {
        & py.exe -3.13 -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw "Install Python 3.13 and retry." }
}
& .venv/Scripts/python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Could not install dependencies." }
& .venv/Scripts/python.exe -c "from providers import estimate; print('Motion Toon:', estimate(60))"
if ($LASTEXITCODE -ne 0) { throw "Could not load Triple Viral Motion Toon." }
if ($StartWithWindows) {
    $shortcutPath = Join-Path ([Environment]::GetFolderPath("Startup")) "VDO ENG Post.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = (Resolve-Path -LiteralPath ".venv/Scripts/pythonw.exe").Path
    $shortcut.Arguments = '"' + (Join-Path $PSScriptRoot "start.py") + '"'
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Save()
}
Write-Output "VDO ENG Post is ready. Open VDO ENG Post.cmd."
