$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path 'dist-pages/dashboard/index.html')) {
    & npm run build:pages
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
}
& node node_modules/vite/bin/vite.js preview --config vite.pages.config.ts --host 127.0.0.1 --port 3000 --strictPort
