param(
    [Parameter(Mandatory)]
    [ValidateSet('Zip', 'SelfTest')]
    [string] $Stage,
    [Parameter(Mandatory)]
    [string] $Version,
    [string] $Inventory,
    [string] $ExpectedPublisher
)

$ErrorActionPreference = 'Stop'
$zipName = "DraftCompass-$Version-Windows-x64.zip"
$zip = Join-Path 'pilot' $zipName
if ($Stage -eq 'Zip') {
    New-Item -ItemType Directory -Force pilot | Out-Null
    Compress-Archive -Path dist/DraftCompass -DestinationPath $zip
    $hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLowerInvariant()
    "$hash  $zipName" | Set-Content pilot/SHA256.txt
    $length = (Get-Item $zip).Length
    "ZIP size: $length bytes" | Set-Content pilot/SIZE.txt
    Copy-Item dist/DraftCompass/Notices/DEPENDENCIES.txt pilot/DEPENDENCIES.txt
    return
}

$hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLowerInvariant()
if ((Get-Content -LiteralPath pilot/SHA256.txt -Raw).Trim() -cne "$hash  $zipName") {
    throw 'The pilot ZIP failed its SHA-256 check.'
}
Expand-Archive -Path $zip -DestinationPath build/unzipped
if ($Inventory) {
    & "$PSScriptRoot/windows_pilot_signatures.ps1" -Stage Verify -Package build/unzipped/DraftCompass `
        -Inventory $Inventory -SourceCommit $env:GITHUB_SHA -ExpectedPublisher $ExpectedPublisher `
        -Report pilot/SIGNATURES.json -Version $Version
}
$exe = (Get-Item build/unzipped/DraftCompass/DraftCompass.exe).FullName
$evidence = Join-Path $PWD 'pilot/SELF-TEST.json'
$rule = New-NetFirewallRule -DisplayName 'DraftCompass spike self-test outbound block' `
    -Direction Outbound -Program $exe -Action Block
try {
    $childEnvironment = @{
        ACTIONS_ID_TOKEN_REQUEST_TOKEN = $null
        ACTIONS_ID_TOKEN_REQUEST_URL = $null
    }
    $process = Start-Process -FilePath $exe `
        -ArgumentList @('--self-test', '--evidence', ('"' + $evidence + '"')) `
        -Environment $childEnvironment -PassThru
    if (!$process.WaitForExit(60000)) {
        Stop-Process -Id $process.Id -Force
        throw 'Headless self-test exceeded 60 seconds.'
    }
    if ($process.ExitCode -ne 0) {
        throw "Headless self-test exited $($process.ExitCode)."
    }
    $selfTest = Get-Content -LiteralPath $evidence -Raw
    if (($selfTest | ConvertFrom-Json).version -cne $Version) {
        throw 'The packaged application version does not match the ZIP version.'
    }
    Write-Output $selfTest
} finally {
    Remove-NetFirewallRule -Name $rule.Name
}
Get-Content pilot/SIZE.txt,pilot/SHA256.txt,pilot/DEPENDENCIES.txt,pilot/SELF-TEST.json >> $env:GITHUB_STEP_SUMMARY
