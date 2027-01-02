<# :
@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
set "WBD_UNINSTALL=%~f0"
set "WBD_PARENT="
if /i "%~1"=="--confirmed" set "WBD_PARENT=%~2"
if not defined WBD_PARENT (
    "%SystemRoot%\System32\choice.exe" /C YN /N /M "所有版本、专用浏览器、云鸣潮的登录信息和设置都会删掉。游戏进度不受影响。确定卸载吗？输入 Y 卸载，输入 N 取消。"
    if errorlevel 2 exit /b 0
    if not errorlevel 1 exit /b 1
)
cd /d "%SystemRoot%" || exit /b 1
rem Windows PowerShell reads the plain script below. No extracted script or policy change.
(
    type "%%WBD_UNINSTALL%%" | "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command -
    if errorlevel 1 (echo 按任意键关闭窗口。 & pause >nul & exit 1)
    echo 按任意键关闭窗口。
    pause >nul
    exit 0
)
#>

& {
    # WuwaBlockDuel uninstaller. Filesystem paths are data, never shell commands.
    $ErrorActionPreference = 'Stop'
    $self = $env:WBD_UNINSTALL
    $here = [IO.Path]::GetDirectoryName($self)
    $data = [IO.Path]::Combine($env:LOCALAPPDATA, 'WuwaBlockDuel')
    $busy = '先关掉助手和它的浏览器，再来一次。'
    $where = $here
    $targets = @{}
    $roots = @{}
    $programs = @()
    $launchers = @()
    $files = @()
    $documents = @()
    $scripts = @()

    # Only byte-for-byte release copies belong to the assistant. Add the
    # digest of each changed document when preparing the next ZIP.
    $bundledText = @{
        '先看这里.txt' = @(
            'f0cff00503ebbade16ea6777d7ab45fa6b5cc7f55857c54bcc8333cb884736be'  # 1.2.3
            'dac37e0fe2f8d2a45afbdc1a9865eb26e3fb0871deb7eda5927ded9ef5c58c2c'  # 1.2.4
            '6dda121c2f7b48ab440ac21323d4ae5c77316588587e687a3c231e0487ac537b'  # 1.2.5
            '6083eda1664423cfdd85d4e970ebdce1cbe21d9c3d8f8189119bdb5c023f8057'  # 1.2.6
            '188e613af7d3cc9990e36c882a810396d671049ec7bc7a7c685f5817b7341304'  # 1.2.7
            '6db270d0721e247135476205810af914ba8ce2f0fa55338f924e3a36e38100ad'  # 1.2.8
            'a06de7985a3cbb632a20850fad3d670ae36d808b7b5bf46baf4e868bcb99cfdb'  # 1.2.9
            '657f9b0ed73406e9915ef0102ab430cceccac8e9ed5a4bfe98f376c02dfcdaa3'  # 1.2.10
            'bc9c893596dfa9adb3ccc920e996f9d46f136a7aeb98cbd6aa943638762c1625'  # 1.2.11
            'd254790140f86ae948137a849c1df85088325aad49bf45ca8177a976d26eb25b'  # 1.2.12-rc1
            'fa64926e7c7bbf40258cbb84dcd17226d3aa3954e3e3a981bd9d25ebd00fff39'  # 1.2.12 background candidate
            '2c3f708a2d7f40b17e95be19525ac3b8bef6a82d14cc888412ee85173bc702be'  # 1.2.12
            '87ac3a7a41ef038ce54d8c7fc91a418c6710028d48edfc640fbf8a6bec7866ef'  # 1.2.13
            'c8bb1342af99efd9ff2649c594b2c9d746486ec01c35281e16860076d2d55a9f'  # 1.2.14
            'f18b50540c24a30fd9f6da762140613242f29cf6f600e84f23b9c5e4373e752c'  # 1.2.15
            '6de3ab90f11a83597801c42009ca94b5acb3d8a7da01f333ba58b16a5c0d7266'  # 1.3.0
        )
        '开源许可与致谢.txt' = @(
            '4ce763f2b5fef8a3480a6d1a8c6cc7b7dd837b095bd7d52c1d158319074685b9'  # 1.2.2 - 1.2.6
            '32f01e6274a7d7cc894771cd442c07be57f54f38e4618d9edd2f4b85b1f51104'  # 1.2.7 - 1.3.0
        )
        'LICENSE.txt' = @(
            '8486a10c4393cee1c25392769ddd3b2d6c242d6ec7928e1414efff7dfb2f07ef'  # 1.2.2 - 1.3.0
        )
    }

    # Check parents before looking at a child. Reject UNC, device paths, aliases
    # with dots/spaces and any redirected path, including the user-data root.
    function Test-LocalPath([string]$path) {
        if ($path -notmatch '^[a-z]:\\' -or $path.Substring(3) -match '[:/*?"<>|\x00-\x1f]|[. ](\\|$)') {return $false}
        if ($path.Length -gt 259 -or ($path.Length -gt 3 -and $path.EndsWith('\'))) {return $false}
        if ([IO.Path]::GetFullPath($path) -cne $path) {return $false}
        if ([IO.DriveInfo]::new($path.Substring(0,3)).DriveType -notin 'Fixed','Removable','Ram') {return $false}
        $part = $path.Substring(0,3)
        foreach ($name in $path.Substring(3).Split('\')) {
            $part = [IO.Path]::Combine($part,$name)
            try { $attrs = [IO.File]::GetAttributes($part) }
            catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {return $true}
            if ($attrs -band [IO.FileAttributes]::ReparsePoint) {return $false}
        }
        return $true
    }

    # Scan all trees before the first deletion. Do not let recursive deletion
    # follow a link that was inserted between inspection and cleanup.
    function Visit-Folder([IO.DirectoryInfo]$dir, [bool]$remove) {
        $dir.Refresh()
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw $dir.FullName}
        foreach ($entry in $dir.EnumerateFileSystemInfos()) {
            if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $entry.Name -match '[. ]$') {throw $entry.FullName}
            if ($entry -is [IO.DirectoryInfo]) {Visit-Folder $entry $remove}
            elseif ($remove) {
                if ($entry.IsReadOnly) {Remove-Item -LiteralPath $entry.FullName -Force}
                else {$entry.Delete()}
            }
        }
        if ($remove) {$dir.Delete($false)}
    }

    function Remove-Empty([string]$folder) {
        if (-not (Test-LocalPath $folder) -or -not [IO.Directory]::Exists($folder)) {return}
        if (-not [IO.Directory]::GetFileSystemEntries($folder).Length) {[IO.Directory]::Delete($folder,$false)}
    }

    function Test-Launcher([string]$exe) {
        if (-not (Test-LocalPath $exe) -or -not [IO.File]::Exists($exe)) {return $false}
        $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($exe)
        return $info.ProductName -ceq '掷个大的！' -and $info.FileDescription -ceq '掷个大的！'
    }

    function Test-Version([string]$version) {
        if ([IO.Path]::GetFileName($version) -notmatch '^[a-f0-9]{12}$') {return $false}
        $manifest = $version + '\payload.sha256'
        if (-not (Test-LocalPath $manifest) -or -not [IO.File]::Exists($manifest)) {return $false}
        $list = [IO.File]::ReadAllText($manifest)
        return $list -match '(?m)^[a-f0-9]{64}  desktop/app\.py\r?$' -and
            $list -match '(?m)^[a-f0-9]{64}  desktop/worker\.py\r?$' -and
            $list -match '(?m)^[a-f0-9]{64}  engine/python/pythonw\.exe\r?$'
    }

    function Get-FileDigest([string]$file) {
        $digest = [Security.Cryptography.SHA256]::Create()
        try {
            $stream = [IO.File]::OpenRead($file)
            return [BitConverter]::ToString($digest.ComputeHash($stream)).Replace('-','')
        } finally {
            if ($stream) {$stream.Dispose()}
            $digest.Dispose()
        }
    }

    function Test-Download([string]$file) {
        if ([IO.Path]::GetFileName($file) -notmatch '^pending-[a-f0-9]{16}\.zip$' -or -not (Test-LocalPath $file)) {return $false}
        $hex = Get-FileDigest $file
        return [IO.Path]::GetFileName($file) -eq ('pending-' + $hex.Substring(0,16) + '.zip')
    }

    function Test-Browser([string]$build) {
        if ([IO.Path]::GetFileName($build) -notmatch '^(chromium|incomplete)-\d+$') {return $false}
        $exe = $build + '\chrome-win64\chrome.exe'
        $marker = $build + '\INSTALLATION_COMPLETE'
        return (Test-LocalPath $marker) -and [IO.File]::Exists($marker) -and
            (Test-LocalPath $exe) -and [IO.File]::Exists($exe) -and
            [Diagnostics.FileVersionInfo]::GetVersionInfo($exe).ProductName -ceq 'Google Chrome for Testing'
    }

    try {
        if ($env:WBD_PARENT) {
            if ($env:WBD_PARENT -notmatch '^[1-9][0-9]{0,8}$') {throw 'Invalid parent'}
            $parent = Get-Process -Id ([int]$env:WBD_PARENT) -ErrorAction SilentlyContinue
            if ($parent -and -not $parent.WaitForExit(15000)) {Write-Host $busy; exit 1}
        }
        if (-not (Test-LocalPath $self) -or -not (Test-Launcher ([IO.Path]::Combine($here,'掷个大的！.exe')))) {
            Write-Host '请把「卸载.cmd」放在「掷个大的！.exe」旁边，再双击。'
            exit 1
        }
        $gate = [Threading.Mutex]::new($false,'Global\WuwaBlockDuel.Install.' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
        try {$acquired = $gate.WaitOne(0)} catch [Threading.AbandonedMutexException] {$acquired = $true}
        if (-not $acquired) {Write-Host $busy; exit 1}
        $where = $data
        $ini = $data + '\desktop.ini'
        if (-not (Test-LocalPath $ini)) {throw $data}
        $roots[$here] = $true
        $browserRoot = ''
        if ([IO.File]::Exists($ini)) {
            $section = ''
            $utf8 = [Text.UTF8Encoding]::new($false,$true)
            foreach ($line in [IO.File]::ReadLines($ini,$utf8)) {
                if ($line -match '^\[([^\]]+)\]$') {$section = $Matches[1]; continue}
                if ($section -eq 'General' -and $line -cmatch '^browserRoot=(.*)$') {
                    $value = $Matches[1].Trim('"').Replace('\\','\')
                    if ($value.EndsWith('\程序文件\browser',[StringComparison]::OrdinalIgnoreCase) -and (Test-LocalPath $value)) {
                        $browserRoot = $value
                        $roots[[IO.Path]::GetDirectoryName([IO.Path]::GetDirectoryName($value))] = $true
                    }
                }
                if ($section -eq 'installations' -and $line -match '^[a-f0-9]{12}=((?:[a-f0-9]{2}){3,1024})$') {
                    $hex = $Matches[1]
                    $bytes = for ($i=0; $i -lt $hex.Length; $i+=2) {[Convert]::ToByte($hex.Substring($i,2),16)}
                    try {$path = $utf8.GetString([byte[]]$bytes)} catch [Text.DecoderFallbackException] {continue}
                    if (Test-LocalPath $path) {$roots[$path] = $true}
                }
            }
        }

        # A saved path alone grants no permission to delete a folder.
        if ([IO.Directory]::Exists($data)) {$targets[$data] = $true}
        foreach ($base in $roots.Keys) {
            if (-not [IO.Directory]::Exists($base)) {continue}
            $where = $base
            $exe = [IO.Path]::Combine($base,'掷个大的！.exe')
            $program = [IO.Path]::Combine($base,'程序文件')
            $apps = $program + '\app'
            $browser = $program + '\browser'
            $launcherOK = Test-Launcher $exe
            if (-not (Test-LocalPath $apps) -or -not (Test-LocalPath $browser)) {
                if ($launcherOK) {throw $program}
                continue
            }
            $versions = @()
            $browsers = @()
            if ([IO.Directory]::Exists($apps)) {
                foreach ($v in [IO.Directory]::EnumerateDirectories($apps)) {
                    if (Test-Version $v) {$versions += $v}
                }
            }
            if (($launcherOK -or $versions -or $browser -eq $browserRoot) -and [IO.Directory]::Exists($browser)) {
                # A failed local Chrome install can leave its verified download.
                foreach ($file in [IO.Directory]::EnumerateFiles($browser,'pending-*.zip')) {
                    if (($launcherOK -or $versions) -and (Test-Download $file)) {$files += $file}
                }
                foreach ($build in [IO.Directory]::EnumerateDirectories($browser)) {
                    if (Test-Browser $build) {$browsers += $build}
                }
            }
            if (-not ($launcherOK -or $versions -or $browsers)) {continue}
            if ($launcherOK) {$launchers += $exe}
            foreach ($owned in $versions + $browsers) {$targets[$owned] = $true}
            if ($versions -or $launcherOK) {
                foreach ($item in [IO.Directory]::EnumerateFiles($base,'*.txt')) {
                    if ([IO.Path]::GetFileName($item) -cin $bundledText.Keys) {$documents += $item}
                }
                foreach ($item in [IO.Directory]::EnumerateFiles($base,'*.pdf')) {
                    if ([IO.Path]::GetFileName($item) -match '^先看这里 - 掷个大的！\d+\.\d+\.\d+ 图文指引\.pdf$') {
                        $files += $item
                    }
                }
                $cmd = [IO.Path]::Combine($base,'卸载.cmd')
                if ($cmd -ne $self -and (Test-LocalPath $cmd) -and [IO.File]::Exists($cmd) -and
                    [IO.FileInfo]::new($cmd).Length -lt 1048576 -and
                    [IO.File]::ReadAllText($cmd).Contains('# WuwaBlockDuel uninstaller.')) {$scripts += $cmd}
            }
            $programs += $program
        }
        foreach ($p in Get-Process) {
            try {$image = $p.Path} catch {continue}
            if (-not $image) {continue}
            if ($launchers -contains $image) {Write-Host $busy; exit 1}
            foreach ($folder in $programs + @($targets.Keys)) {
                if ($image.StartsWith($folder + '\',[StringComparison]::OrdinalIgnoreCase)) {Write-Host $busy; exit 1}
            }
        }
        foreach ($file in $files + $launchers + $scripts + $self) {
            $where = [IO.Path]::GetDirectoryName($file)
            if (-not (Test-LocalPath $file)) {throw $file}
        }
        foreach ($folder in $targets.Keys) {
            $where = $folder
            Visit-Folder $folder $false
        }

        Write-Host '正在卸载，请稍等。'
        # An interrupted install may still have its sidecar. A matching name
        # alone isn't enough, especially when the launcher is in Downloads.
        foreach ($exe in $launchers) {
            $where = [IO.Path]::GetDirectoryName($exe)
            $package = [IO.Path]::Combine($where,'程序包.dat')
            if (-not (Test-LocalPath $package) -or -not [IO.File]::Exists($package)) {continue}
            $tag = [Diagnostics.FileVersionInfo]::GetVersionInfo($exe).Comments
            if ($tag -cmatch '\AWuwaBlockDuel SHA256:([0-9a-f]{64})\z' -and (Get-FileDigest $package) -eq $Matches[1]) {
                Remove-Item -LiteralPath $package -Force
            }
        }
        foreach ($file in $documents) {
            $where = [IO.Path]::GetDirectoryName($file)
            if (-not (Test-LocalPath $file)) {continue}
            try {
                $entry = Get-Item -LiteralPath $file -Force
                if ($entry.LinkType -or $entry.Length -gt 65536) {continue}
                $digest = Get-FileDigest $file
            } catch [IO.IOException], [UnauthorizedAccessException], [Management.Automation.ItemNotFoundException] {
                # An unreadable file cannot be identified as ours.
                continue
            }
            if ($digest -in $bundledText[$entry.Name]) {Remove-Item -LiteralPath $file -Force}
        }
        foreach ($folder in @($data) + @($targets.Keys)) {
            if ($targets.ContainsKey($folder)) {
                $where = $folder
                if (-not (Test-LocalPath $folder)) {throw $folder}
                Visit-Folder $folder $true
                $targets.Remove($folder)
            }
        }
        foreach ($file in $files + $launchers + $scripts + $self) {
            $where = [IO.Path]::GetDirectoryName($file)
            if (-not (Test-LocalPath $file)) {throw $file}
            Remove-Item -LiteralPath $file -Force
        }
        foreach ($program in $programs) {
            $where = $program
            Remove-Empty ($program + '\app')
            Remove-Empty ($program + '\browser')
            Remove-Empty $program
            $where = [IO.Path]::GetDirectoryName($program)
            if ($where -ne [IO.Path]::GetPathRoot($where) -and $where -ne $env:USERPROFILE -and
                $where -ne [Environment]::GetFolderPath('Desktop') -and $where -ne ($env:USERPROFILE + '\Downloads')) {
                Remove-Empty $where
            }
        }
        Write-Host '删干净了。'
        exit 0
    } catch {
        Write-Host '这个文件夹没能删干净，请检查后再试。'
        Write-Host $where
        exit 1
    } finally {
        if ($acquired) {$gate.ReleaseMutex()}
        if ($gate) {$gate.Dispose()}
    }
}

# End of WuwaBlockDuel uninstaller.
