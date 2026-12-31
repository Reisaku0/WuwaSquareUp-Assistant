param(
    [Parameter(Mandatory)][string]$Payload,
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][string]$Icon
)

$ErrorActionPreference = 'Stop'
foreach ($path in $Payload,$Destination,$Icon) {
    if (-not [IO.Path]::IsPathFullyQualified($path)) { throw 'Absolute paths are required.' }
}
if ([IO.Path]::GetExtension($Destination) -ine '.exe') { throw 'Destination must be an EXE.' }
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$cache = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../.cache/desktop-build/bootstrap'))
[void][IO.Directory]::CreateDirectory($cache)
[void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Destination))
$hash = (Get-FileHash -LiteralPath $Payload -Algorithm SHA256).Hash.ToLowerInvariant()
$name = 'payload-' + [guid]::NewGuid().ToString('N')
$source = Join-Path $cache "$name.cs"
$binary = Join-Path $cache "$name.exe"
$start = [Diagnostics.ProcessStartInfo]::new($compiler)
$start.UseShellExecute = $false
$start.Environment['TMP'] = $start.Environment['TEMP'] = $cache
$start.WorkingDirectory = $cache
try {
    [IO.File]::WriteAllText($source, "static class Bundle { internal const string Sha256 = `"$hash`"; }")
    foreach ($arg in '/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',
        '/reference:System.IO.Compression.dll','/reference:System.Windows.Forms.dll',
        '/reference:System.Drawing.dll',"/win32icon:$Icon","/resource:$Payload,Payload.zip",
        "/out:$binary",(Join-Path $PSScriptRoot 'Launcher.cs'),$source) {
        $start.ArgumentList.Add($arg)
    }
    $proc = [Diagnostics.Process]::Start($start)
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) { throw 'Launcher compilation failed.' }
    [IO.File]::Copy($binary,$Destination,$true)
    Write-Output ("Version " + $hash.Substring(0,12) + "  " + $Destination)
}
finally {
    [IO.File]::Delete($source)
    [IO.File]::Delete($binary)
}
