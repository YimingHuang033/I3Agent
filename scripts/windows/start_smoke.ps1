param(
    [Parameter(Mandatory=$true)][ValidateSet('pi','vita','mempa','lifesim')][string]$Benchmark,
    [Parameter(Mandatory=$true)][ValidateSet('native','stateforge','voi','revoir','ours','stitch_official')][string]$Method,
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z0-9_-]+$')][string]$Prefix,
    [ValidateSet('slai-pc','slai-pc-nothinking')][string]$ModelProfile = 'slai-pc',
    [ValidateSet('smoke','smoke2')][string]$Experiment = 'smoke'
)
$ErrorActionPreference = 'Stop'
if ($Experiment -eq 'smoke2' -and $Method -eq 'ours') { throw 'ours is outside the current baseline-only smoke2 scope.' }
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path (Split-Path $PSScriptRoot)
Set-Location $root
if (-not (Test-Path config/local/judge.dpapi)) { throw 'Create local user-bound judge.dpapi first; see AGENT.md and AGENT/smoke-test2.md' }
if ($Benchmark -in @('pi','mempa')) { throw 'Use the Linux environment after its P0 checks; this launcher is Windows-only for LifeSim/Vita.' }
$active = @(Get-ScheduledTask -TaskName 'I3Agent*' -ErrorAction SilentlyContinue | Where-Object {$_.State -in @('Running','Queued')})
if ($active.Count -ge 4) { throw 'Four I3Agent tasks are already running; wait for a free slot.' }
$name = "I3Agent-Ops-$Prefix-$Benchmark-$Method"
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw "Task exists; use a new prefix: $name" }
$argsLine = "-NoProfile -ExecutionPolicy Bypass -File `"$root/scripts/windows/slai_smoke.ps1`" -Benchmark $Benchmark -Methods $Method -Prefix $Prefix -ModelProfile $ModelProfile -Experiment $Experiment"
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argsLine -WorkingDirectory $root
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Days 7) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $name -Action $action -Principal $principal -Settings $settings | Out-Null
Start-ScheduledTask -TaskName $name
Write-Output "STARTED=$name"
