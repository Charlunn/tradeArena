param([Parameter(Mandatory=$true)][string]$Python312,[Parameter(Mandatory=$true)][string]$DataDirectory,[int]$Port=18778)
# Windows-only. Use fresh synthetic data or an explicitly compatible safe archive.
# User stopped current testing; run only when the next operator intentionally resumes.
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
Push-Location -LiteralPath $repoRoot
try { & $Python312 -B -X utf8 -m arena.server --host 127.0.0.1 --port $Port --home room --data-dir $DataDirectory }
finally { Pop-Location }
