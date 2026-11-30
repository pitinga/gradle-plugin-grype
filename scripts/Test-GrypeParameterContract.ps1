param(
    [Parameter(Mandatory=$true)][string]$Executable,
    [Parameter(Mandatory=$true)][string]$SourceFile
)
$ErrorActionPreference = 'Stop'
# Keep nonzero native exit codes available for the negative-control probe.
$PSNativeCommandUseErrorActionPreference = $false
$commands = @(
    '', 'config', 'config locations', 'db', 'db check', 'db delete',
    'db diff', 'db import', 'db list', 'db providers', 'db search',
    'db search vuln', 'db status', 'db update', 'explain', 'version',
    'completion', 'help'
)
$actual = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
foreach ($command in $commands) {
    [string[]]$tokens = @()
    if ($command) { $tokens = $command.Split(' ') }
    $help = (& $Executable @tokens --help 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) { throw "Help failed for grype $command : $help" }
    # Accept either --flag or -x, --flag, including ANSI formatting and = defaults.
    $help = $help -replace '\x1b\[[0-?]*[ -/]*[@-~]', ''
    $flags = @()
    foreach ($line in ($help -split '\r?\n')) {
        if ($line -match '^\s*(?:-[A-Za-z0-9],\s*)?--([a-z][a-z0-9-]*)(?:\s|=|$)') {
            $flag = $Matches[1]
            $flags += $flag
            [void]$actual.Add($flag)
        }
    }
    Write-Host "grype $command --help : $($flags -join ', ')"
}
# Some command-local flags may be absent from rendered help. Verify them with
# actual parser invocations, not an unconditional allowlist. First prove that
# this command rejects a nonexistent option even in the presence of --help.
$probes = @(
    @{ Command = @('config'); Flag = 'load'; Value = 'false' },
    @{ Command = @('config','locations'); Flag = 'all'; Value = 'true' },
    @{ Command = @('explain'); Flag = 'id'; Value = 'CVE-2021-44228' }
)
foreach ($probe in $probes) {
    [string[]]$tokens = $probe.Command
    $invalid = (& $Executable @tokens --grype-contract-invalid-option=1 --help 2>&1 | Out-String)
    if ($LASTEXITCODE -eq 0 -or $invalid -notmatch 'unknown flag|unknown option|unrecognized option') {
        throw "Native parser negative control failed for grype $($tokens -join ' '): $invalid"
    }
    $option = '--' + $probe.Flag + '=' + $probe.Value
    $positive = (& $Executable @tokens $option --help 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) {
        throw "Native parser rejected grype $($tokens -join ' ') $option : $positive"
    }
    [void]$actual.Add($probe.Flag)
    Write-Host "Native parser accepted grype $($tokens -join ' ') $option"
}
$source = Get-Content $SourceFile -Raw
if ($source -notmatch '(?m)DOCUMENTED = \[([^\]]+)\]') { throw 'Cannot find documented flag inventory' }
$inventory = @([regex]::Matches($Matches[1], "'([a-z][a-z0-9-]*)'") | ForEach-Object { $_.Groups[1].Value })
$missing = @($inventory | Where-Object { -not $actual.Contains($_) })
$unexpected = @($actual | Where-Object { $_ -notin $inventory })
Write-Host "Native unique flags: $($actual.Count); plugin documented flags: $($inventory.Count)"
Write-Host "Native flags: $(@($actual | Sort-Object) -join ', ')"
if ($missing.Count -or $unexpected.Count) { throw "CLI contract drift. Missing in native CLI: $($missing -join ', '); missing in plugin inventory: $($unexpected -join ', ')" }
Write-Host 'Native flag inventory matches.'
