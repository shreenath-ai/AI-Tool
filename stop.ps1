param([switch]$QA, [switch]$Beta)
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$pidFile = Join-Path $projectRoot $(if ($QA) { 'runtime\qa\services.json' } elseif ($Beta) { 'runtime\beta\services.json' } else { 'runtime\services.json' })
if (-not (Test-Path -LiteralPath $pidFile)) { throw 'No project service record found.' }
$serviceIds = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
$allProcesses = @(Get-CimInstance Win32_Process)
if ($QA) {
    $entries = @($serviceIds | ForEach-Object { [pscustomobject]@{ Value = $_.pid } })
} else {
    $entries = @($serviceIds.PSObject.Properties)
}
foreach ($entry in $entries) {
    if (-not ($entry.Value -is [int] -or $entry.Value -is [long]) -or $entry.Value -le 0) { throw 'Invalid service PID record; stop refused.' }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($entry.Value)" -ErrorAction SilentlyContinue
    if ($proc) {
        $allowed = $proc.ExecutablePath -and ([IO.Path]::GetFullPath($proc.ExecutablePath)).StartsWith($projectRoot + '\', [StringComparison]::OrdinalIgnoreCase)
        $pythonLaunch = $proc.CommandLine -and $proc.CommandLine.Contains((Join-Path $projectRoot '.venv\Scripts\python.exe'))
        if (-not ($allowed -or $pythonLaunch)) { throw "Process $($entry.Value) no longer belongs to this project; stop refused." }
        # Windows venv launchers can have a separate Python child. Stop the
        # verified service's descendant tree as well, children before parent.
        $pendingIds = [System.Collections.Generic.List[int]]::new()
        $pendingIds.Add([int]$entry.Value)
        for ($i = 0; $i -lt $pendingIds.Count; $i++) {
            foreach ($child in $allProcesses | Where-Object { $_.ParentProcessId -eq $pendingIds[$i] }) {
                if (-not $pendingIds.Contains([int]$child.ProcessId)) { $pendingIds.Add([int]$child.ProcessId) }
            }
        }
        for ($i = $pendingIds.Count - 1; $i -ge 0; $i--) {
            Stop-Process -Id $pendingIds[$i] -ErrorAction SilentlyContinue
        }
    }
}
Write-Output 'Project services stopped.'
