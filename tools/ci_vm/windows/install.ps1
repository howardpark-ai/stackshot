#Requires -RunAsAdministrator
# Install the two tasks of a Windows CI runner host: the supervisor, and the recorder of when someone last used the computer.
# Run from this folder, elevated:  .\install.ps1 -Settings .\settings.json     docs/ci-runner-vms.md is the page.
param([Parameter(Mandatory = $true)][string]$Settings)
$ErrorActionPreference = 'Stop'

$set = Get-Content -LiteralPath $Settings -Raw | ConvertFrom-Json
foreach ($name in 'distro', 'checkout', 'config', 'account', 'presentMinutes', 'demandMinutes') {
    if (-not $set.$name) { throw "settings: $name is not set" }
}
foreach ($name in 'distro', 'checkout', 'config') {
    if ($set.$name -notmatch '\A[A-Za-z0-9._/-]+\z') { throw "settings: $name has a character that is not allowed" }
}

$sidType = [System.Security.Principal.SecurityIdentifier]
$admins = New-Object System.Security.Principal.SecurityIdentifier 'S-1-5-32-544'
$system = New-Object System.Security.Principal.SecurityIdentifier 'S-1-5-18'
$users = New-Object System.Security.Principal.SecurityIdentifier 'S-1-5-32-545'

# Owner Administrators, nothing inherited, and no access entry but these three: whatever else an existing folder carried is removed,
# in one write, so that there is no moment with a looser list.
function Set-Locked([string]$Path, [string]$UsersRight = 'ReadAndExecute') {
    $acl = Get-Acl -LiteralPath $Path
    $acl.SetOwner($admins)
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($rule in @($acl.GetAccessRules($true, $false, $sidType))) { $acl.PurgeAccessRules($rule.IdentityReference) }
    foreach ($grant in @(@($admins, 'FullControl'), @($system, 'FullControl'), @($users, $UsersRight))) {
        $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($grant[0], $grant[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Test-Link([string]$Path) {
    [bool]((Get-Item -LiteralPath $Path -Force).Attributes -band [System.IO.FileAttributes]::ReparsePoint)
}

# rmdir removes a link without following it
function Remove-Tree([string]$Path) {
    & cmd.exe /d /c rmdir /s /q "$Path"
    if ($LASTEXITCODE -ne 0 -or (Test-Path -LiteralPath $Path)) { throw "could not remove $Path" }
}

function New-Presence([string]$Path) {
    New-Item -ItemType Directory -Path $Path | Out-Null
    Set-Locked $Path 'Modify'
}

$root = Join-Path $env:ProgramData 'ci-vm'
$presence = Join-Path $root 'presence'
if (Test-Path -LiteralPath $root) {
    # Any user may create a folder in ProgramData, and as its owner give themselves rights again: such a folder is not used.
    if (Test-Link $root) { throw "$root is a link" }
    if ((Get-Acl -LiteralPath $root).GetOwner($sidType).Value -ne $admins.Value) { throw "$root is not owned by Administrators" }
    Set-Locked $root
    # Users may write inside presence, so it is made anew rather than repaired; nobody but an administrator can create it in $root.
    if (Test-Path -LiteralPath $presence) {
        if (Test-Link $presence) { throw "$presence is a link" }
        Remove-Tree $presence
    }
    New-Presence $presence
} else {
    # made where ordinary users cannot write, locked, then moved into place; the move fails if the target has appeared meanwhile
    $made = Join-Path $env:ProgramFiles ('ci-vm-' + [guid]::NewGuid().ToString('N'))
    try {
        New-Item -ItemType Directory -Path $made | Out-Null
        Set-Locked $made
        New-Presence (Join-Path $made 'presence')
        [System.IO.Directory]::Move($made, $root)
    } finally {
        if (Test-Path -LiteralPath $made) { Remove-Tree $made }
    }
}

# a file already there keeps its own access entries when copied over, so each is deleted and made again
$copies = @{ 'supervisor.ps1' = (Join-Path $PSScriptRoot 'supervisor.ps1'); 'presence.ps1' = (Join-Path $PSScriptRoot 'presence.ps1'); 'settings.json' = $Settings }
foreach ($name in $copies.Keys) {
    $to = Join-Path $root $name
    if (Test-Path -LiteralPath $to) { Remove-Item -LiteralPath $to -Force }
    Copy-Item -LiteralPath $copies[$name] -Destination $to
    $acl = Get-Acl -LiteralPath $to
    $acl.SetOwner($admins)
    Set-Acl -LiteralPath $to -AclObject $acl
}

if ($set.standbyMinutes) {
    & powercfg.exe /change standby-timeout-ac ([int]$set.standbyMinutes)
    if ($LASTEXITCODE -ne 0) { throw 'powercfg failed' }
}

function New-Run([string]$Script) {
    $shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $argument = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$root\$Script`" -Settings `"$root\settings.json`""
    New-ScheduledTaskAction -Execute $shell -Argument $argument
}

Register-ScheduledTask -Force -TaskName 'ci-vm supervisor' -Action (New-Run 'supervisor.ps1') `
    -Principal (New-ScheduledTaskPrincipal -UserId $set.account -LogonType S4U -RunLevel Limited) `
    -Trigger @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5))) `
    -Settings (New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)) | Out-Null

Register-ScheduledTask -Force -TaskName 'ci-vm presence' -Action (New-Run 'presence.ps1') `
    -Principal (New-ScheduledTaskPrincipal -GroupId $users.Value) `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn) `
    -Settings (New-ScheduledTaskSettingsSet -MultipleInstances Parallel -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries) | Out-Null
