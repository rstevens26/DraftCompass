param(
    [Parameter(Mandatory)]
    [ValidateSet('Prepare', 'BuildSigned', 'CheckUnsignedUpgrade', 'CheckSigned')]
    [string] $Stage,
    [string] $Version,
    [string] $ExpectedPublisher
)

$ErrorActionPreference = 'Stop'
$payload = Join-Path $PWD 'dist/DraftCompass'
$build = Join-Path $PWD 'build/windows-installer'
$installerOutput = Join-Path $PWD 'installer'
$toolsDir = Join-Path $build 'tools'
$compiler = Join-Path $toolsDir 'InnoSetup/ISCC.exe'
$runLog = Join-Path $build 'compiler-signatures.jsonl'
$installFolder = Join-Path $env:LOCALAPPDATA 'Programs/DraftCompass'
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{09F308A1-0448-4C25-955D-46372A979D94}_is1'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'DraftCompass.lnk'
$processEnvironment = @{
    ACTIONS_ID_TOKEN_REQUEST_TOKEN = $null
    ACTIONS_ID_TOKEN_REQUEST_URL = $null
}
$silent = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')

function Get-VerifiedDownload($Url, $Path, $Hash) {
    Invoke-WebRequest -Uri $Url -OutFile $Path
    if ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ne $Hash) {
        throw "SHA-256 does not match the pinned value for $Path."
    }
}

function Invoke-PilotProcess($Path, $Arguments, $ExpectedExitCode = 0) {
    $process = Start-Process -FilePath $Path -ArgumentList $Arguments -Environment $processEnvironment -PassThru
    if (!$process.WaitForExit(90000)) {
        Stop-Process -Id $process.Id -Force
        throw "$Path exceeded the 90-second limit."
    }
    if ($process.ExitCode -ne $ExpectedExitCode) { throw "$Path exited with code $($process.ExitCode)." }
}

function Get-SetupPath($Output, $PilotVersion) {
    Join-Path $Output "DraftCompass-$PilotVersion-Windows-x64-Setup.exe"
}

function Write-UpgradeInputs($Source, $Output, $PilotVersion, $Reviewed) {
    New-Item -ItemType Directory -Force $Output | Out-Null
    $inputs = @()
    if ($Reviewed) { $inputs += @('--reviewed', $Reviewed) }
    $include = Join-Path $Output 'upgrade-plan.iss'
    $checks = Join-Path $Output 'upgrade-path-checks.iss'
    $inventory = Join-Path $Output "DraftCompass-$PilotVersion-payload.json"
    & python "$PSScriptRoot/windows_upgrade_plan.py" $Source $PilotVersion $include $checks $inventory @inputs
    if ($LASTEXITCODE -ne 0) { throw "An installer upgrade plan could not be verified for $PilotVersion." }
    @("-dUpgradePlan=$((Get-Item -LiteralPath $include).FullName)",
      "-dUpgradePathChecks=$((Get-Item -LiteralPath $checks).FullName)")
}

function Get-ReviewedUpgrade($PilotVersion) {
    $reviewed = Join-Path $PSScriptRoot "windows-upgrades/$PilotVersion.json"
    if (Test-Path -LiteralPath $reviewed -PathType Leaf) { $reviewed }
}

