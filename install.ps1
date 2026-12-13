# Install Hot Cross Words on Windows (current user, no admin needed).
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# Creates .venv in this folder with PyQt6, writes a `hot-cross-words` command into a
# per-user bin folder on PATH, adds a Start-menu shortcut with the Hot Cross Words icon,
# and installs claude-hot-cross-words-docker (the locked-down container Claude runs in)
# next to that command. Settings go to %APPDATA%\HotCrossWords, Claude's requests to
# %LOCALAPPDATA%\HotCrossWords, and puzzles to Documents\HotCrossWords by default.
#
# Claude's word and clue suggestions need Docker Desktop, which on Windows needs WSL2 (the Windows Subsystem
# for Linux, version 2). Docker Desktop's installer sets WSL2 up.
param([string]$BinDir = "")

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $BinDir) { $BinDir = Join-Path $env:LOCALAPPDATA 'Programs\HotCrossWords\bin' }

function Test-RealPython([string]$Exe) {
    if (-not $Exe -or -not (Test-Path -LiteralPath $Exe)) { return $false }
    if ($Exe -match '\\WindowsApps\\') { return $false }      # Microsoft Store stub
    try {
        $out = & $Exe -c 'import sys; print(sys.version_info >= (3, 10))' 2>$null
        return ($LASTEXITCODE -eq 0 -and "$out".Trim() -eq 'True')
    } catch { return $false }
}

function Find-Python {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($v in @('-3.13', '-3.12', '-3')) {
            try {
                $exe = (& $py.Source $v -c 'import sys; print(sys.executable)' 2>$null)
                if ($exe -and (Test-RealPython $exe.Trim())) { return $exe.Trim() }
            } catch { }
        }
    }
    $onPath = Get-Command python -ErrorAction SilentlyContinue
    if ($onPath -and (Test-RealPython $onPath.Source)) { return $onPath.Source }
    throw "No Python 3.10+ found. Install one, then run this again:`n    winget install --id Python.Python.3.13 -e --scope user"
}

$python = Find-Python
Write-Host "Python: $python"
$venv = Join-Path $AppDir '.venv'
$vpy = Join-Path $venv 'Scripts\python.exe'
$vpyw = Join-Path $venv 'Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $vpy)) {
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create $venv" }
}
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet PyQt6
if ($LASTEXITCODE -ne 0) { throw "pip install PyQt6 failed" }

# `hot-cross-words` command
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$shim = Join-Path $BinDir 'hot-cross-words.cmd'
Set-Content -LiteralPath $shim -Encoding ASCII -Value "@`"$vpy`" `"$AppDir\hot_cross_words.py`" %*"
Write-Host "Installed: $shim"
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $userPath) { $userPath = '' }
if (($userPath -split ';') -notcontains $BinDir) {
    [Environment]::SetEnvironmentVariable('Path', ($userPath.TrimEnd(';') + ';' + $BinDir).TrimStart(';'), 'User')
    Write-Host "Added $BinDir to your PATH (open a new terminal to use it)."
}

# claude-hot-cross-words-docker, the container Claude runs in (into the same bin folder)
& $vpy (Join-Path $AppDir 'claude-hot-cross-words-docker\claude-hot-cross-words-docker') --install
if ($LASTEXITCODE -ne 0) { throw "Installing claude-hot-cross-words-docker failed" }

# Start-menu shortcut (pythonw: no console window)
$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Hot Cross Words.lnk'
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($startMenu)
$lnk.TargetPath = $vpyw
$lnk.Arguments = "`"$AppDir\hot_cross_words.py`""
$lnk.WorkingDirectory = $AppDir
$lnk.IconLocation = (Join-Path $AppDir 'icons\hot-cross-words.ico')
$lnk.Description = "Make crossword puzzles with dictionary and Claude suggestions; save as JSON or PDF"
$lnk.Save()
Write-Host "Start menu: $startMenu"

# What Claude's suggestions still need
$wslOk = $false
try {
    $null = & wsl.exe --status 2>$null
    $wslOk = ($LASTEXITCODE -eq 0)
} catch { }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host ""
    Write-Host "Claude's suggestions need Docker Desktop, which is not installed yet:"
    Write-Host "    winget install --id Docker.DockerDesktop -e"
    Write-Host "  or https://docs.docker.com/desktop/setup/install/windows-install/"
    Write-Host "Docker Desktop needs WSL2; its installer sets it up (or run:  wsl --install  and restart)."
} elseif (-not $wslOk) {
    Write-Host ""
    Write-Host "Docker Desktop needs WSL2, which did not answer. Run:  wsl --install   (then restart)"
}
Write-Host ""
Write-Host "Done. Run it with:  hot-cross-words      (or from the Start menu)"
Write-Host "The first Claude suggestion builds Claude's container (one time, about 5 minutes)."
Write-Host "The dictionary and PDFs work without Docker."
