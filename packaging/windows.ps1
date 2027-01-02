# Compile both per-user installers, or accept the exact same-run artifact natively.
param([switch]$AcceptanceOnly)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$versionFile = Join-Path $root 'adamcontroller\__init__.py'
$version = & python -c "import runpy,sys; print(runpy.run_path(sys.argv[1])['__version__'])" $versionFile
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') {
    throw 'Cannot read the desktop release version.'
}

function Assert-ExecutableArchitecture([string]$Path, [int]$Machine) {
    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Path))
    try {
        if ($reader.ReadUInt16() -ne 0x5A4D) { throw "Invalid executable $Path" }
        $reader.BaseStream.Position = 0x3C
        $header = $reader.ReadUInt32()
        $reader.BaseStream.Position = $header
        if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne $Machine) {
            throw "Incorrect executable architecture in $Path"
        }
    } finally {
        $reader.Dispose()
    }
}

$output = Join-Path $root 'installers'
$null = New-Item -ItemType Directory -Path $output -Force
$work = Join-Path $root ('build\windows-' + [Guid]::NewGuid().ToString('N'))
$scriptFile = Join-Path $PSScriptRoot 'windows.iss'
$upgradeGenerator = Join-Path $PSScriptRoot 'windows_upgrade.py'
$targets = @{
    arm64  = @{
        Inno = 'arm64'
        Machine = 0xAA64
        Upgrade = (Join-Path $PSScriptRoot 'windows_upgrade_v391_arm64.json')
        PredecessorName = 'ADAM-Controller-3.9.1-windows-arm64-setup.exe'
        PredecessorSha256 = 'b43803f13a49f8d3a7460a5ce6828edcf2b0c25cdf36110cacb7bd0cec57e713'
    }
    x86_64 = @{
        Inno = 'x64compatible'
        Machine = 0x8664
        Upgrade = (Join-Path $PSScriptRoot 'windows_upgrade_v391_x86_64.json')
        PredecessorName = 'ADAM-Controller-3.9.1-windows-x86_64-setup.exe'
        PredecessorSha256 = '20cbc0742931b401a334406f87c9e857ab0a6e740c95f08fadf5b2e960091a93'
    }
}

if (!$AcceptanceOnly) {
    $compiler = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($compiler) {
        $iscc = $compiler.Source
    } else {
        $iscc = Join-Path `
            ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6\ISCC.exe'
        if (!(Test-Path -LiteralPath $iscc -PathType Leaf)) {
            throw 'Install Inno Setup 6.3+ and put ISCC.exe on PATH.'
        }
    }

    foreach ($arch in 'arm64', 'x86_64') {
        $name = "ADAM-Controller-$version-windows-$arch"
        $zip = Join-Path $root "dist\$name.zip"
        $stage = Join-Path $work $arch
        Expand-Archive -LiteralPath $zip -DestinationPath $stage
        $payload = Join-Path $stage 'ADAM Controller'
        foreach ($file in 'ADAM Controller.exe', 'adamctl.exe') {
            Assert-ExecutableArchitecture (Join-Path $payload $file) $targets[$arch].Machine
        }
        foreach ($file in '_internal\LICENSE', '_internal\licenses\Versions.txt',
                 'installation.json') {
            if (!(Test-Path -LiteralPath (Join-Path $payload $file) -PathType Leaf)) {
                throw "Missing $file in $zip"
            }
        }
        $upgradeDeleteInclude = Join-Path $stage 'upgrade-delete.iss'
        $upgradeCodeInclude = Join-Path $stage 'upgrade-code.iss'
        & python $upgradeGenerator $targets[$arch].Upgrade `
            (Join-Path $payload 'installation.json') $version `
            $upgradeDeleteInclude $upgradeCodeInclude
        if ($LASTEXITCODE -ne 0 -or
            !(Test-Path -LiteralPath $upgradeDeleteInclude -PathType Leaf) -or
            !(Test-Path -LiteralPath $upgradeCodeInclude -PathType Leaf)) {
            throw "Failed to generate reviewed upgrade inputs for $arch."
        }
        & $iscc /Q "/DAppRelease=$version" "/DTargetArch=$($targets[$arch].Inno)" `
            "/DOutputFolder=$output" "/DArchiveName=$name" "/DPayload=$payload" `
            "/DUpgradeDeleteInclude=$upgradeDeleteInclude" `
            "/DUpgradeCodeInclude=$upgradeCodeInclude" $scriptFile
        $installer = Join-Path $output "$name-setup.exe"
        if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $installer -PathType Leaf)) {
            throw "Failed to compile $installer"
        }
        Write-Host "Built $installer"
    }
}

