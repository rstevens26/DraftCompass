param([Parameter(Mandatory)][string] $Path)

$ErrorActionPreference = 'Stop'
& $env:DRAFTCOMPASS_SIGNTOOL sign /fd SHA256 /tr http://timestamp.acs.microsoft.com /td SHA256 `
    /dlib $env:DRAFTCOMPASS_SIGNING_DLIB /dmdf $env:DRAFTCOMPASS_SIGNING_METADATA $Path
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

[ordered]@{
    file = Split-Path -Leaf $Path
    sha256 = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
} | ConvertTo-Json -Compress | Add-Content -LiteralPath $env:DRAFTCOMPASS_INSTALLER_SIGNATURES
