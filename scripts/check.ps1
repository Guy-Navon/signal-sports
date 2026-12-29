<#
.SYNOPSIS
  Runs the CI checks (.github/workflows/checks.yml) locally: backend tests and
  every frontend step, including the public-demo build and bundle guard. The
  requirements.lock drift check (uv pip compile) runs in CI only.
.PARAMETER Backend
  Run only the backend tests.
.PARAMETER Frontend
  Run only the frontend checks.
.PARAMETER Changed
  Run what the changes since origin/main can break, committed or not. Backend
  tests read docs/, deploy/ and frontend/nginx, and frontend tests read docs/,
  so only changes in backend/ or in the web app's own source narrow the run.
#>
param([switch]$Backend, [switch]$Frontend, [switch]$Changed)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
# Vitest loads itself twice ("failed to find the runner") when the working
# directory's drive letter is lowercase (c:\ from VS Code terminals).
if ($root -cmatch '^[a-z]:') { $root = $root.Substring(0, 1).ToUpper() + $root.Substring(1) }

if ($Changed) {
    $base = git -C $root merge-base origin/main HEAD
    if ($LASTEXITCODE -ne 0) { throw 'No origin/main to compare with. Run git fetch, or check everything.' }
    $files = @(git -C $root diff --name-only --no-renames $base)
    if ($LASTEXITCODE -ne 0) { throw 'git could not list the changes.' }
    $files += @(git -C $root ls-files --others --exclude-standard)
    if ($LASTEXITCODE -ne 0) { throw 'git could not list the new files.' }
    $files = @($files | Where-Object { $_ })
    if ($files.Count -eq 0) { Write-Host 'Nothing changed since origin/main.'; exit 0 }
    # Anything else, and data that the other half's drift tests read, counts for both halves.
    $shared = @($files | Where-Object {
        $_ -notmatch '^(backend/|frontend/(src|public)/|frontend/package)' -or
        $_ -match '^(frontend/src/(data|engine)|backend/app/(seed|taxonomy)|backend/tests/fixtures)/' })
    if ($shared.Count -eq 0) {
        $Backend = @($files -match '^backend/').Count -gt 0
        $Frontend = @($files -match '^frontend/').Count -gt 0
    }
    Write-Host "$($files.Count) changed files. Backend: $($Backend -or $shared.Count -gt 0). Frontend: $($Frontend -or $shared.Count -gt 0)."
}
$runAll = -not ($Backend -or $Frontend)

function Invoke-Step($name, $dir, $block) {
    Write-Host "==> $name" -ForegroundColor Cyan
    Push-Location (Join-Path $root $dir)
    try {
        & $block
        if ($LASTEXITCODE -ne 0) { throw "$name failed (exit $LASTEXITCODE)" }
    } finally { Pop-Location }
}

if ($runAll -or $Backend) {
    Invoke-Step 'backend tests' 'backend' { & .venv\Scripts\python ..\scripts\test_backend.py }
}
if ($runAll -or $Frontend) {
    Invoke-Step 'frontend lint' 'frontend' { npm run lint }
    Invoke-Step 'frontend typecheck' 'frontend' { npm run typecheck }
    Invoke-Step 'frontend tests' 'frontend' { npm run test }
    Invoke-Step 'frontend build' 'frontend' { npm run build }
    Invoke-Step 'demo build' 'frontend' { npm run build:demo }
    Invoke-Step 'demo bundle guard' 'frontend' { npm run check:demo-bundle }
}
Write-Host 'All checks passed.' -ForegroundColor Green
