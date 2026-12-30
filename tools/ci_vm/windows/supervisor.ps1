# Keep the runner distro up, renew its lease while nobody uses the computer, and keep the computer awake while there is work.
# It never forces sleep and never wakes the computer. A lease that is not renewed lapses by itself.
param([string]$Settings = (Join-Path $env:ProgramData 'ci-vm\settings.json'))
$ErrorActionPreference = 'Continue'
$set = Get-Content -LiteralPath $Settings -Raw -ErrorAction Stop | ConvertFrom-Json

Add-Type -Namespace CiVm -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);'
$continuous = [uint32]2147483648                   # ES_CONTINUOUS
$required = [uint32]2147483649                     # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

$presence = Join-Path $env:ProgramData 'ci-vm\presence'
$ciVm = @('-d', $set.distro, '-u', 'root', '--exec', '/usr/bin/python3', "$($set.checkout)/tools/ci_vm/ci_vm.py", '--config', $set.config)
$keep = Start-Process -FilePath 'wsl.exe' -ArgumentList @('-d', $set.distro, '--exec', 'sleep', 'infinity') -WindowStyle Hidden -PassThru -ErrorAction Stop
try {
    $asked = [datetime]::MinValue
    $demand = $null
    while (-not $keep.HasExited) {
        $newest = Get-ChildItem -LiteralPath $presence -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
        $present = [bool]($newest -and $newest.LastWriteTimeUtc -gt [datetime]::UtcNow.AddMinutes(-$set.presentMinutes))
        $minutes = if ($present) { 0 } else { 3 }
        & wsl.exe @ciVm lease --minutes $minutes | Out-Null
        if ($asked -lt [datetime]::UtcNow.AddMinutes(-$set.demandMinutes)) {
            $asked = [datetime]::UtcNow
            $demand = $null
            $said = & wsl.exe @ciVm demand
            if ($LASTEXITCODE -eq 0) { try { $demand = $said | ConvertFrom-Json } catch { } }
        }
        $work = $demand -and ($demand.busy -gt 0 -or (-not $present -and $demand.waiting -gt 0))
        $state = if ($work) { $required } else { $continuous }
        [CiVm.Power]::SetThreadExecutionState($state) | Out-Null
        Start-Sleep -Seconds 30
    }
} finally {
    [CiVm.Power]::SetThreadExecutionState($continuous) | Out-Null
    if (-not $keep.HasExited) { $keep.Kill() }
}
