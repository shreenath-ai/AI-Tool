<#
Runs Submitoo for the public from this PC, separate from the everyday app started by start.ps1.

  .\deploy\windows\start-beta.ps1                     prepare on this PC only (create the owner account, try it)
  .\deploy\windows\start-beta.ps1 -Online                  open a public Cloudflare quick tunnel (31 accounts: owner + 30)
  .\stop.ps1 -Beta                                    stop everything, including the public link

It keeps its own database and settings in runtime\beta, never loads the detector, and keeps web search off.
See deploy\windows\README.md.
#>
param([switch]$Online, [ValidateRange(1,500)][int]$MaxAccounts = 31, [ValidateRange(0,1000000)][int]$DailyWords = 5000)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$python = Join-Path $root '.venv\Scripts\python.exe'
$data = Join-Path $root 'runtime\beta'
$models = Join-Path $data 'models'
$record = Join-Path $data 'services.json'
$tunnelExe = Join-Path $root 'tools\cloudflared.exe'
# cloudflared 2026.12.2, windows-amd64, from github.com/cloudflare/cloudflared/releases
$tunnelSha = '6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264'

foreach ($port in 8765, 8081, 8082) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is in use. Stop the everyday app first (.\stop.ps1), or a running test (.\stop.ps1 -Beta)."
    }
}
New-Item -ItemType Directory -Path $models -Force | Out-Null
# The detector on this PC was trained on text we may only use for local research, so it must never be served.
# The test app looks for models here, where only the rewriter's description and the small model that finds papers are copied.
Copy-Item -LiteralPath (Join-Path $root 'models\rewriter.json') -Destination $models -Force
$meaning = Join-Path $root 'models\sentence-meaning'
if (Test-Path -LiteralPath $meaning) { Copy-Item -LiteralPath $meaning -Destination $models -Recurse -Force }
else { Write-Output 'Paper finder not installed (run scripts\setup_models.py sources); the similarity checker will not look for papers.' }
if (Test-Path -LiteralPath (Join-Path $models 'detector')) { throw "Remove $models\detector: the test must not serve a detector." }

$settings = @{
    WRITINGLAB_DATA = $data; WRITINGLAB_MODELS = $models; WRITINGLAB_SECURE_COOKIE = '1'
    WRITINGLAB_ALLOWED_HOSTS = '127.0.0.1,localhost'; WRITINGLAB_MAX_ACCOUNTS = "$MaxAccounts"
    WRITINGLAB_DAILY_WORDS = "$DailyWords"; TAVILY_API_KEY = $null
    WRITINGLAB_LLAMA_URL = $null; WRITINGLAB_GRAMMAR_URL = $null
}
$before = @{}
foreach ($name in $settings.Keys) { $before[$name] = [Environment]::GetEnvironmentVariable($name) }
$services = [ordered]@{}

function Start-Part($name, $file, $arguments, $folder = $root) {
    $part = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory $folder -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $data "$name-out.log") -RedirectStandardError (Join-Path $data "$name-error.log")
    $services[$name] = $part.Id
    $services | ConvertTo-Json | Set-Content -LiteralPath $record
}
function Wait-Page($url, $seconds) {
    $limit = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $limit) {
        try { if ((Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200) { return } } catch { }
        Start-Sleep -Seconds 1
    }
    throw "$url did not answer within $seconds seconds. See the logs in $data."
}
# HTTP status of a POST made with curl.exe, which can send any header.
function Get-PostStatus($url, $origin, $extra = @()) {
    & curl.exe -s -o NUL -w '%{http_code}' --max-time 20 -X POST -H "Origin: $origin" -H 'Content-Type: application/json' @extra -d '{}' $url
}

