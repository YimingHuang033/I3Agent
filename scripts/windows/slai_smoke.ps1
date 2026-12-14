param(
    [Parameter(Mandatory=$true)][ValidateSet('pi','vita','mempa','lifesim')][string]$Benchmark,
    [string[]]$Methods = @('native','stateforge','voi','revoir','ours','stitch_official'),
    [string]$Prefix = (Get-Date -Format 'yyyyMMdd_HHmmss'),
    [string]$ModelProfile = 'slai-pc',
    [ValidateSet('smoke','smoke2')][string]$Experiment = 'smoke'
)
$ErrorActionPreference = 'Stop'
if ($Experiment -eq 'smoke2') {
    if (-not $PSBoundParameters.ContainsKey('Methods')) { $Methods = @('stateforge','voi','revoir','stitch_official') }
    if ($Methods -contains 'ours') { throw 'ours is outside the current baseline-only smoke2 scope.' }
}
Set-Location (Split-Path (Split-Path $PSScriptRoot))
$env:PYTHONUTF8 = '1'
if (-not $env:JUDGE_API_KEY) {
    $secure = Get-Content config/local/judge.dpapi | ConvertTo-SecureString
    $env:JUDGE_API_KEY = [Net.NetworkCredential]::new('', $secure).Password
}
$python = ".venvs/$Benchmark/Scripts/python.exe"
$logDir = "logs/dispatch/$Experiment/$Prefix/$Benchmark"
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$failed = 0
foreach ($method in $Methods) {
    $runId = "${Prefix}_${Benchmark}_${method}"
    $out = Join-Path $logDir "$method.out"
    $err = Join-Path $logDir "$method.err"
    $controller = if ($method -eq 'stitch_official') { '.venvs/lifesim/Scripts/python.exe' } else { $python }
    $proc = Start-Process -Wait -PassThru -FilePath $controller -WorkingDirectory (Get-Location).Path -ArgumentList @(
        'tools/run_one.py','--experiment',$Experiment,'--benchmark',$Benchmark,
        '--method',$method,'--model',$ModelProfile,'--run-id',$runId,'--execute'
    ) -RedirectStandardOutput $out -RedirectStandardError $err
    [PSCustomObject]@{run_id=$runId;exit_code=$proc.ExitCode;ended=(Get-Date).ToString('o')} |
        ConvertTo-Json -Compress | Add-Content (Join-Path $logDir 'completed.jsonl') -Encoding utf8
    if ($proc.ExitCode -ne 0) { $failed++ }
}
if ($failed) { exit 1 }
