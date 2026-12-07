$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$runtimePath = Join-Path $projectRoot 'runtime'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Create the project virtual environment and install requirements first.' }
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
foreach ($port in @(8765,8081)) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw "Port $port is occupied. Stop existing project services before starting another instance." }
}
& $pythonPath -c "import sys; sys.path.insert(0,sys.argv[1]); from writinglab.config import prepare, DATA; import secrets; prepare(); p=DATA/'model.key'; p.write_text(secrets.token_urlsafe(32)) if not p.exists() else None" $projectRoot
if ($LASTEXITCODE -ne 0) { throw 'Could not initialise local configuration.' }
$model = Start-Process -FilePath (Join-Path $projectRoot 'tools\llama-server.exe') -ArgumentList @('-m', ('"' + (Join-Path $projectRoot 'models\qwen2.5-1.5b-instruct-q4_k_m.gguf') + '"'), '--host','127.0.0.1','--port','8081','-t','6','-c','4096','-ngl','0','--parallel','1','--api-key-file',('"'+(Join-Path $runtimePath 'model.key')+'"'),'--cors-origins','http://127.0.0.1:8765','--log-disable') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'model-out.log') -RedirectStandardError (Join-Path $runtimePath 'model-error.log')
$web = Start-Process -FilePath $pythonPath -ArgumentList @('-m','uvicorn','writinglab.main:app','--host','127.0.0.1','--port','8765','--no-access-log') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'web-out.log') -RedirectStandardError (Join-Path $runtimePath 'web-error.log')
$worker = Start-Process -FilePath $pythonPath -ArgumentList @('-m','writinglab.worker') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'worker-out.log') -RedirectStandardError (Join-Path $runtimePath 'worker-error.log')
@{model=$model.Id; web=$web.Id; worker=$worker.Id} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimePath 'services.json')
Write-Output 'Writing Lab started locally: http://127.0.0.1:8765'
Write-Output 'Create your owner account in the browser. No default password is installed.'
