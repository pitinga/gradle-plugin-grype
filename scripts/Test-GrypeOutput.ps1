param([string]$Fixture = 'smoke')
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
function Invoke-Scan([string[]]$Flags, [bool]$MustFail) {
    $result = (& gradle -p $Fixture grype '-Pgrype.target=dir:.' @Flags --console=plain --no-daemon 2>&1 | Out-String)
    $code = $LASTEXITCODE
    Write-Host $result
    if ($MustFail) {
        if ($code -eq 0 -or $result -notmatch 'Grype vulnerability threshold exceeded \(exit code 2\)') {
            throw 'Expected policy failure with native exit code 2'
        }
    } elseif ($code -ne 0) { throw "Scan failed: $code" }
    if ($result.Contains([string][char]27)) { throw 'Unexpected ANSI escape in plain console' }
    return $result
}
# A failing scan must display the full table before its diagnostic, and keep the JSON.
# Exercise the same Groovy list syntax used by Eclipse. Avoid JSON command-line
# quoting differences between gradle.bat and Unix launchers.
$buildFile = Join-Path $Fixture 'build.gradle'
$originalBuild = [System.IO.File]::ReadAllBytes((Resolve-Path $buildFile).Path)
try {
    Add-Content -Path $buildFile -Value "grype { output = ['table', 'json=build/reports/multi.json', 'sarif=build/reports/multi.sarif'] }"
    $multi = Invoke-Scan @('-Pgrype.failOn=high') $true
} finally {
    [System.IO.File]::WriteAllBytes((Resolve-Path $buildFile).Path, $originalBuild)
}
$header = $multi.IndexOf('INSTALLED')
$row = $multi.IndexOf('lodash', [Math]::Max(0,$header))
$errorIndex = $multi.IndexOf('discovered vulnerabilities at or above the severity threshold')
if ($header -lt 0 -or $row -le $header -or $errorIndex -le $row) { throw 'Table and diagnostics out of order' }
if ($multi -notmatch 'Report saved: .*multi\.json' -or $multi -notmatch 'Report saved: .*multi\.sarif') { throw 'Missing report confirmation' }
$report = Get-Content (Join-Path $Fixture 'build/reports/multi.json') -Raw | ConvertFrom-Json
if (-not ($report.matches | Where-Object { $_.artifact.name -eq 'lodash' })) { throw 'Native multi-output JSON lost expected match' }
$sarif = Get-Content (Join-Path $Fixture 'build/reports/multi.sarif') -Raw | ConvertFrom-Json
if ($sarif.version -ne '2.1.0' -or -not $sarif.runs) { throw 'Invalid SARIF report structure' }
$expectedIds = @($report.matches | Where-Object { $_.artifact.name -eq 'lodash' } | ForEach-Object { "$($_.vulnerability.id)-$($_.artifact.name)" })
$sarifIds = @($sarif.runs | ForEach-Object { $_.results } | ForEach-Object { $_.ruleId })
if (-not ($expectedIds | Where-Object { $_ -in $sarifIds })) { throw 'SARIF does not retain the expected vulnerability' }
$json = Invoke-Scan @('-Pgrype.output=json') $false
if ($json -notmatch '(?m)^\s+"matches"\s*:') { throw 'Expected indented console JSON' }
# Single --file destination must not duplicate the report on stdout.
$single = Invoke-Scan @('-Pgrype.output=json','-Pgrype.file=build/reports/single.json','-Pgrype.failOn=high') $true
if ($single -notmatch 'Report saved: .*single\.json' -or $single -match '(?m)^\s*(?:\{\s*)?"matches"\s*:') { throw 'Single file destination not respected' }
$report = Get-Content (Join-Path $Fixture 'build/reports/single.json') -Raw | ConvertFrom-Json
if (-not ($report.matches | Where-Object { $_.artifact.name -eq 'lodash' })) { throw 'Single output JSON lost expected match' }

# Expected failed Gradle invocations must not leak their exit code to CI.
# Any failed assertion above throws and terminates the script before this point.
Write-Host 'All output lab assertions passed.'
exit 0
