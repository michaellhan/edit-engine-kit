# One-command setup for the edit-engine kit on Windows 10/11 (64-bit). Run it from the kit folder:
#
#     powershell -ExecutionPolicy Bypass -File setup.ps1            # first install, and after any change
#     powershell -ExecutionPolicy Bypass -File setup.ps1 -Update    # get Michael's latest engine first (git pull)
#
# Safe to re-run: it skips whatever has not changed (pip only when pyproject.toml or constraints.txt changed, npm
# only when remotion/package-lock.json changed). -SkipVoice leaves out demucs (voice isolation, ~1 GB of torch).
# Tools come from winget (Python 3.12, FFmpeg, Node.js LTS, yt-dlp, Deno for YouTube downloads).
param([switch]$Update, [switch]$SkipVoice)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location -LiteralPath $PSScriptRoot

function Say($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Die($msg) { Write-Host "`nSetup stopped: $msg" -ForegroundColor Red; exit 1 }
function Run {  # a native command; stop when it fails (no named parameters: pip's -e must pass through)
  $exe, $rest = $args
  & $exe @rest
  if ($LASTEXITCODE -ne 0) { Die "$($args -join ' ') failed (exit $LASTEXITCODE)" }
}
function Refresh-Path {  # pick up what winget just installed without opening a new terminal
  # each folder once: cmd.exe (npm's install scripts) stops finding programs when PATH passes ~8 KB
  $seen = @{}; $parts = @()
  $all = @([Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User"), $env:Path) -join ";"
  foreach ($d in $all.Split(";")) {
    $k = $d.Trim().TrimEnd("\").ToLowerInvariant()
    if ($k -and -not $seen.ContainsKey($k)) { $seen[$k] = 1; $parts += $d.Trim() }
  }
  $env:Path = $parts -join ";"
}
function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Hash([string[]]$files) {
  $text = ($files | ForEach-Object { Get-Content -Raw -LiteralPath $_ }) -join "`n"
  $sha = [Security.Cryptography.SHA256]::Create()
  ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text)) | ForEach-Object { $_.ToString("x2") }) -join "" |
    ForEach-Object { $_.Substring(0, 16) }
}

if (-not [Environment]::Is64BitOperatingSystem) { Die "this kit needs 64-bit Windows." }
if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") {
  Write-Host "Windows on ARM: some packages (faster-whisper) may not install. An x64 PC is the tested setup." -ForegroundColor Yellow
}

if ($Update) {
  Say "Getting the latest engine (git pull)"
  Run git pull --rebase --autostash
}

# ---- command-line tools (winget) ----
Refresh-Path
function Find-Python {
  if (Has py) {
    $p = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() }
  }
  foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe")) {
    if (Test-Path -LiteralPath $c) { return $c }
  }
  return $null
}
$need = @()
if (-not (Find-Python)) { $need += "Python.Python.3.12" }
if (-not (Has ffmpeg))  { $need += "Gyan.FFmpeg" }
if (-not (Has node))    { $need += "OpenJS.NodeJS.LTS" }
if (-not (Has yt-dlp))  { $need += "yt-dlp.yt-dlp" }
if (-not (Has deno))    { $need += "DenoLand.Deno" }  # yt-dlp needs a JavaScript runtime for YouTube
if ($need.Count -gt 0) {
  if (-not (Has winget)) {
    Die "winget is missing. Install 'App Installer' from the Microsoft Store, then run this again. (Needed: $($need -join ', '))"
  }
  foreach ($id in $need) {
    Say "winget install $id"
    & winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) {  # -1978335189 = already installed
      Die "winget could not install $id (exit $LASTEXITCODE)"
    }
  }
  Refresh-Path
}
$PY = Find-Python
if (-not $PY) { Die "Python 3.12 is not on this machine yet. Open a new terminal and run setup again." }
foreach ($t in @("ffmpeg", "ffprobe", "node", "yt-dlp")) {
  if (-not (Has $t)) { Die "$t is installed but not on PATH yet. Open a new terminal and run setup again." }
}
$nodeMajor = [int]((& node -p "process.versions.node.split('.')[0]").Trim())
if ($nodeMajor -lt 20) { Die "Node $nodeMajor is too old for Remotion (need 20+): winget upgrade OpenJS.NodeJS.LTS" }

# Python reads the engine's UTF-8 files (accented names in the song catalog) correctly only in UTF-8 mode
if ([Environment]::GetEnvironmentVariable("PYTHONUTF8", "User") -ne "1") {
  [Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "User")
  Write-Host "Set PYTHONUTF8=1 for your user (open a new terminal after setup so every program sees it)."
}
$env:PYTHONUTF8 = "1"
& git config core.longpaths true 2>$null

# ---- Python venv + packages ----
if (-not (Test-Path .venv\Scripts\python.exe)) {
  Say "Creating the Python venv (.venv)"
  Run $PY -m venv .venv
}
# .venv\bin -> .venv\Scripts (a junction, no admin needed), so the commands in README / CLAUDE.md work unchanged
if (-not (Test-Path .venv\bin)) {
  New-Item -ItemType Junction -Path .venv\bin -Target (Resolve-Path .venv\Scripts).Path | Out-Null
}
$extras = if ($SkipVoice -or $env:SKIP_VOICE -eq "1") { "dev,whisper" } else { "dev,whisper,voice" }
$stamp = "$(Hash @('pyproject.toml', 'constraints.txt')) $extras"
$stampFile = ".venv\.kit-installed"
if (-not (Test-Path $stampFile) -or (Get-Content -Raw $stampFile).Trim() -ne $stamp) {
  Say "Installing Python packages ($extras); the first time takes several minutes"
  Run .venv\Scripts\python.exe -m pip install -q --upgrade pip
  Run .venv\Scripts\python.exe -m pip install -q -e ".[$extras]" -c constraints.txt
  Set-Content -NoNewline -Path $stampFile -Value $stamp
} else {
  Write-Host "Python packages: up to date"
}

# ---- Remotion (the renderer) ----
$lock = Hash @("remotion\package-lock.json")
$lockFile = "remotion\node_modules\.kit-lock"
if (-not (Test-Path $lockFile) -or (Get-Content -Raw $lockFile).Trim() -ne $lock) {
  Say "Installing Remotion (npm ci)"
  Push-Location remotion
  try { Run npm.cmd ci --no-fund --no-audit } finally { Pop-Location }
  Set-Content -NoNewline -Path $lockFile -Value $lock
} else {
  Write-Host "Remotion: up to date"
}

# ---- .env: your own settings (git-ignored) ----
if (-not (Test-Path .env)) {
  Copy-Item .env.example .env
  Say "Created .env from .env.example"
}
if (-not (Select-String -Path .env -Pattern '^GEMINI_API_KEY=..' -Quiet)) {
  Write-Host ""
  Write-Host "Next: put your Gemini API key in .env (GEMINI_API_KEY=...). Get one at https://aistudio.google.com/apikey"
  Write-Host "Without a key, edits still render, with simpler offline choices."
}

Say "Setup done. Check it works with:  .venv\Scripts\edit-engine demo   (renders output\demo-corporate_dystopia.mp4)"
