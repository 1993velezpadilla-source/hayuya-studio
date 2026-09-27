param(
  [string]$ChromePath = "",
  [int]$Port = 9222
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

if (-not $ChromePath) {
  $candidates = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "$env:ProgramFiles(x86)\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
  )
  $ChromePath = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not $ChromePath -or -not (Test-Path $ChromePath)) {
  throw "Chrome/Edge not found. Pass -ChromePath with the browser executable."
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  throw "Node.js 20+ is required. Install Node.js first."
}

if (-not (Test-Path "node_modules")) {
  Write-Host "Installing inspector dependencies..."
  npm install
}

$profile = Join-Path $env:TEMP "hayuya-tripo-debug"
$tripoUrl = "https://studio.tripo3d.ai/es"

Write-Host ""
Write-Host "Launching isolated browser for Hayuya Pipeline Inspector..."
Write-Host "1) Sign in to Tripo yourself in the opened browser."
Write-Host "2) Navigate to the Generate screen."
Write-Host "3) Return here and press ENTER to arm the recorder."
Write-Host ""

Start-Process -FilePath $ChromePath -ArgumentList @(
  "--remote-debugging-port=$Port",
  "--user-data-dir=$profile",
  $tripoUrl
)

Read-Host "Press ENTER after Tripo is open and signed in"

Write-Host ""
Write-Host "Inspector starting. When ready, use Tripo normally."
Write-Host "The Generate click is captured automatically."
Write-Host "Type 'stop' here when the 3D preview has completed."
Write-Host ""

npm start -- --port $Port
