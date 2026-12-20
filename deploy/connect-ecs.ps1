param([int]$LocalPort = 18080)
$ErrorActionPreference = 'Stop'
$keyFile = Join-Path $env:USERPROFILE '.ssh/nwupl_ecs_deploy'
$hostFile = Join-Path $env:USERPROFILE '.ssh/nwupl_ecs_known_hosts'
Write-Host "教学平台 http://127.0.0.1:$LocalPort/ （关闭此终端即可断开隧道）"
ssh -N -T -o ExitOnForwardFailure=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$hostFile" -o ServerAliveInterval=45 -i $keyFile -L "127.0.0.1:${LocalPort}:127.0.0.1:18080" admin@101.200.147.98
exit $LASTEXITCODE
