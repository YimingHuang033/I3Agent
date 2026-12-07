param(
    [string]$ExistingClone = "$HOME/Projects/I3Agent-Benchmarks",
    [string]$Destination = "$HOME/Projects/I3Agent-Operator"
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$git = "$HOME/Projects/tools/mingit/cmd/git.exe"
if (-not (Test-Path $git)) { $git = (Get-Command git -ErrorAction Stop).Source }
if (-not (Test-Path "$ExistingClone/.git")) { throw "Existing authenticated clone missing: $ExistingClone" }
$origin = & $git -C $ExistingClone remote get-url origin
if ($LASTEXITCODE) { throw 'Cannot read origin' }
$sshCommand = & $git -C $ExistingClone config --get core.sshCommand
if (Test-Path $Destination) { throw "Destination exists; inspect it instead of overwriting: $Destination" }
$cloneArgs = @()
if ($sshCommand) { $cloneArgs += @('-c', "core.sshCommand=$sshCommand") }
$cloneArgs += @('clone','--single-branch','--branch','slai-pc/smoke',$origin,$Destination)
& $git @cloneArgs
if ($LASTEXITCODE) { throw 'Clone failed' }
if ($sshCommand) { & $git -C $Destination config core.sshCommand $sshCommand }
foreach ($name in @('.venvs','LifeSim','VitaBench-2.0','MemPABench','Pi-Bench','vendor')) {
    $source = Join-Path $ExistingClone $name
    if (-not (Test-Path $source -PathType Container)) { throw "Resource missing: $source" }
    $item = Get-Item $source -Force
    $target = $item.FullName
    if ($item.LinkType -eq 'Junction' -and $item.Target) { $target = @($item.Target)[0] }
    New-Item -ItemType Junction -Path (Join-Path $Destination $name) -Target $target | Out-Null
}
New-Item -ItemType Directory -Force "$Destination/config/local" | Out-Null
if (Test-Path "$ExistingClone/config/local/judge.dpapi") {
    Copy-Item "$ExistingClone/config/local/judge.dpapi" "$Destination/config/local/judge.dpapi"
}
Write-Output "OPERATOR_CLONE=$Destination"
& $git -C $Destination log -1 --format='%h %s'
Write-Output 'Resources linked; no experiments or scheduled tasks were started.'
