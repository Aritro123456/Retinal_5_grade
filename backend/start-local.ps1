$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& "$PSScriptRoot/.venv-retizero/Scripts/python.exe" -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
