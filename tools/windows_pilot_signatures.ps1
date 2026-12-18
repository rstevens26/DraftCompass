param(
    [Parameter(Mandatory)]
    [ValidateSet('Inventory', 'Catalog', 'Verify')]
    [string] $Stage,
    [Parameter(Mandatory)]
    [string] $Package,
    [Parameter(Mandatory)]
    [string] $Inventory,
    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9a-f]{40}$')]
    [string] $SourceCommit,
    [string] $ExpectedPublisher,
    [string] $Report,
    [string] $Version
)

$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $Package).FullName
$executable = 'DraftCompass.exe'
$binaries = @(Get-ChildItem -LiteralPath $root -Recurse -Force -File |
    Where-Object Extension -in '.exe', '.dll', '.pyd' |
    Sort-Object FullName)
$paths = @($binaries | ForEach-Object { [IO.Path]::GetRelativePath($root, $_.FullName) })
if ($executable -cnotin $paths) {
    throw "The package must contain $executable."
}

if ($Stage -eq 'Inventory') {
    $entries = for ($index = 0; $index -lt $binaries.Count; $index++) {
        $file = $binaries[$index]
        $path = $paths[$index]
        $signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
        switch ($signature.Status) {
            'NotSigned' { $kind = 'unsigned' }
            'Valid' {
                if (!$signature.TimeStamperCertificate) {
                    throw "$path has a vendor signature without a verified timestamp."
                }
                $kind = 'vendor'
            }
            default { throw "$path has an unverified signature ($($signature.Status))." }
        }
        if ($path -ceq $executable -and $kind -ne 'unsigned') {
            throw "$executable must come unsigned from the build."
        }
        [ordered]@{
            path = $path
            kind = $kind
            sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        }
    }
    $count = @($entries | Where-Object { $_.kind -eq 'unsigned' }).Count
    [ordered]@{ commit = $SourceCommit; binaries = @($entries) } |
        ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $Inventory -Encoding utf8
    $summary = "Signing inventory: $count new signatures and $($binaries.Count - $count) vendor-signed binaries."
    Write-Output $summary
    if ($env:GITHUB_STEP_SUMMARY) { $summary >> $env:GITHUB_STEP_SUMMARY }
    return
}

$inventoryData = Get-Content -LiteralPath $Inventory -Raw | ConvertFrom-Json
$entries = @($inventoryData.binaries)
if ($inventoryData.commit -cne $SourceCommit -or $entries.Count -ne $paths.Count) {
    throw 'The package inventory does not match this build.'
}
for ($index = 0; $index -lt $paths.Count; $index++) {
    if ($entries[$index].path -cne $paths[$index] -or $entries[$index].kind -cnotin 'unsigned', 'vendor') {
        throw "Unexpected entry for $($paths[$index]) in the inventory."
    }
}
if (@($entries | Where-Object { $_.path -ceq $executable })[0].kind -ne 'unsigned') {
    throw "The inventory must require a new signature for $executable."
}

if ($Stage -eq 'Catalog') {
    for ($index = 0; $index -lt $paths.Count; $index++) {
        $hash = (Get-FileHash -LiteralPath $binaries[$index].FullName -Algorithm SHA256).Hash
        if ($hash -cne $entries[$index].sha256) {
            throw "The input binary changed: $($paths[$index])."
        }
    }
    $entries | Where-Object { $_.kind -eq 'unsigned' } | ForEach-Object { $_.path } |
        Set-Content -LiteralPath (Join-Path $root 'signing-files.txt') -Encoding utf8
    return
}

if ([string]::IsNullOrWhiteSpace($ExpectedPublisher) -or [string]::IsNullOrWhiteSpace($Report) -or !$Version) {
    throw 'Verification requires the expected signing publisher, report path and pilot version.'
}
$sdk = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits/10/bin'
$signTool = Get-ChildItem -Path "$sdk/*/x64/signtool.exe" -File |
    Sort-Object { [version] $_.Directory.Parent.Name } -Descending | Select-Object -First 1
if (!$signTool) { throw 'The Windows SDK SignTool was not found.' }

$results = for ($index = 0; $index -lt $paths.Count; $index++) {
    $file = $binaries[$index]
    $entry = $entries[$index]
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    if ($entry.kind -eq 'vendor' -and $hash -cne $entry.sha256) {
        throw "The vendor-signed binary changed: $($entry.path)."
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
    if ($signature.Status -ne 'Valid' -or !$signature.TimeStamperCertificate) {
        throw "Missing valid timestamped signature for $($entry.path) ($($signature.Status))."
    }
    $publisher = $signature.SignerCertificate.Subject
    if ($entry.kind -eq 'unsigned' -and $publisher -cne $ExpectedPublisher) {
        throw "Unexpected publisher for $($entry.path): $publisher."
    }
    & $signTool.FullName verify /pa $file.FullName | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool verification failed for $($entry.path)."
    }
    [ordered]@{
        path = $entry.path
        sha256 = $hash
        publisher = $publisher
        signature = $entry.kind -eq 'vendor' ? 'vendor-preserved' : 'new'
    }
}
$signed = @($results | Where-Object { $_.signature -eq 'new' }).Count
[ordered]@{
    commit = $SourceCommit
    version = $Version
    unsignedBeforeSigning = @($entries | Where-Object { $_.kind -eq 'unsigned' }).Count
    signed = $signed
    vendorPreserved = $results.Count - $signed
    binaries = @($results)
} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $Report -Encoding utf8
