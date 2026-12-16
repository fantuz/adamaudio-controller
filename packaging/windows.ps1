# Compile both per-user installers from the release ZIPs using Inno Setup 6.3+.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$versionFile = Join-Path $root 'adamcontroller\__init__.py'
$version = & python -c "import runpy,sys; print(runpy.run_path(sys.argv[1])['__version__'])" $versionFile
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') {
    throw 'Cannot read the desktop release version.'
}

$compiler = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue
if ($compiler) {
    $iscc = $compiler.Source
} else {
    $iscc = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6\ISCC.exe'
    if (!(Test-Path -LiteralPath $iscc -PathType Leaf)) {
        throw 'Install Inno Setup 6.3+ and put ISCC.exe on PATH.'
    }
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
$targets = @{
    arm64  = @{ Inno = 'arm64'; Machine = 0xAA64 }
    x86_64 = @{ Inno = 'x64compatible'; Machine = 0x8664 }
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
    foreach ($file in '_internal\LICENSE', '_internal\licenses\Versions.txt') {
        if (!(Test-Path -LiteralPath (Join-Path $payload $file) -PathType Leaf)) {
            throw "Missing $file in $zip"
        }
    }
    & $iscc /Q "/DAppRelease=$version" "/DTargetArch=$($targets[$arch].Inno)" `
        "/DOutputFolder=$output" "/DArchiveName=$name" "/DPayload=$payload" $scriptFile
    $installer = Join-Path $output "$name-setup.exe"
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $installer -PathType Leaf)) {
        throw "Failed to compile $installer"
    }
    Write-Host "Built $installer"
}

# Never run setup on a developer's machine or a persistent self-hosted runner.
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:RUNNER_OS -ne 'Windows' -or $env:RUNNER_ARCH -ne 'X64') {
    return
}

function Invoke-InstallerCheck([string]$Program, [string[]]$Arguments) {
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "$Program exited with code $($process.ExitCode)" }
}

$installDir = Join-Path $env:RUNNER_TEMP ('adam-controller-smoke-' + [Guid]::NewGuid().ToString('N'))
$setup = Join-Path $output "ADAM-Controller-$version-windows-x86_64-setup.exe"
$gui = Join-Path $installDir 'ADAM Controller.exe'
$cli = Join-Path $installDir 'adamctl.exe'
$uninstall = Join-Path $installDir 'unins000.exe'
$silent = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
$previousPlatform = $env:QT_QPA_PLATFORM
try {
    Invoke-InstallerCheck $setup ($silent + @(
        '/NOICONS', '/NOCLOSEAPPLICATIONS', '/NORESTARTAPPLICATIONS', ('/DIR="{0}"' -f $installDir)
    ))
    if (!(Test-Path -LiteralPath $uninstall -PathType Leaf)) { throw 'Missing uninstaller.' }
    $env:QT_QPA_PLATFORM = 'offscreen'
    Invoke-InstallerCheck $gui @('--smoke-test')
    $reported = & $cli --version
    if ($LASTEXITCODE -ne 0 -or $reported -ne $version) { throw 'Installed CLI version mismatch.' }
} finally {
    $env:QT_QPA_PLATFORM = $previousPlatform
    if (Test-Path -LiteralPath $uninstall -PathType Leaf) {
        Invoke-InstallerCheck $uninstall $silent
    }
}
if ((Test-Path -LiteralPath $gui) -or (Test-Path -LiteralPath $cli)) {
    throw 'Uninstall left installed executables behind.'
}
Write-Host "Verified x64 install, GUI, CLI and uninstall for $version"
