# Copy the newest Writing Lab backup from the server to this PC, keeping copies for two days.
#   .\deploy\windows\pull-backup.ps1 -Server ubuntu@<server-ip>
# Backups contain student documents. Keep the folder on an encrypted drive (BitLocker).
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [string]$Folder = (Join-Path $HOME 'WritingLab-backups'),
    [int]$KeepDays = 2
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $Folder | Out-Null
$name = 'writinglab-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.tar.gz'
$remote = '~/.writinglab-backup.tar.gz'
ssh $Server "umask 077 && sudo bash /opt/writinglab/deploy/linux/export-backup.sh > $remote"
if ($LASTEXITCODE -ne 0) { throw 'The server could not export a backup.' }
try {
    scp "${Server}:$remote" (Join-Path $Folder $name)
    if ($LASTEXITCODE -ne 0) { throw 'Copying the backup failed.' }
} finally {
    ssh $Server "rm -f $remote" | Out-Null
}
# Match the server's own retention so deleted documents do not live on here.
Get-ChildItem -LiteralPath $Folder -Filter 'writinglab-*.tar.gz' |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) } |
    Remove-Item -Force
Write-Output "Saved $(Join-Path $Folder $name)"
