param([Parameter(Mandatory)][string]$Destination)

$ErrorActionPreference = 'Stop'
if (-not [IO.Path]::IsPathFullyQualified($Destination)) {
    throw 'Destination must be the absolute path to the numeric directory.'
}
$output = Join-Path $Destination 'policy'
$cache = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../.cache/desktop-build/policy'))
$start = [Diagnostics.ProcessStartInfo]::new((Get-Command dotnet -CommandType Application).Source)
$start.UseShellExecute = $false
$start.WorkingDirectory = $PSScriptRoot
foreach ($key in 'DOTNET_CLI_HOME','NUGET_PACKAGES','NUGET_HTTP_CACHE_PATH','NUGET_SCRATCH','TEMP','TMP') {
    $start.Environment[$key] = [IO.Directory]::CreateDirectory((Join-Path $cache $key)).FullName
}
$start.Environment['DOTNET_CLI_TELEMETRY_OPTOUT'] = '1'
$start.Environment['DOTNET_GENERATE_ASPNET_CERTIFICATE'] = 'false'
$start.Environment['DOTNET_NOLOGO'] = '1'
foreach ($arg in 'publish','DuelPolicy.csproj','-c','Release','-o',$output,
         '--artifacts-path',(Join-Path $cache 'artifacts'),'--disable-build-servers') {
    $start.ArgumentList.Add($arg)
}
$build = [Diagnostics.Process]::Start($start)
$build.WaitForExit()
if ($build.ExitCode -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $output 'DuelPolicy.exe') -PathType Leaf)) {
    throw 'Failed to publish the standalone decision service.'
}