function Build-PilotSetup($Source, $Output, $PilotVersion, $CompilerOptions, $Reviewed) {
    New-Item -ItemType Directory -Force $Output | Out-Null
    $inputsFolder = Join-Path $build "inputs/$(Split-Path -Leaf $Output)"
    $upgradeInputs = Write-UpgradeInputs $Source $inputsFolder $PilotVersion $Reviewed
    $compilerOutput = & $compiler '--quiet-progress' "--output-dir=$Output" "-dPayloadPath=$Source" `
        "-dPilotVersion=$PilotVersion" @upgradeInputs @CompilerOptions "$PSScriptRoot/windows_pilot.iss" 2>&1
    $compilerOutput | Out-Host
    if ($LASTEXITCODE -ne 0) {
        $errorSummary = ($compilerOutput | Select-Object -Last 8) -join ' '
        throw "Inno Setup could not compile version $PilotVersion. $errorSummary"
    }
    (Get-Item -LiteralPath (Get-SetupPath $Output $PilotVersion)).FullName
}

function Find-SignTool {
    $sdk = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits/10/bin'
    $tool = Get-ChildItem -Path "$sdk/*/x64/signtool.exe" -File |
        Sort-Object { [version] $_.Directory.Parent.Name } -Descending | Select-Object -First 1
    if (!$tool) { throw 'The Windows SDK SignTool was not found.' }
    $tool.FullName
}

function Assert-SignedInstallerFile($Path, $SignTool) {
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne 'Valid' -or !$signature.TimeStamperCertificate -or
        $signature.SignerCertificate.Subject -cne $ExpectedPublisher) {
        throw "Missing valid timestamped signature for the expected publisher on $Path."
    }
    & $SignTool verify /pa $Path | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "SignTool verification failed for $Path." }
}

function Get-PayloadHashes($Folder) {
    $files = [ordered]@{}
    foreach ($file in Get-ChildItem -LiteralPath $Folder -Recurse -File -Force | Sort-Object FullName) {
        $relative = [IO.Path]::GetRelativePath($Folder, $file.FullName)
        $files[$relative] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    }
    $files
}

function Assert-Payload($Expected, $Actual) {
    if ($Expected.Count -ne $Actual.Count) { throw 'The installed payload has an unexpected file count.' }
    foreach ($name in $Expected.Keys) {
        if ($Expected[$name] -cne $Actual[$name]) { throw "The installed payload differs at $name." }
    }
}

function Assert-UserFiles($Folder, $Original) {
    Assert-Payload $Original (Get-PayloadHashes $Folder)
}

function Read-InstalledUninstaller {
    $entries = @(Get-ChildItem -LiteralPath $installFolder -File -Filter 'unins*.exe' |
        Where-Object { $_.Name -match '^unins\d{3}\.exe$' })
    if ($entries.Count -ne 1) { throw 'Expected exactly one generated Inno Setup uninstaller.' }
    $entries[0]
}

function Assert-InstalledPayload($Source, $InstalledVersion, $UntrackedFiles = @{}) {
    $uninstaller = Read-InstalledUninstaller
    $installed = Get-PayloadHashes $installFolder
    foreach ($name in @(Get-ChildItem -LiteralPath $installFolder -File -Filter "$($uninstaller.BaseName).*")) {
        if ($name.Extension -notin '.exe', '.dat', '.msg') { throw "Unexpected installer metadata $($name.Name)." }
        $installed.Remove($name.Name)
    }
    foreach ($name in $UntrackedFiles.Keys) {
        if ($installed[$name] -cne $UntrackedFiles[$name]) { throw "An untracked file changed: $name." }
        $installed.Remove($name)
    }
    Assert-Payload (Get-PayloadHashes $Source) $installed
    $registration = Get-ItemProperty -LiteralPath $uninstallKey
    if ($registration.DisplayVersion -cne $InstalledVersion -or !(Test-Path -LiteralPath $shortcut)) {
        throw 'The installed version or Start menu shortcut does not match the pilot.'
    }
    foreach ($file in Get-ChildItem -LiteralPath $installFolder -Recurse -File -Force) {
        if (Get-Item -LiteralPath $file.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue) {
            throw "An installed file has a download marker: $($file.FullName)."
        }
    }
}

function Invoke-InstalledSelfTest($ExpectedVersion) {
    $exe = Join-Path $installFolder 'DraftCompass.exe'
    $evidencePath = Join-Path $build 'installed-self-test.json'
    if (Test-Path -LiteralPath $evidencePath) { Remove-Item -LiteralPath $evidencePath }
    $rule = New-NetFirewallRule -DisplayName 'DraftCompass installed self-test outbound block' -Direction Outbound -Program $exe -Action Block
    try {
        Invoke-PilotProcess $exe @('--self-test', '--evidence', ('"' + $evidencePath + '"'))
        $evidence = Get-Content -LiteralPath $evidencePath -Raw | ConvertFrom-Json
        if ($evidence.status -ne 'passed') { throw 'The installed self-test failed.' }
        if ($evidence.version -cne $ExpectedVersion) {
            throw "Installed version mismatch: expected $ExpectedVersion, got $($evidence.version)."
        }
        return $evidence
    } finally {
        Remove-NetFirewallRule -Name $rule.Name
    }
}

function Test-WrongInstalledVersion($ExpectedVersion, $WrongVersion) {
    $file = Join-Path $installFolder '_internal/spike-assets/version.txt'
    $originalBytes = [IO.File]::ReadAllBytes($file)
    try {
        Set-Content -LiteralPath $file -Encoding ascii -NoNewline -Value $WrongVersion
        Invoke-InstalledSelfTest $ExpectedVersion | Out-Null
        throw 'The external check accepted an incorrect bundled version.'
    } catch {
        if ($_.Exception.Message -cne "Installed version mismatch: expected $ExpectedVersion, got $WrongVersion.") {
            throw
        }
    } finally {
        [IO.File]::WriteAllBytes($file, $originalBytes)
    }
}

function Get-InstallPaths {
    foreach ($path in $installFolder, $uninstallKey, $shortcut) {
        if (Test-Path -LiteralPath $path) { $path }
    }
}

function Get-RemainingInstallPaths($UntrackedFiles) {
    Get-InstallPaths | Where-Object { $_ -ne $installFolder -or !$UntrackedFiles.Count }
    if ($UntrackedFiles.Count -and (Test-Path -LiteralPath $installFolder)) {
        $remaining = Get-PayloadHashes $installFolder
        foreach ($name in $remaining.Keys) {
            if (!$UntrackedFiles.Contains($name)) { Join-Path $installFolder $name }
        }
    }
}

function Wait-PilotUninstall($Uninstaller, $UntrackedFiles = @{}) {
    Invoke-PilotProcess $Uninstaller $silent
    # Inno may hand off to a temporary process when it uninstalls its own EXE.
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt 45) {
        $remaining = @(Get-RemainingInstallPaths $UntrackedFiles)
        if (!$remaining.Count) {
            if ($UntrackedFiles.Count) { Assert-UserFiles $installFolder $UntrackedFiles }
            return
        }
        Start-Sleep -Milliseconds 400
    }
    $remaining = @(Get-RemainingInstallPaths $UntrackedFiles)
    if ($remaining.Count) { throw "Installer-owned paths survived uninstall: $($remaining -join ', ')." }
}

function Add-TestDownloadMarker($Setup) {
    Set-Content -LiteralPath $Setup -Stream Zone.Identifier -Encoding ascii -Value @('[ZoneTransfer]', 'ZoneId=3')
    if ((Get-Content -LiteralPath $Setup -Stream Zone.Identifier) -notcontains 'ZoneId=3') {
        throw 'Setup did not retain the test download marker.'
    }
}

if ($Stage -eq 'Prepare') {
    New-Item -ItemType Directory -Force $toolsDir | Out-Null
    $inno = Join-Path $toolsDir 'innosetup-7.1.1-x64.exe'
    Get-VerifiedDownload 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe' `
        $inno '8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0'
    Invoke-PilotProcess $inno ($silent + @('/SP-', ('/DIR="' + (Split-Path -LiteralPath $compiler) + '"')))
    if (!(Test-Path -LiteralPath $compiler)) { throw 'Inno Setup did not install the expected compiler.' }
    $license = Join-Path $payload 'Notices/Inno-Setup.txt'
    Get-VerifiedDownload 'https://raw.githubusercontent.com/jrsoftware/issrc/2527da77ff7983514f535d19391a748c5d898336/license.txt' `
        $license '2e5346868c2a18434489824e11d65c3031620f792fefc415d05f19cd441abf5c'
    return
}

if (!$Version) { throw 'The installed DraftCompass package version is required.' }

if ($Stage -eq 'BuildSigned') {
    $client = Join-Path $toolsDir 'artifact-signing-client.zip'
    Get-VerifiedDownload 'https://api.nuget.org/v3-flatcontainer/microsoft.artifactsigning.client/1.0.128/microsoft.artifactsigning.client.1.0.128.nupkg' `
        $client '74bd7d27e6ce1051409c38d9b46bc8df0400ecd643d51ffbf2ac00869061e40b'
    $clientFolder = Join-Path $toolsDir 'artifact-signing-client'
    Expand-Archive -LiteralPath $client -DestinationPath $clientFolder
    $metadata = Join-Path $build 'artifact-signing.json'
    @{
        Endpoint = $env:SIGNING_ENDPOINT
        CodeSigningAccountName = $env:SIGNING_ACCOUNT
        CertificateProfileName = $env:SIGNING_CERTIFICATE_PROFILE
        ExcludeCredentials = @(
            'EnvironmentCredential', 'WorkloadIdentityCredential', 'ManagedIdentityCredential',
            'SharedTokenCacheCredential', 'VisualStudioCredential', 'VisualStudioCodeCredential',
            'AzurePowerShellCredential', 'AzureDeveloperCliCredential', 'InteractiveBrowserCredential'
        )
    } | ConvertTo-Json | Set-Content -LiteralPath $metadata -Encoding utf8
    $env:DRAFTCOMPASS_SIGNTOOL = Find-SignTool
    $env:DRAFTCOMPASS_SIGNING_DLIB = Join-Path $clientFolder 'bin/x64/Azure.CodeSigning.Dlib.dll'
    $env:DRAFTCOMPASS_SIGNING_METADATA = $metadata
    $env:DRAFTCOMPASS_INSTALLER_SIGNATURES = $runLog
    $backend = (Get-Command pwsh.exe).Source
    $callback = '-sartifactSigning=$q{0}$q -NoProfile -NonInteractive -File $q{1}$q $f' -f `
        $backend, "$PSScriptRoot/sign_windows_installer_file.ps1"
    Build-PilotSetup $payload $installerOutput $Version @('-dSignPilot', $callback) (Get-ReviewedUpgrade $Version) | Out-Host
    Copy-Item -LiteralPath (Join-Path $build "inputs/installer/DraftCompass-$Version-payload.json") -Destination $installerOutput
    return
}

# These checks run on disposable CI runners. Refuse to modify an existing install.
$existing = @(Get-InstallPaths)
if ($existing.Count) { throw "Refusing to replace an existing install at $($existing -join ', ')." }
$userFiles = Join-Path $build 'user-files'
New-Item -ItemType Directory $userFiles | Out-Null
Copy-Item -LiteralPath @(
    (Join-Path $payload '_internal/spike-assets/demo-workspace.sqlite'),
    (Join-Path $payload '_internal/spike-assets/demo-pack.sqlite')
) -Destination $userFiles
$original = Get-PayloadHashes $userFiles
$setupArguments = $silent + @('/SP-')

if ($Stage -eq 'CheckUnsignedUpgrade') {
    Write-UpgradeInputs $payload (Join-Path $build 'release-check') $Version (Get-ReviewedUpgrade $Version) | Out-Null
    $fixture = Join-Path $build 'upgrade-fixture'
    Copy-Item -LiteralPath $payload -Destination $fixture -Recurse
    $fixtureFile = Join-Path $fixture 'upgrade-fixture.txt'
    $removedFile = Join-Path $fixture 'obsolete-fixture.txt'
    $addedFile = Join-Path $fixture 'new-fixture.txt'
    Set-Content -LiteralPath $fixtureFile 'first'
    Set-Content -LiteralPath $removedFile 'obsolete'
    # Use the real build for the target, with a synthetic older installation.
    $priorVersion = '0.4.1'
    $upgradeVersion = $Version
    $versionFile = '_internal/spike-assets/version.txt'
    Set-Content -LiteralPath (Join-Path $fixture $versionFile) -Encoding ascii -NoNewline -Value $priorVersion
    $oldMetadata = "_internal\draftcompass-$priorVersion.dist-info"
    $keptMetadata = '_internal\draftcompass-0.3.9.dist-info'
    $legacy = '_internal\draftcompass-0.4.0.dist-info'
    foreach ($folder in $oldMetadata, $keptMetadata) {
        $directory = Join-Path $fixture $folder
        New-Item -ItemType Directory -Path $directory | Out-Null
        Set-Content -LiteralPath (Join-Path $directory 'METADATA') -Value 'obsolete'
    }
    $baseline = Join-Path $build 'baseline.json'
    $reviewed = Join-Path $build 'upgrade.json'
    @{ previous_version = $null; previous_paths = @(); remove = @() } |
        ConvertTo-Json | Set-Content -LiteralPath $baseline
    $first = Build-PilotSetup $fixture (Join-Path $build 'first') $priorVersion @('--no-signing') $baseline
    Add-TestDownloadMarker $first
    Invoke-PilotProcess $first $setupArguments
    Assert-InstalledPayload $fixture $priorVersion
    Assert-UserFiles $userFiles $original

    $untracked = Join-Path $installFolder 'personal notes.txt'
    Set-Content -LiteralPath $untracked 'This file does not belong to the installer.'
    $untrackedFiles = @{ (Split-Path -Leaf $untracked) = (Get-FileHash -LiteralPath $untracked).Hash }
    $personal = "$keptMetadata\keep.txt"
    $personalPath = Join-Path $installFolder $personal
    Set-Content -LiteralPath $personalPath -Value 'This file must survive the upgrade.'
    $untrackedFiles[$personal] = (Get-FileHash -LiteralPath $personalPath).Hash
    New-Item -ItemType Directory -Path (Join-Path $installFolder $legacy) | Out-Null
    $priorFiles = (Get-Content -LiteralPath (Join-Path $build "inputs/first/DraftCompass-$priorVersion-payload.json") -Raw | ConvertFrom-Json).paths
    @{
        previous_version = $priorVersion
        previous_paths = $priorFiles
        remove = @('obsolete-fixture.txt', "$oldMetadata\METADATA", "$keptMetadata\METADATA")
        legacy_empty_dirs = @($legacy)
    } | ConvertTo-Json | Set-Content -LiteralPath $reviewed
    foreach ($folder in $oldMetadata, $keptMetadata) {
        $directory = Join-Path $fixture $folder
        Remove-Item -LiteralPath (Join-Path $directory 'METADATA')
        [IO.Directory]::Delete($directory)
    }
    $installedRemoved = Join-Path $installFolder 'obsolete-fixture.txt'
    $installedAdded = Join-Path $installFolder 'new-fixture.txt'
    $installedReplaced = Join-Path $installFolder 'upgrade-fixture.txt'
    Copy-Item -LiteralPath (Join-Path $payload $versionFile) -Destination (Join-Path $fixture $versionFile) -Force
    Remove-Item -LiteralPath $removedFile
    Set-Content -LiteralPath $addedFile 'added'
    Set-Content -LiteralPath $fixtureFile 'second'
    $second = Build-PilotSetup $fixture (Join-Path $build 'second') $upgradeVersion @('--no-signing') $reviewed
    Add-TestDownloadMarker $second
    Invoke-PilotProcess $second $setupArguments
    Assert-InstalledPayload $fixture $upgradeVersion $untrackedFiles
    if (Test-Path -LiteralPath $installedRemoved) { throw 'An omitted installer-owned file survived upgrade.' }
    foreach ($folder in $oldMetadata, $legacy) {
        if (Test-Path -LiteralPath (Join-Path $installFolder $folder)) {
            throw "An empty metadata folder survived upgrade: $folder."
        }
    }
    Invoke-InstalledSelfTest $Version | Out-Null
    Test-WrongInstalledVersion $Version $priorVersion
    Assert-InstalledPayload $fixture $upgradeVersion $untrackedFiles
    Assert-UserFiles $userFiles $original
    Wait-PilotUninstall (Read-InstalledUninstaller).FullName $untrackedFiles

    Invoke-PilotProcess $first $setupArguments
    $interrupted = Build-PilotSetup $fixture (Join-Path $build 'interrupted') $upgradeVersion `
        @('--no-signing', '-dInterruptUpgradeFixture') $reviewed
    Invoke-PilotProcess $interrupted $setupArguments 73
    if ((Test-Path -LiteralPath $installedRemoved) -or (Test-Path -LiteralPath $installedAdded) -or
        (Get-Content -LiteralPath $installedReplaced) -cne 'first' -or
        (Get-ItemProperty -LiteralPath $uninstallKey).DisplayVersion -cne $priorVersion) {
        throw 'The interrupted installer did not leave the expected pre-copy state.'
    }
    Assert-UserFiles $userFiles $original
    Wait-PilotUninstall (Read-InstalledUninstaller).FullName $untrackedFiles
    Invoke-PilotProcess $second $setupArguments
    Assert-InstalledPayload $fixture $upgradeVersion $untrackedFiles
    Wait-PilotUninstall (Read-InstalledUninstaller).FullName $untrackedFiles
    Assert-UserFiles $userFiles $original
    Write-Output 'Unsigned fixture passed exact-file upgrade, interrupted setup recovery, and user-file preservation.'
    return
}

