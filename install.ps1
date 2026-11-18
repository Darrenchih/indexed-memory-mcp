[CmdletBinding()]
param(
    [string]$DatabasePath = (Join-Path $env:LOCALAPPDATA 'indexed-memory\production\memory.sqlite3'),
    [string]$InstallDirectory = (Join-Path $env:LOCALAPPDATA 'Programs\indexed-memory-mcp'),
    [string]$SkillsDirectory = (Join-Path $env:USERPROFILE '.agents\skills'),
    [switch]$EnableRecoveryHooks,
    [string]$CodexHome = '',
    [string]$RecoveryStateDirectory = (Join-Path $env:LOCALAPPDATA 'indexed-memory\recovery')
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
foreach ($file in @('indexed_memory.py', 'memory_admin.py', 'memory_recovery.py')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $InstallDirectory $file)
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'skills\indexed-memory\SKILL.md') -Destination (Join-Path $skillTarget 'SKILL.md')
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDirectory 'scripts') | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'scripts\install_recovery.py') -Destination (Join-Path $InstallDirectory 'scripts\install_recovery.py')
$previousCodexProfile = $env:CODEX_HOME
try {
    if ($CodexHome) { $env:CODEX_HOME = [IO.Path]::GetFullPath($CodexHome) }
    & $codexExe mcp add indexed-memory -- $pythonExe (Join-Path $InstallDirectory 'indexed_memory.py') --db $DatabasePath
    if ($LASTEXITCODE -ne 0) { throw 'Codex MCP registration failed.' }
} finally {
    $env:CODEX_HOME = $previousCodexProfile
}
& $pythonExe (Join-Path $InstallDirectory 'memory_admin.py') diagnose --db $DatabasePath
if ($LASTEXITCODE -ne 0) { throw 'Installation diagnostics failed.' }
if ($EnableRecoveryHooks) {
    $recoveryArguments = @((Join-Path $InstallDirectory 'scripts\install_recovery.py'), '--install-dir', $InstallDirectory,
        '--skill', (Join-Path $skillTarget 'SKILL.md'), '--state-dir', ([IO.Path]::GetFullPath($RecoveryStateDirectory)))
    if ($CodexHome) { $recoveryArguments += @('--codex-home', ([IO.Path]::GetFullPath($CodexHome))) }
    & $pythonExe @recoveryArguments
    if ($LASTEXITCODE -ne 0) { throw 'Recovery hook installation failed; existing trust was not changed.' }
}
Write-Output "Installed at $InstallDirectory. Database: $DatabasePath. Existing data is retained. Start a new Codex conversation."
