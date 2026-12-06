param(
    [string]$TargetHost = "admin@malina",
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

if (-not $SkipBuild) {
    Write-Host "==> Building frontend..." -ForegroundColor Cyan
    Push-Location (Join-Path $Root "frontend")
    try {
        npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
    } finally {
        Pop-Location
    }
}

$parts = $TargetHost.Split("@", 2)
$RemoteUser = if ($parts.Length -eq 2) { $parts[0] } else { $env:USERNAME }
$HostAlias = if ($parts.Length -eq 2) { $parts[1] } else { $parts[0] }

Write-Host "==> Resolving $HostAlias..." -ForegroundColor Cyan
$ResolvedIp = (ssh -o ConnectTimeout=10 $TargetHost "hostname -I | awk '{print `$1}'" 2>$null | Select-Object -First 1).Trim()
if (-not $ResolvedIp) {
    $ResolvedIp = $HostAlias
}
$SshTarget = "${RemoteUser}@${ResolvedIp}"
$SshOpts = @("-o", "ConnectTimeout=10", "-o", "HostKeyAlias=$HostAlias")
Write-Host "    Using $SshTarget (HostKeyAlias=$HostAlias)" -ForegroundColor DarkGray

Write-Host "==> Preparing remote directories..." -ForegroundColor Cyan
& ssh @SshOpts $SshTarget "mkdir -p ~/jukebox/data ~/.config/systemd/user"
if ($LASTEXITCODE -ne 0) { throw "SSH directory preparation failed" }

Write-Host "==> Packing and uploading backend, frontend/dist, and systemd unit..." -ForegroundColor Cyan
$BundlePath = Join-Path $env:TEMP "jukebox-deploy.tar.gz"
Push-Location $Root
try {
    $tarItems = @("backend/app", "backend/requirements.txt", "frontend/dist", "systemd/jukebox.service")
    tar -czf $BundlePath @tarItems
    if ($LASTEXITCODE -ne 0) { throw "Archive creation failed" }
    & scp @SshOpts $BundlePath "${SshTarget}:~/jukebox-deploy.tar.gz"
    if ($LASTEXITCODE -ne 0) { throw "SCP transfer failed" }
} finally {
    Pop-Location
    if (Test-Path $BundlePath) { Remove-Item $BundlePath -Force }
}

Write-Host "==> Extracting, installing Python dependencies & restarting systemd service..." -ForegroundColor Cyan
$remoteSetup = @'
set -e
tar -xzf ~/jukebox-deploy.tar.gz -C ~/jukebox
rm -f ~/jukebox-deploy.tar.gz
sed -i 's/\r$//' ~/jukebox/systemd/jukebox.service ~/jukebox/backend/requirements.txt
if [ ! -d ~/jukebox/.venv ]; then
    python3 -m venv ~/jukebox/.venv
    ~/jukebox/.venv/bin/pip install --upgrade pip
fi
REQ_HASH=$(sha256sum ~/jukebox/backend/requirements.txt | awk '{print $1}')
OLD_HASH=$(cat ~/jukebox/.venv/.req_hash 2>/dev/null || true)
if [ "$REQ_HASH" != "$OLD_HASH" ]; then
    ~/jukebox/.venv/bin/pip install --prefer-binary -r ~/jukebox/backend/requirements.txt
    echo "$REQ_HASH" > ~/jukebox/.venv/.req_hash
fi
cp ~/jukebox/systemd/jukebox.service ~/.config/systemd/user/jukebox.service
systemctl --user daemon-reload
systemctl --user enable jukebox
systemctl --user restart jukebox
sleep 2
systemctl --user --no-pager status jukebox -n 15
'@

$remoteSetup | & ssh @SshOpts $SshTarget "tr -d '\r' | bash -s"
if ($LASTEXITCODE -ne 0) { throw "Remote setup/restart failed" }

Write-Host "==> Deploy finished! URL: http://${ResolvedIp}:8080" -ForegroundColor Green