# Never run Setup on a developer's machine, a self-hosted runner or an
# unsupported architecture. RUNNER_ARCH is trusted only behind all three
# GitHub-hosted Windows gates and cannot be selected by a workflow input.
function Get-HostedInstallerArchitecture {
    if ($env:GITHUB_ACTIONS -cne 'true' -or
        $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
        $env:RUNNER_OS -cne 'Windows') {
        return $null
    }
    switch -CaseSensitive ($env:RUNNER_ARCH) {
        'X64' { return 'x86_64' }
        'ARM64' { return 'arm64' }
        default { return $null }
    }
}

$nativeArchitecture = Get-HostedInstallerArchitecture
if ($null -eq $nativeArchitecture) {
    return
}
$nativeTarget = $targets[$nativeArchitecture]

function Invoke-InstallerCheck([string]$Program, [string[]]$Arguments) {
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "$Program exited with code $($process.ExitCode)" }
}

function Get-UninstallResidue(
    [string]$Root,
    [string]$ExpectedRoot,
    [string]$RegistrationKey,
    [Diagnostics.Stopwatch]$Watch,
    [int]$TimeoutMilliseconds
) {
    if (!(Test-Path -LiteralPath $Root)) {
        return [PSCustomObject]@{
            Filesystem = @()
            RegistrationPresent = Test-Path -LiteralPath $RegistrationKey
        }
    }

    try {
        $rootItem = Get-Item -LiteralPath $Root -Force -ErrorAction Stop
        if (!$rootItem.PSIsContainer) {
            return [PSCustomObject]@{
                Filesystem = @('unexpected-root:.')
                RegistrationPresent = Test-Path -LiteralPath $RegistrationKey
            }
        }
        if ($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            return [PSCustomObject]@{
                Filesystem = @('reparse:.')
                RegistrationPresent = Test-Path -LiteralPath $RegistrationKey
            }
        }

        $rootFull = [IO.Path]::GetFullPath($rootItem.FullName)
        $rootFull = $rootFull.TrimEnd([char[]]@(
            [IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar
        ))
        if (![string]::Equals($rootFull, $ExpectedRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw [InvalidOperationException]::new('Install root identity changed.')
        }
        $rootPrefix = $rootFull + [IO.Path]::DirectorySeparatorChar
        $entries = [Collections.Generic.Dictionary[string, string]]::new(
            [StringComparer]::OrdinalIgnoreCase
        )
        $visited = 0
        Get-ChildItem -LiteralPath $Root -Force -Recurse -ErrorAction Stop | ForEach-Object {
            $visited++
            if ($Watch.ElapsedMilliseconds -ge $TimeoutMilliseconds -or $visited -gt 4096) {
                throw [TimeoutException]::new('Residue enumeration exceeded its bound.')
            }
            $item = $_
            $reparse = [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
            if ($item.PSIsContainer -and !$reparse) { return }
            $itemFull = [IO.Path]::GetFullPath($item.FullName)
            if (!$itemFull.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase)) {
                throw [InvalidOperationException]::new('Residue escaped the install root.')
            }
            $relative = [IO.Path]::GetRelativePath($rootFull, $itemFull)
            if ([IO.Path]::IsPathRooted($relative) -or $relative -eq '..' -or
                $relative.StartsWith(('..' + [IO.Path]::DirectorySeparatorChar),
                    [StringComparison]::Ordinal)) {
                throw [InvalidOperationException]::new('Residue escaped the install root.')
            }
            $relative = $relative.Replace([IO.Path]::DirectorySeparatorChar, [char]'/')
            if ($relative.Length -gt 1024 -or
                $relative -match '[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]') {
                throw [InvalidOperationException]::new('Residue name is unsafe to report.')
            }
            $entries[$relative] = $(if ($reparse) { 'reparse' } else { 'file' })
        }
        if ($entries.Count -eq 0 -and (Test-Path -LiteralPath $Root)) {
            $entries['.'] = 'directory'
        }

        $paths = [string[]]@($entries.Keys)
        [Array]::Sort($paths, [StringComparer]::Ordinal)
        $labels = [Collections.Generic.List[string]]::new()
        foreach ($path in $paths) {
            $category = if ($entries[$path] -eq 'reparse') {
                'reparse'
            } elseif ($entries[$path] -eq 'directory') {
                'directory'
            } elseif ($path -match '^unins[0-9]{3}\.(dat|exe|msg)$') {
                'inno'
            } else {
                'product'
            }
            $labels.Add("${category}:$path")
        }
        return [PSCustomObject]@{
            Filesystem = @($labels)
            RegistrationPresent = Test-Path -LiteralPath $RegistrationKey
        }
    } catch {
        # A disappearing self-removal file can race enumeration. Retrying the
        # bounded snapshot is safe; a persistent inspection error fails closed.
        return [PSCustomObject]@{
            Filesystem = @('inspection-error:.')
            RegistrationPresent = Test-Path -LiteralPath $RegistrationKey
        }
    }
}

function Write-UninstallResidue([string]$Label, [object]$State, [int]$MaxPaths = 20) {
    $paths = @($State.Filesystem)
    $shownCount = [Math]::Min($paths.Count, $MaxPaths)
    $shown = if ($shownCount -gt 0) { @($paths[0..($shownCount - 1)]) } else { @() }
    $omitted = $paths.Count - $shownCount
    $details = if ($shownCount -eq 0) { '<none>' } else { $shown -join ', ' }
    if ($omitted -gt 0) { $details += ", ... ($omitted omitted)" }
    $registration = if ($State.RegistrationPresent) { 'present' } else { 'absent' }
    Write-Host "${Label}: filesystem=$($paths.Count) registration=$registration paths=$details"
}

function Wait-UninstallCleanup(
    [string]$Root,
    [string]$ExpectedRoot,
    [string]$RegistrationKey,
    [int]$TimeoutMilliseconds,
    [int]$PollMilliseconds
) {
    if ($TimeoutMilliseconds -le 0 -or $PollMilliseconds -le 0) {
        throw 'Uninstall cleanup timing must be positive.'
    }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $state = Get-UninstallResidue `
        $Root $ExpectedRoot $RegistrationKey $watch $TimeoutMilliseconds
    Write-UninstallResidue 'Immediate uninstall residue' $state
    while ($state.Filesystem.Count -ne 0 -or $state.RegistrationPresent) {
        $remaining = $TimeoutMilliseconds - [int]$watch.ElapsedMilliseconds
        if ($remaining -le 0) { break }
        Start-Sleep -Milliseconds ([Math]::Min($PollMilliseconds, $remaining))
        $state = Get-UninstallResidue `
            $Root $ExpectedRoot $RegistrationKey $watch $TimeoutMilliseconds
    }
    $watch.Stop()
    if ($state.Filesystem.Count -ne 0 -or $state.RegistrationPresent) {
        Write-UninstallResidue 'Persistent uninstall residue' $state
        throw "Uninstall cleanup remained incomplete after $TimeoutMilliseconds ms."
    }
    Write-Host "Uninstall cleanup completed after $($watch.ElapsedMilliseconds) ms."
}

function Assert-UninstallRegistration(
    [string]$Key,
    [string]$ExpectedUninstaller,
    [string]$ExpectedVersion
) {
    if (!(Test-Path -LiteralPath $Key)) { throw 'Missing uninstall registration.' }
    try {
        $command = [string](Get-ItemPropertyValue -LiteralPath $Key -Name UninstallString)
        $displayVersion = [string](Get-ItemPropertyValue -LiteralPath $Key -Name DisplayVersion)
        $registered = $command.Trim()
        if ($registered.Length -ge 2 -and $registered[0] -eq '"' -and
            $registered[$registered.Length - 1] -eq '"') {
            $registered = $registered.Substring(1, $registered.Length - 2)
        }
        $registeredUninstaller = [IO.Path]::GetFullPath($registered)
        $expected = [IO.Path]::GetFullPath($ExpectedUninstaller)
        if (![string]::Equals(
                $registeredUninstaller, $expected, [StringComparison]::OrdinalIgnoreCase
            ) -or $displayVersion -cne $ExpectedVersion) {
            throw [InvalidOperationException]::new('Unexpected uninstall registration.')
        }
    } catch {
        throw 'Uninstall registration does not match this installation.'
    }
}

function Assert-DemoPreference([int]$Expected) {
    $value = Get-ItemPropertyValue -LiteralPath $preferences -Name demoEnabled
    if ($value -isnot [int] -or $value -ne $Expected) {
        throw "Expected a demoEnabled DWORD of $Expected."
    }
}

function Assert-Installation([string]$ExpectedStatus, [int]$ExpectedExit) {
    # An intentional one-file fault must return 1 and name only the missing notice.
    $PSNativeCommandUseErrorActionPreference = $false
    $raw = & $cli verify-install --json
    if ($LASTEXITCODE -ne $ExpectedExit) { throw 'Unexpected integrity exit status.' }
    $report = ($raw -join [Environment]::NewLine) | ConvertFrom-Json
    if ($report.status -ne $ExpectedStatus -or $report.platform -ne 'windows' -or
        $report.version -ne $version -or $report.checked -lt 4 -or
        $report.changed.Count -ne 0 -or $report.unreadable.Count -ne 0) {
        throw 'Unexpected installation integrity report.'
    }
    if ($ExpectedStatus -eq 'damaged') {
        if ($report.missing.Count -ne 1 -or $report.missing[0] -cne '_internal/licenses/Versions.txt') {
            throw 'Missing package notice not correctly detected.'
        }
    } elseif ($report.missing.Count -ne 0) {
        throw 'Unexpected missing files.'
    }
}

function Assert-ExactInstalledPayload([string]$Root, [string[]]$AllowedExtras) {
    $manifestPath = Join-Path $Root 'installation.json'
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    if ($manifest.schema -ne 1 -or $manifest.version -cne $version -or
        $manifest.platform -cne 'windows') {
        throw 'Installed payload manifest identity is invalid.'
    }
    $expected = [Collections.Generic.HashSet[string]]::new(
        [StringComparer]::OrdinalIgnoreCase
    )
    foreach ($entry in $manifest.files.PSObject.Properties) {
        $relative = [string]$entry.Name
        if ($relative -match '\\' -or [IO.Path]::IsPathRooted($relative) -or
            $relative -eq '..' -or $relative.StartsWith('../', [StringComparison]::Ordinal) -or
            $relative.Contains('/../')) {
            throw 'Installed payload manifest contains an unsafe path.'
        }
        $windowsRelative = $relative.Replace('/', [IO.Path]::DirectorySeparatorChar)
        if (!$expected.Add($windowsRelative)) { throw 'Installed payload path collision.' }
        $path = Join-Path $Root $windowsRelative
        if (!(Test-Path -LiteralPath $path -PathType Leaf)) {
            throw 'Installed payload file is missing.'
        }
        $file = Get-Item -LiteralPath $path -Force
        if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint -or
            $file.Length -ne [int64]$entry.Value.size -or
            ![string]::Equals(
                (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash,
                [string]$entry.Value.sha256,
                [StringComparison]::OrdinalIgnoreCase
            )) {
            throw 'Installed payload file does not match its manifest.'
        }
    }
    $null = $expected.Add('installation.json')
    foreach ($extra in $AllowedExtras) {
        if ([IO.Path]::IsPathRooted($extra) -or $extra.Contains('..') -or
            $extra.Contains('/') -or $extra.Contains('\')) {
            throw 'Allowed payload extra is unsafe.'
        }
        $null = $expected.Add($extra)
    }

    $visited = 0
    Get-ChildItem -LiteralPath $Root -Force -Recurse -ErrorAction Stop | ForEach-Object {
        $visited++
        if ($visited -gt 4096) { throw 'Installed payload enumeration exceeded its bound.' }
        if ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Installed payload contains a reparse point.'
        }
        if ($_.PSIsContainer) { return }
        $relative = [IO.Path]::GetRelativePath($Root, $_.FullName)
        if (!$expected.Contains($relative) -and $relative -notmatch '^unins000\.(dat|exe|msg)$') {
            throw "Installed payload contains unexpected file $relative"
        }
    }
    foreach ($relative in $expected) {
        if (!(Test-Path -LiteralPath (Join-Path $Root $relative) -PathType Leaf)) {
            throw 'An expected installed payload file is missing.'
        }
    }
}

function Wait-PreservedExports(
    [string]$Root,
    [string]$ExpectedRoot,
    [string]$RegistrationKey,
    [hashtable]$ExpectedHashes,
    [int]$TimeoutMilliseconds,
    [int]$PollMilliseconds
) {
    $allowed = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($relative in $ExpectedHashes.Keys) { $null = $allowed.Add("product:$relative") }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $state = Get-UninstallResidue `
        $Root $ExpectedRoot $RegistrationKey $watch $TimeoutMilliseconds
    Write-UninstallResidue 'Immediate upgrade uninstall residue' $state
    while ($watch.ElapsedMilliseconds -lt $TimeoutMilliseconds) {
        $unexpected = @($state.Filesystem | Where-Object { !$allowed.Contains($_) })
        if ($unexpected.Count -eq 0 -and !$state.RegistrationPresent) { break }
        Start-Sleep -Milliseconds $PollMilliseconds
        $state = Get-UninstallResidue `
            $Root $ExpectedRoot $RegistrationKey $watch $TimeoutMilliseconds
    }
    $watch.Stop()
    $unexpected = @($state.Filesystem | Where-Object { !$allowed.Contains($_) })
    if ($unexpected.Count -ne 0 -or $state.RegistrationPresent) {
        Write-UninstallResidue 'Persistent upgrade uninstall residue' $state
        throw 'Upgrade uninstall left product files or registration.'
    }
    foreach ($relative in $ExpectedHashes.Keys) {
        $path = Join-Path $Root $relative
        if (!(Test-Path -LiteralPath $path -PathType Leaf) -or
            (Get-Item -LiteralPath $path -Force).Attributes -band
                [IO.FileAttributes]::ReparsePoint -or
            ![string]::Equals(
                (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash,
                [string]$ExpectedHashes[$relative],
                [StringComparison]::OrdinalIgnoreCase
            )) {
            throw 'A preserved export changed during uninstall.'
        }
    }
    Write-Host 'Upgrade uninstall removed product files and preserved both exports.'
}

$installDir = Join-Path $env:RUNNER_TEMP ('adam-controller-smoke-' + [Guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $installDir) { throw 'Temporary install directory must be new.' }
$expectedInstallRoot = [IO.Path]::GetFullPath($installDir)
$expectedInstallRoot = $expectedInstallRoot.TrimEnd([char[]]@(
    [IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar
))
$preferences = 'HKCU:\Software\fantuz\ADAM Controller'
if (Test-Path -LiteralPath $preferences) { throw 'Installer checks require a fresh hosted profile.' }
$setup = Join-Path $output "ADAM-Controller-$version-windows-$nativeArchitecture-setup.exe"
if (!(Test-Path -LiteralPath $setup -PathType Leaf) -or
    (Get-Item -LiteralPath $setup -Force).Attributes -band
        [IO.FileAttributes]::ReparsePoint) {
    throw 'The expected native installer artifact is missing or unsafe.'
}
$gui = Join-Path $installDir 'ADAM Controller.exe'
$cli = Join-Path $installDir 'adamctl.exe'
$uninstall = Join-Path $installDir 'unins000.exe'
$uninstallRegistration = `
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\io.github.fantuz.adamcontroller_is1'
$savedNotice = $installDir + '-original-Versions.txt'
$silent = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
$setupArguments = $silent + @(
    '/NOICONS', '/NOCLOSEAPPLICATIONS', '/NORESTARTAPPLICATIONS', ('/DIR="{0}"' -f $installDir)
)
$previousPlatform = $env:QT_QPA_PLATFORM
try {
    Invoke-InstallerCheck $setup $setupArguments
    Assert-DemoPreference 0
    if (!(Test-Path -LiteralPath $uninstall -PathType Leaf)) { throw 'Missing uninstaller.' }
    Assert-UninstallRegistration $uninstallRegistration $uninstall $version
    Assert-ExecutableArchitecture $gui $nativeTarget.Machine
    Assert-ExecutableArchitecture $cli $nativeTarget.Machine
    $env:QT_QPA_PLATFORM = 'offscreen'
    Invoke-InstallerCheck $gui @('--smoke-test')
    Assert-DemoPreference 0
    $reported = & $cli --version
    if ($LASTEXITCODE -ne 0 -or $reported -ne $version) { throw 'Installed CLI version mismatch.' }
    Assert-Installation 'ok' 0

    Invoke-InstallerCheck $setup ($setupArguments + '/DEMO=1')
    Assert-DemoPreference 1

    # Only the new, disposable hosted installation is touched. Keep the original notice.
    $notice = Join-Path $installDir '_internal\licenses\Versions.txt'
    foreach ($path in $installDir, (Join-Path $installDir '_internal'),
             (Join-Path $installDir '_internal\licenses'), $notice) {
        if ((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Refusing to move a notice through a link.'
        }
    }
    $originalHash = (Get-FileHash -LiteralPath $notice -Algorithm SHA256).Hash
    Move-Item -LiteralPath $notice -Destination $savedNotice
    Assert-Installation 'damaged' 1
    Invoke-InstallerCheck $setup $setupArguments
    Assert-DemoPreference 1
    Assert-Installation 'ok' 0
    if ((Get-FileHash -LiteralPath $notice -Algorithm SHA256).Hash -ne $originalHash) {
        throw 'Same-version repair did not restore the notice byte for byte.'
    }
    Remove-Item -LiteralPath $savedNotice
    Invoke-InstallerCheck $gui @('--smoke-test')
    Assert-DemoPreference 1

    # Simulate a later opt-out in the app. Repair must respect that choice.
    Set-ItemProperty -LiteralPath $preferences -Name demoEnabled -Value 0
    Invoke-InstallerCheck $setup $setupArguments
    Assert-DemoPreference 0
    Set-ItemProperty -LiteralPath $preferences -Name demoEnabled -Value 1
    Invoke-InstallerCheck $setup ($setupArguments + '/DEMO=0')
    Assert-DemoPreference 0
    Write-Host 'Verified disconnected default, Demo opt-in, repair and opt-out.'
} finally {
    $env:QT_QPA_PLATFORM = $previousPlatform
    if (Test-Path -LiteralPath $uninstall -PathType Leaf) {
        Invoke-InstallerCheck $uninstall $silent
    }
}
Wait-UninstallCleanup $installDir $expectedInstallRoot $uninstallRegistration 15000 250
Assert-DemoPreference 0
Write-Host "Verified $nativeArchitecture install, GUI, CLI, missing notice, same-version repair and uninstall for $version"

$predecessorVersion = '3.9.1'
$predecessorSetup = Join-Path $env:RUNNER_TEMP $nativeTarget.PredecessorName
$predecessorUri = "https://github.com/fantuz/adamaudio-controller/releases/download/v3.9.1/$($nativeTarget.PredecessorName)"
$oldProgressPreference = $ProgressPreference
try {
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $predecessorUri -OutFile $predecessorSetup
} finally {
    $ProgressPreference = $oldProgressPreference
}
if (!(Test-Path -LiteralPath $predecessorSetup -PathType Leaf) -or
    ![string]::Equals(
        (Get-FileHash -LiteralPath $predecessorSetup -Algorithm SHA256).Hash,
        $nativeTarget.PredecessorSha256,
        [StringComparison]::OrdinalIgnoreCase
    )) {
    throw 'The public v3.9.1 installer does not match its pinned SHA-256.'
}

$installDir = Join-Path $env:RUNNER_TEMP ('adam-controller-upgrade-' + [Guid]::NewGuid().ToString('N'))
$expectedInstallRoot = [IO.Path]::GetFullPath($installDir).TrimEnd([char[]]@(
    [IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar
))
$gui = Join-Path $installDir 'ADAM Controller.exe'
$cli = Join-Path $installDir 'adamctl.exe'
$uninstall = Join-Path $installDir 'unins000.exe'
$setupArguments = $silent + @(
    '/NOICONS', '/NOCLOSEAPPLICATIONS', '/NORESTARTAPPLICATIONS', ('/DIR="{0}"' -f $installDir)
)
$exports = @{
    'adam_controller.yaml' = [Text.Encoding]::UTF8.GetBytes("profile: hosted-upgrade`n")
    'recorder.html' = [Text.Encoding]::UTF8.GetBytes("<!doctype html><title>hosted-upgrade</title>`n")
}
$exportHashes = @{}
$exportsSeeded = $false
$previousPlatform = $env:QT_QPA_PLATFORM
try {
    Invoke-InstallerCheck $predecessorSetup ($setupArguments + '/DEMO=1')
    Assert-UninstallRegistration $uninstallRegistration $uninstall $predecessorVersion
    Assert-DemoPreference 1
    Assert-ExecutableArchitecture $gui $nativeTarget.Machine
    Assert-ExecutableArchitecture $cli $nativeTarget.Machine
    New-ItemProperty -LiteralPath $preferences -Name upgradeSentinel -PropertyType String `
        -Value 'preserve-public-v391' -Force | Out-Null
    foreach ($relative in $exports.Keys) {
        $path = Join-Path $installDir $relative
        [IO.File]::WriteAllBytes($path, [byte[]]$exports[$relative])
        $exportHashes[$relative] = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    }
    $exportsSeeded = $true

    Invoke-InstallerCheck $setup $setupArguments
    Assert-UninstallRegistration $uninstallRegistration $uninstall $version
    Assert-DemoPreference 1
    if ((Get-ItemPropertyValue -LiteralPath $preferences -Name upgradeSentinel) -cne
        'preserve-public-v391') {
        throw 'Upgrade did not preserve the unrelated preference.'
    }
    foreach ($relative in $exportHashes.Keys) {
        if (![string]::Equals(
                (Get-FileHash -LiteralPath (Join-Path $installDir $relative) -Algorithm SHA256).Hash,
                [string]$exportHashes[$relative],
                [StringComparison]::OrdinalIgnoreCase
            )) {
            throw 'Upgrade changed a user export.'
        }
    }
    $obsolete = Get-Content -LiteralPath $nativeTarget.Upgrade -Raw | ConvertFrom-Json
    foreach ($record in $obsolete.files) {
        if (Test-Path -LiteralPath (Join-Path $installDir $record.path)) {
            throw 'Upgrade retained a reviewed obsolete v3.9.1 runtime file.'
        }
    }
    Assert-ExactInstalledPayload $installDir ([string[]]$exports.Keys)
    Assert-ExecutableArchitecture $gui $nativeTarget.Machine
    Assert-ExecutableArchitecture $cli $nativeTarget.Machine
    $env:QT_QPA_PLATFORM = 'offscreen'
    Invoke-InstallerCheck $gui @('--smoke-test')
    $reported = & $cli --version
    if ($LASTEXITCODE -ne 0 -or $reported -ne $version) { throw 'Upgraded CLI version mismatch.' }
    Assert-Installation 'ok' 0
    Write-Host 'Verified public v3.9.1 upgrade, exact cleanup, Demo and user-data preservation.'
} finally {
    $env:QT_QPA_PLATFORM = $previousPlatform
    if (Test-Path -LiteralPath $uninstall -PathType Leaf) {
        Invoke-InstallerCheck $uninstall $silent
    }
    if ($exportsSeeded) {
        Wait-PreservedExports `
            $installDir $expectedInstallRoot $uninstallRegistration $exportHashes 15000 250
        foreach ($relative in $exportHashes.Keys) {
            [IO.File]::Delete((Join-Path $installDir $relative))
        }
        [IO.Directory]::Delete($installDir, $false)
    } else {
        Wait-UninstallCleanup $installDir $expectedInstallRoot $uninstallRegistration 15000 250
    }
}
Assert-DemoPreference 1
if ((Get-ItemPropertyValue -LiteralPath $preferences -Name upgradeSentinel) -cne
    'preserve-public-v391') {
    throw 'Upgrade uninstall did not preserve the unrelated preference.'
}
Write-Host "Verified hosted $nativeArchitecture public v3.9.1 to v$version upgrade and uninstall preservation"
