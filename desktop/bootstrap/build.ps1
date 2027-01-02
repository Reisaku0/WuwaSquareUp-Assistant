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
$name = 'payload-' + [guid]::NewGuid().ToString('N')
$source = Join-Path $cache "$name.cs"
$binary = Join-Path $cache "$name.exe"
$package = Join-Path ([IO.Path]::GetDirectoryName($Destination)) '程序包.dat'
$staged = Join-Path ([IO.Path]::GetDirectoryName($Destination)) "$name.tmp"
$start = [Diagnostics.ProcessStartInfo]::new($compiler)
$start.UseShellExecute = $false
$start.Environment['TMP'] = $start.Environment['TEMP'] = $cache
$start.WorkingDirectory = $cache
try {
    [IO.File]::Copy($Payload,$staged)
    $hash = (Get-FileHash -LiteralPath $staged -Algorithm SHA256).Hash.ToLowerInvariant()
    $zip = [IO.Compression.ZipFile]::OpenRead($staged)
    try {
        $entry = $zip.GetEntry('payload.sha256')
        if (-not $entry) { throw 'Missing payload.sha256' }
        $manifest = $entry.Open()
        try { $pin = (Get-FileHash -InputStream $manifest -Algorithm SHA256).Hash.ToLowerInvariant() }
        finally { $manifest.Dispose() }
    }
    finally { $zip.Dispose() }
    [IO.File]::WriteAllText($source, @"
[assembly: System.Reflection.AssemblyDescription("WuwaBlockDuel SHA256:$hash")]
static class Bundle {
    internal const string Sha256 = "$hash";
    internal const string ManifestSha256 = "$pin";
}
"@)
    foreach ($arg in '/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',
        '/reference:System.IO.Compression.dll','/reference:System.Windows.Forms.dll',
        '/reference:System.Drawing.dll',"/win32icon:$Icon",
        "/out:$binary",(Join-Path $PSScriptRoot 'Launcher.cs'),$source) {
        $start.ArgumentList.Add($arg)
    }
    $proc = [Diagnostics.Process]::Start($start)
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) { throw 'Launcher compilation failed.' }
    [IO.File]::Copy($binary,$Destination,$true)
    [IO.File]::Move($staged,$package,$true)
    Write-Output ("Version " + $hash.Substring(0,12) + "  " + $Destination)
}
finally {
    [IO.File]::Delete($source)
    [IO.File]::Delete($binary)
    [IO.File]::Delete($staged)
}
