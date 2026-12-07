# Install Canon Research on Windows. In PowerShell:
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/canon-research/canon/main/scripts/install.ps1 | iex"
# It installs uv (a small, self-contained Python installer) if needed, then the latest Canon release, adds a
# "Canon Research" shortcut to your Desktop, and starts the app. No admin rights needed.
$ErrorActionPreference = 'Stop'
$Repo = 'canon-research/canon'
Write-Host "`nInstalling Canon Research..." -ForegroundColor Cyan
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "Getting uv (Python installer)..."
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
$rel = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest"
$wheel = ($rel.assets | Where-Object { $_.name -like '*.whl' } | Select-Object -First 1).browser_download_url
if (-not $wheel) { throw "Could not find a Canon release to install. Check your internet connection." }
Write-Host "Installing the app (this can take a minute the first time)..."
uv tool install --force --python 3.12 "canon-research[llm] @ $wheel"
$canon = Join-Path $env:USERPROFILE '.local\bin\canon.exe'
$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Canon Research.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $canon; $s.Description = 'Canon Research'; $s.Save()
Write-Host "`nAdded 'Canon Research' to your Desktop. Double-click it to start Canon." -ForegroundColor Green
Write-Host "Starting Canon Research - it opens in your browser. Keep this window open while you use it."
& $canon
