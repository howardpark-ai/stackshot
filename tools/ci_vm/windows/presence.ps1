# In each signed-in session: while someone uses the computer, keep a file's time current. It records a time and nothing else.
param([string]$Settings = (Join-Path $env:ProgramData 'ci-vm\settings.json'))
$ErrorActionPreference = 'Stop'
$set = Get-Content -LiteralPath $Settings -Raw | ConvertFrom-Json

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CiVmIdle {
    [StructLayout(LayoutKind.Sequential)]
    struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
    [DllImport("user32.dll")]
    static extern bool GetLastInputInfo(ref LASTINPUTINFO info);
    public static double Seconds() {
        LASTINPUTINFO info = new LASTINPUTINFO();
        info.cbSize = (uint)Marshal.SizeOf(info);
        if (!GetLastInputInfo(ref info)) return -1;
        return unchecked((uint)Environment.TickCount - info.dwTime) / 1000.0;
    }
}
'@

$file = Join-Path $env:ProgramData ('ci-vm\presence\' + [System.Diagnostics.Process]::GetCurrentProcess().SessionId)
while ($true) {
    $idle = [CiVmIdle]::Seconds()
    if ($idle -ge 0 -and $idle -lt 60 * $set.presentMinutes) {
        try { [System.IO.File]::WriteAllBytes($file, [byte[]]@()) } catch { }
    }
    Start-Sleep -Seconds 15
}
