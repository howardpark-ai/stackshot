#Requires -RunAsAdministrator
# Remove the two tasks and their folder. Power settings stay as they are.
$ErrorActionPreference = 'Stop'

foreach ($task in 'ci-vm supervisor', 'ci-vm presence') {
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $task
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
    }
}

$root = Join-Path $env:ProgramData 'ci-vm'
if (Test-Path -LiteralPath $root) {
    # rmdir removes a link without following it: a user may have planted one under presence
    & cmd.exe /d /c rmdir /s /q "$root"
    if ($LASTEXITCODE -ne 0 -or (Test-Path -LiteralPath $root)) { throw "could not remove $root" }
}
