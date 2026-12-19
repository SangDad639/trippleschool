param([string] $TripleViralApp, [switch] $StartWithWindows, [string] $CheckPython)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Test-MotionRuntime([string] $PythonPath) {
    # Use the same Python, Chrome locator and executable search paths as the running app.
    $probe = @'
import shutil, sys
from pathlib import Path
try:
    import start, chat_clip, faster_whisper
    from triple_bot_app.launcher import find_chrome
    from triple_publish_runtime.cdp_login import CdpLogin
    from triple_publish_runtime.cdp_publish import CdpPublish
    from triple_publish_runtime.youtube_hybrid import YouTubeHybridPublish
    from triple_publish_runtime.youtube_publish import YouTubePublish
    from triple_publish_runtime.tiktok_public import video_is_public
except (ImportError, OSError) as exc:
    print(f'Python dependency or runtime missing ({exc}). Run install.ps1 from the extracted program folder.')
    sys.exit(2)

missing = []
for tool in ('ffmpeg', 'ffprobe'):
    if not shutil.which(tool):
        missing.append(f'{tool}.exe missing. Install FFmpeg and add its bin folder to PATH.')
if not (shutil.which('codex.exe') or shutil.which('codex')):
    missing.append('Codex CLI missing. Install Codex CLI, add it to PATH and run codex login.')
if not find_chrome():
    missing.append('Google Chrome missing. Install Chrome for Windows and reopen the program.')
if not (shutil.which('yt-dlp', path=str(Path(sys.executable).parent)) or shutil.which('yt-dlp')):
    missing.append('yt-dlp.exe missing. Reinstall yt-dlp in this Python environment or add it to PATH.')
if missing:
    print(*missing, sep='\n')
    sys.exit(1)
'@
    & $PythonPath -X utf8 -c $probe
    if ($CheckPython -and $LASTEXITCODE -eq 2) { exit 2 }
    if ($LASTEXITCODE -ne 0) {
        throw "Runtime check failed. Fix the errors above, reopen the terminal and run VDO ENG Post.cmd again."
    }
}

if ($CheckPython) {
    Test-MotionRuntime $CheckPython
    return
}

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
    throw "Missing Motion Toon runtime. Extract the full ZIP, or pass -TripleViralApp with the path of the Triple Viral merge-1.2 app folder."
}
$appPath = (Resolve-Path -LiteralPath $appPath).Path
if ($TripleViralApp -or $env:TRIPLE_VIRAL_APP -or (Test-Path -LiteralPath "triple-viral-app.local.txt")) {
    Set-Content -LiteralPath "triple-viral-app.local.txt" -Value $appPath -Encoding utf8
}
if (-not (Test-Path -LiteralPath ".venv/Scripts/python.exe")) {
    $knownPython = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "Programs/Python/Python313/python.exe"
    if (Test-Path -LiteralPath $knownPython) {
        & $knownPython -m venv .venv
    } elseif (Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue) {
        & py.exe -3.13 -m venv .venv
    } else {
        throw "Python 3.13 missing. Install Python 3.13 for Windows with the py launcher and reopen VDO ENG Post.cmd."
    }
    if ($LASTEXITCODE -ne 0) { throw "Install Python 3.13 and retry." }
}
& .venv/Scripts/python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Could not install dependencies. Check internet access and run install.ps1 again." }
Test-MotionRuntime ".venv/Scripts/python.exe"
if ($StartWithWindows) {
    $shortcutPath = Join-Path ([Environment]::GetFolderPath("Startup")) "VDO ENG Post.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = (Resolve-Path -LiteralPath ".venv/Scripts/pythonw.exe").Path
    $shortcut.Arguments = '"' + (Join-Path $PSScriptRoot "launch.py") + '"'
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Save()
}
Write-Output "Auto Motion Post is ready. Open VDO ENG Post.cmd."