if ([string]::IsNullOrWhiteSpace($ExpectedPublisher)) { throw 'The signed check requires the expected publisher.' }
$signTool = Find-SignTool
$setup = Get-Item -LiteralPath (Get-SetupPath $installerOutput $Version)
$markedSetup = Join-Path $build $setup.Name
Copy-Item -LiteralPath $setup.FullName -Destination $markedSetup
Add-TestDownloadMarker $markedSetup
Assert-SignedInstallerFile $markedSetup $signTool
Invoke-PilotProcess $markedSetup $setupArguments
Assert-InstalledPayload $payload $Version
Assert-UserFiles $userFiles $original
$uninstaller = Read-InstalledUninstaller
Assert-SignedInstallerFile $uninstaller.FullName $signTool

$signatureReport = Get-Content -LiteralPath pilot/SIGNATURES.json -Raw | ConvertFrom-Json
foreach ($entry in $signatureReport.binaries) {
    $installedFile = Join-Path $installFolder $entry.path
    if ((Get-FileHash -LiteralPath $installedFile -Algorithm SHA256).Hash -ne $entry.sha256 -or
        (Get-AuthenticodeSignature -LiteralPath $installedFile).Status -ne 'Valid') {
        throw "The installed signed binary differs from the signing report: $($entry.path)."
    }
}
$evidence = Invoke-InstalledSelfTest $Version
Wait-PilotUninstall $uninstaller.FullName
Assert-UserFiles $userFiles $original

$signatures = @(Get-Content -LiteralPath $runLog | ForEach-Object { ConvertFrom-Json -InputObject $_ })
if ($signatures.Count -lt 2) { throw 'Expected compiler signatures for setup and uninstaller.' }
$hash = (Get-FileHash -LiteralPath $setup.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  $($setup.Name)" | Set-Content -LiteralPath (Join-Path $installerOutput 'SHA256.txt')
[ordered]@{
    commit = $env:GITHUB_SHA
    version = $Version
    publisher = $ExpectedPublisher
    setupSha256 = $hash
    compilerSignatures = $signatures.Count
    payloadSignatures = $signatureReport.signed
    vendorPreserved = $signatureReport.vendorPreserved
    setupTestZone = 3
    installedMarkedFiles = 0
    install = 'passed'
    uninstall = 'passed'
    externalUserData = 'unchanged'
    installedSelfTest = $evidence
} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $installerOutput 'INSTALLER-VERIFICATION.json')