try {
    foreach ($name in $settings.Keys) { [Environment]::SetEnvironmentVariable($name, $settings[$name]) }
    & $python -c "import sys,secrets; sys.path.insert(0,sys.argv[1]); from writinglab import db; from writinglab.config import prepare,DATA; prepare(); db.init(); p=DATA/'model.key'; p.exists() or p.write_text(secrets.token_urlsafe(32))" $root
    if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the test data folder.' }

    if ($Online) {
        $problems = @()
        $accounts = [int](& $python -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('SELECT count(*) FROM users').fetchone()[0])" (Join-Path $data 'writinglab.sqlite3'))
        if ($accounts -lt 1) { $problems += 'Create the owner account first: run this script without -Online and open http://127.0.0.1:8765/sign-in.' }
        $notice = Get-Content -LiteralPath (Join-Path $root 'static\privacy.html') -Raw
        if ($notice -match '(?i)draft for review|local research build|\[(operator name|contact email|beta end date)\]') { $problems += 'static\privacy.html is still a draft. Add the operator and contact address.' }
        if (-not (Test-Path -LiteralPath (Join-Path $root 'models\languagetool\manifest.json'))) { $problems += 'The grammar checker is not installed.' }
        if (-not (Test-Path -LiteralPath $tunnelExe)) { $problems += 'tools\cloudflared.exe is missing (see deploy\windows\README.md).' }
        elseif ((Get-FileHash -LiteralPath $tunnelExe -Algorithm SHA256).Hash -ne $tunnelSha) { $problems += 'tools\cloudflared.exe is not the checked version.' }
        if ($problems) { throw ("Not ready to go online:`n - " + ($problems -join "`n - ")) }
    }

    Start-Part 'model' (Join-Path $root 'tools\llama-server.exe') @('-m', ('"' + (Join-Path $root 'models\qwen2.5-1.5b-instruct-q4_k_m.gguf') + '"'),
        '--host', '127.0.0.1', '--port', '8081', '-t', '6', '-c', '4096', '-ngl', '0', '--parallel', '1',
        '--api-key-file', ('"' + (Join-Path $data 'model.key') + '"'), '--cors-origins', 'http://127.0.0.1:8765', '--log-disable')
    $manifest = Join-Path $root 'models\languagetool\manifest.json'
    if (Test-Path -LiteralPath $manifest) {
        $lt = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
        $temp = Join-Path $data 'grammar-tmp'
        New-Item -ItemType Directory -Path $temp -Force | Out-Null
        Start-Part 'grammar' (Join-Path $root ('models\' + $lt.java)) @('-Xms256m', '-Xmx1g', '-XX:+UseSerialGC', '-XX:+ExitOnOutOfMemoryError',
            "`"-Djava.io.tmpdir=$temp`"", "`"-Djdk.net.unixdomain.tmpdir=$temp`"", '-cp', ('"' + (Join-Path $root ('models\' + $lt.server_jar)) + '"'),
            'org.languagetool.server.HTTPServer', '--config', ('"' + (Join-Path $root 'deploy\linux\languagetool.properties') + '"'), '--port', '8082') $data
    }

    $address = 'http://127.0.0.1:8765'
    if ($Online) {
        # The link's name is only known once the tunnel runs, and the app accepts only names it was given.
        Start-Part 'tunnel' $tunnelExe @('tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:8765')
        $log = Join-Path $data 'tunnel-error.log'
        $limit = (Get-Date).AddSeconds(60)
        $found = $null
        while (-not $found -and (Get-Date) -lt $limit) {
            Start-Sleep -Seconds 1
            $found = Select-String -LiteralPath $log -Pattern 'https://([a-z0-9-]+\.trycloudflare\.com)' -ErrorAction SilentlyContinue |
                Where-Object { $_.Matches[0].Groups[1].Value -ne 'api.trycloudflare.com' } | Select-Object -First 1
        }
        if (-not $found) { throw "Cloudflare gave no link within 60 seconds. See $log." }
        $hostName = $found.Matches[0].Groups[1].Value
        $address = "https://$hostName"
        $env:WRITINGLAB_ALLOWED_HOSTS = "$hostName,127.0.0.1,localhost"
    }
    Start-Part 'web' $python @('-m', 'uvicorn', 'writinglab.main:app', '--host', '127.0.0.1', '--port', '8765', '--no-access-log',
        '--proxy-headers', '--forwarded-allow-ips', '127.0.0.1')
    Start-Part 'worker' $python @('-m', 'writinglab.worker')
    Wait-Page 'http://127.0.0.1:8765/health' 60

    if ($Online) {
        Wait-Page "$address/health" 90
        $forged = @('-H', 'X-Forwarded-For: 127.0.0.1', '-H', 'X-Real-IP: 127.0.0.1', '-H', 'Forwarded: for=127.0.0.1')
        # 422 means the page accepted the visitor and only disliked the empty form, so use a complete one.
        $body = Join-Path $data 'check.json'
        '{"name":"remote-check","password":"' + [guid]::NewGuid().ToString() + '"}' | Set-Content -LiteralPath $body -Encoding ascii
        $setup = & curl.exe -s -o NUL -w '%{http_code}' --max-time 20 -X POST -H "Origin: $address" -H 'Content-Type: application/json' @forged --data-binary "@$body" "$address/api/setup"
        Remove-Item -LiteralPath $body
        if ($setup -ne '403') { throw "Safety check failed: owner setup answered $setup to an outside visitor (expected 403)." }
        $cross = Get-PostStatus "$address/api/login" 'https://evil.example'
        if ($cross -ne '403') { throw "Safety check failed: a request from another site answered $cross (expected 403)." }
        $plain = & curl.exe -s -o NUL -w '%{http_code}' --max-time 20 "http://$hostName/api/me"
        if ($plain -eq '200') { Write-Warning 'The link also answers over plain http. Share only the https:// address.' }
    }
} catch {
    Write-Output "Stopping: $($_.Exception.Message)"
    if ($services.Count) { & (Join-Path $root 'stop.ps1') -Beta }
    exit 1
} finally {
    foreach ($name in $before.Keys) { [Environment]::SetEnvironmentVariable($name, $before[$name]) }
}

Write-Output "Submitoo running: $address"
if ($Online) {
    Write-Output 'Anyone with this link can reach the sign-in page. It stops working when this PC sleeps, and changes on every start.'
} else {
    Write-Output 'Only this PC can open it. Create the owner account there first.'
}
Write-Output 'Stop it with: .\stop.ps1 -Beta'
