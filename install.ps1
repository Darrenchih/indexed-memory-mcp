[CmdletBinding()]
param(
    [string]$DatabasePath = (Join-Path $env:LOCALAPPDATA 'indexed-memory\production\memory.sqlite3'),
    [string]$InstallDirectory = (Join-Path $env:LOCALAPPDATA 'Programs\indexed-memory-mcp'),
    [string]$SkillsDirectory = (Join-Path $env:USERPROFILE '.agents\skills')
)
$ErrorActionPreference = 'Stop'
$pythonExe = (Get-Command python -ErrorAction Stop).Source
$codexExe = (Get-Command codex -ErrorAction Stop).Source
$sqliteProbe = @'
import sqlite3,sys
assert sys.version_info >= (3,12)
c=sqlite3.connect(':memory:')
c.execute("CREATE VIRTUAL TABLE probe USING fts5(text, tokenize='trigram')")
c.close()
'@
$sqliteProbe | & $pythonExe -
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12+ with SQLite FTS5 trigram is required.' }
$InstallDirectory = [IO.Path]::GetFullPath($InstallDirectory)
$DatabasePath = [IO.Path]::GetFullPath($DatabasePath)
$skillTarget = Join-Path ([IO.Path]::GetFullPath($SkillsDirectory)) 'indexed-memory'
New-Item -ItemType Directory -Force -Path $InstallDirectory, $skillTarget | Out-Null
foreach ($file in @('indexed_memory.py', 'memory_admin.py')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $InstallDirectory $file)
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'skills\indexed-memory\SKILL.md') -Destination (Join-Path $skillTarget 'SKILL.md')
& $codexExe mcp add indexed-memory -- $pythonExe (Join-Path $InstallDirectory 'indexed_memory.py') --db $DatabasePath
if ($LASTEXITCODE -ne 0) { throw 'Codex MCP registration failed.' }
& $pythonExe (Join-Path $InstallDirectory 'memory_admin.py') diagnose --db $DatabasePath
if ($LASTEXITCODE -ne 0) { throw 'Installation diagnostics failed.' }
Write-Output "Installed at $InstallDirectory. Database: $DatabasePath. Existing data is retained. Start a new Codex conversation."
