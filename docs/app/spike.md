# DraftCompass Windows prototype

Phase U exercises the pick-1 layout in a Windows 11 x64 desktop window. The board reads a saved draft and its pinned data pack. Team and position filters and row selection work. Confirm is disabled. The pilot runs in the Microsoft Edge WebView2 Runtime already installed on Windows.

## Install and launch the signed pilot

1. On Windows 11 x64 with Smart App Control on, download `DraftCompass-<version>-Windows-x64-signed-installer` from the approved Windows spike package run through a browser. Extract the Actions artifact to get Setup, `SHA256.txt`, and `INSTALLER-VERIFICATION.json`.
2. Check the SHA-256 of `DraftCompass-<version>-Windows-x64-Setup.exe` against `SHA256.txt`. Check that Windows reports a valid signature for the publisher named in the verification report.
3. Run Setup as a standard user. It installs to `%LOCALAPPDATA%\Programs\DraftCompass` and adds **DraftCompass** to the Start menu. Keep Windows protections on. If Windows blocks Setup, record the message and the workflow run.
4. Open **DraftCompass** from the Start menu. The 0.3.0 pilot opens the fictional sample draft. Builds with the Drafts page open the local chooser. The `--smoke` launch option always opens the fictional sample. To test offline startup, disconnect networking before launching.
5. Use **Settings → Apps → Installed apps** to uninstall. Keep your real workspace and pinned pack outside the application directory.

To open your own saved draft, run the installed executable with your local workspace, pinned pack, and draft ID.

```powershell
& "$env:LOCALAPPDATA\Programs\DraftCompass\DraftCompass.exe" `
    --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' `
    --pack 'C:\DraftCompass-local\datapack.sqlite'
```

If the Windows window fails to open, record the signed workflow run and collect the `DraftCompass-startup-*.log` file named in the error dialog. The log records the startup stages, including WebView2 initialization and initial local navigation, and preserves the underlying exception. Successful launches also write a startup log in `%TEMP%`.

## Check the installed files

Run this PowerShell check before uninstalling. A clean install has zero files with a download marker. Compare the installed uninstaller's publisher with Setup's and record both signatures, the marker count, and the Start menu launch result. [Startup investigation](https://github.com/rstevens26/DraftCompass/issues/67) · [Installer acceptance](https://github.com/rstevens26/DraftCompass/issues/74)

```powershell
$app = Join-Path $env:LOCALAPPDATA 'Programs\DraftCompass'
$marked = @(Get-ChildItem -LiteralPath $app -File -Recurse -Force | Where-Object {
    Get-Item -LiteralPath $_.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue
})
"Files with a download marker: $($marked.Count)"
Get-ChildItem -LiteralPath $app -File -Filter 'unins*.exe' | ForEach-Object {
    Get-AuthenticodeSignature -LiteralPath $_.FullName |
        Select-Object Status, @{Name='Publisher'; Expression={$_.SignerCertificate.Subject}}
}
```

The signed and unsigned developer ZIP artifacts remain available for CI and development. They contain the fictional sample files, dependency notices and headless evidence. The signed developer ZIP also includes the binary signature report. Real workspaces and data packs are kept separately. A missing or mismatched pack requires the exact pack used when the saved draft was created.

## Pilot versions

The version comes from `pyproject.toml` and appears in the window title, Setup, artifact and ZIP names, and reports. The asset builder copies the installed package version into `spike-assets/version.txt`. The packaged title and self-test read this file even if older metadata directories remain. The self-test rejects a missing or malformed version. Packaging and upgrade checks compare the result with the expected build version. The first signed pilot was 0.1.0 and used the original, unversioned artifact name. When Rob tests a later pilot, tag its source commit `v<version>`. Increment the minor version for the next pilot and the patch version for a fix-only rebuild. Version 1.0.0 is the draft-day release in the project roadmap. [First signed pilot](https://github.com/rstevens26/DraftCompass/actions/runs/50206732242) · [Versioning decision](https://github.com/rstevens26/DraftCompass/issues/68)

## Check from source

On Windows, from the repo root with Python 3.12 x64 installed:

```powershell
python -m pip install '.[windows-spike]'
python tools/build_spike_assets.py build/spike-assets
python -m draftcompass.app --smoke
python -m draftcompass.app --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' --pack 'C:\DraftCompass-local\datapack.sqlite'
```

The asset builder takes a new directory. For headless verification on either Linux or Windows, run `python -m draftcompass.app --self-test`. The frozen executable writes its result to JSON with `--self-test --evidence PATH`. The reported preparation time covers loading and rendering the board to HTML. Visible startup time is a separate measurement.

## Request a signed pilot

After Azure identity validation, configure a Public Trust certificate profile in Microsoft Artifact Signing. Set up an Entra application with a federated credential for issuer `https://token.actions.githubusercontent.com` and audience `api://AzureADTokenExchange`. Use the exact subject shown under **Federated token details** in the **Authenticate to Azure with GitHub OIDC** step. DraftCompass uses the ID-based subject `repo:rstevens26@<owner-id>/DraftCompass@<repo-id>:environment:windows-signing`. For initial setup, use the repository owner ID and repository ID in Azure's GitHub Actions credential form. Grant the application the Artifact Signing Certificate Profile Signer role for the pilot profile where supported.

Create the `windows-signing` GitHub environment with deployment restricted to `main` and Rob as its required reviewer. Set these environment variables:

| Variable | Value |
| --- | --- |
| `SIGNING_AZURE_CLIENT_ID` | Entra application client ID |
| `SIGNING_AZURE_TENANT_ID` | Entra tenant ID |
| `SIGNING_AZURE_SUBSCRIPTION_ID` | Azure subscription ID |
| `SIGNING_ENDPOINT` | Region-specific Artifact Signing account endpoint |
| `SIGNING_ACCOUNT` | Artifact Signing account name |
| `SIGNING_CERTIFICATE_PROFILE` | Public Trust certificate profile name |
| `SIGNING_PUBLISHER_SUBJECT` | Exact Authenticode signer certificate subject for the profile, as reported by PowerShell's `SignerCertificate.Subject` |

Rob dispatches **Windows spike package** on `main` with **Request a signed fictional-data Windows installer from main** enabled. The packaging job reports the expected payload signature count before Rob personally approves the GitHub environment deployment. The installer verification report records the actual payload and compiler signature counts. GitHub Actions readers can download the signed artifact and see the validated publisher name. The artifact expires after seven days. [Signing decision](https://github.com/rstevens26/DraftCompass/issues/64)

The signing job signs the payload first and uses the pinned Inno Setup compiler to sign Setup and its generated uninstaller. After it clears Azure CLI credentials, it verifies Setup's signature, tests silent install and uninstall, compares the installed files to the signed payload, and runs the installed headless self-test with outbound network access blocked. Test processes receive no GitHub OIDC request token or URL. The native upgrade check follows a second approved installer. [Installer plan](https://github.com/rstevens26/DraftCompass/issues/74)

## Upgrade or recover an installation

Keep your workspace and data packs outside the installation directory. To replace a 0.3.0 pilot or a version the new Setup does not explicitly support, uninstall DraftCompass from **Installed apps**, then run the new Setup. If an in-place update is interrupted, uninstall the registered version and run the new Setup again. The interrupted update can already have removed obsolete program files. Preserve your workspaces, packs, and personal files during recovery.

Each installer after 0.3.0 needs `tools/windows-upgrades/<target-version>.json`. Use `previous_version: null`, `previous_paths: []`, and `remove: []` for a release that requires a clean reinstall. To support an in-place upgrade, copy the immediate prior managed release's version and paths from its signed installer artifact's `DraftCompass-<version>-payload.json` into `previous_version` and `previous_paths`. Set `remove` to the exact file paths that release shipped and the target drops. Commit the plan for review alongside the release version. Preserve the installer inventory with the release evidence before the workflow artifact expires.

Setup removes obsolete files first, then tries to remove their obsolete directories deepest first. It skips nonempty directories and checks the path and parents for reparse points. The optional `legacy_empty_dirs` list accepts only `_internal\draftcompass-0.4.0.dist-info`, which can remain empty after upgrading to 0.5.0. Include it in the 0.5.1 plan. An unrelated file in that folder survives the upgrade.

The Windows packaging check regenerates the removal list from both payloads and rejects a difference from the reviewed plan. Setup allows removals only for the specified prior version under the DraftCompass AppId and standard installation directory. The unsigned two-version fixture checks removed, replaced and added files, then forces an interruption after removals and checks clean-reinstall recovery. It verifies that empty metadata directories disappear and compares untracked files and external drafts byte for byte. It runs the installed self-test after upgrading and verifies that substituting a different valid version fails the external check. [Upgrade plan and approval](https://github.com/rstevens26/DraftCompass/issues/76)

## Windows pilot results

Record the installed application's results in Issue #48. The installer's CI evidence is in `INSTALLER-VERIFICATION.json`. [Windows pilot acceptance](https://github.com/rstevens26/DraftCompass/issues/48)

| Windows 11 x64 check | Result |
| --- | --- |
| Sample draft and own pinned draft both start offline. Record approximate time to a visible board. | Pending Windows desktop check |
| Own archive pack matches the ranked rows in `design/pick-01.html` at pick 1. | Pending Windows desktop check |
| Confirm stays visible at 768 × 600 and 125% scaling. Record usable window dimensions. | Pending Windows desktop check |
| Tab order is sensible and focus is visible. | Pending Windows desktop check |
| Narrator announces both filter names and a player row. | Pending Windows desktop check |
| Rob's layout approval. | Pending Windows desktop check |

## Phase G desktop timing

A desktop draft owns a verified, query-only memory copy of its pack until you go
back to Drafts or quit. Restore a missing pack before resuming. CLI calls still
open and verify the on-disk file each time.

Local timing evidence lives under the DraftCompass data directory in
`timing/<SHA-256 of draft ID>.jsonl`. Use a new practice draft for each mock.
Keep the log on this PC. It contains opaque session, display and sample IDs,
event numbers and timing fields, without names or paths. Each open or resume
has an open sample even when no new pick is entered.

Match each click to its terminal row by session and ID. Start is Unix time
in milliseconds. Paint and ready are elapsed milliseconds to the matching
board's second animation frame and to input readiness after acknowledgment.
The click row identifies the prior display and expected next sequence. The
ready row identifies the new display at that sequence. Retries stay within
the original sample. Count timeouts, failures and missing completions as over
the limit. Check the first 24 practice clicks for early warnings. For mock 1
sort the first 100 click results by paint latency and require the 95th to be
under 1000 ms. Inspect readiness delays separately. Incomplete evidence cannot
certify the mock. The synthetic browser regression reports timing on CI only
as a comparison, never as a substitute for the installed Windows test.

### Local backup and restore

Return to Drafts, choose **Back up**, then select a private local destination outside Git and synced folders. Keep the whole new DraftCompass-backup folder together. It contains names, the workspace, all pinned packs, a versioned manifest and a checksum. The checksums catch damage. Use only your own trusted copies. Separate timing logs, caller files, raw data and unpinned packs are outside this backup.

If the board format changed, Restore explicitly reports skipping that board comparison. File hashes, picks, rosters, available players and stored displays must still match.

On the other PC, choose **Restore**, select that backup folder, then choose a destination. The app verifies and replays every draft, compares picks, rosters, available players, boards and display history to the snapshot fingerprints, then opens a new DraftCompass-restored folder. To reopen later, select its workspace.sqlite. Keep the adjacent packs directory. Nothing is merged into an existing workspace. If interrupted, leave any .draftcompass-partial- folder alone and retry from the original backup.

### Practice with the offline caller

Use a fresh **practice** draft for each run. Return to Drafts before recording anything. Under Practice caller settings choose the mock and seed, then **Create caller** beside the saved draft. Double-click the generated HTML file to open it in a separate browser window. The page contains team and player names. Keep it and downloaded logs in a local folder outside Git and cloud sync. It has no connection to DraftCompass. Leave both windows visible so the browser can run its timers.

For an early speed check, save a partial caller log after 24 practice picks and use **Check log**. This reports the 23rd sorted time of the first 24 clicks. Start a fresh draft for the timed mock.

1. Resume the same empty practice draft. On the caller, choose a pace of 10–30 seconds and test a local voice with networking off. Confirm you heard it. Text-only practice is available without a voice. For Mock 2 a helper must read aloud if speech is unavailable, with the screen facing the helper.
2. Start the caller. Enter each pick in DraftCompass. On your turns, record the pick in DraftCompass first. Find the player in the caller and choose **I recorded this player**. The caller waits for you, including on consecutive turns. To reproduce a practice run reopen the same HTML and enter the same players. Use a new draft and caller file for a new measured run.
3. In Mock 1 use Other when prompted and take one planned break. After Mock 1 passes, use a different seed for Mock 2. Back up, restore, check the copy, disconnect the network and run on battery. No pauses. Use Repeat to reveal a spoken call. Handle the correction and take-back. Just before ending DraftCompass in Task Manager, mark the forced close in the caller. Keep the caller going. Reopen the same workspace and resume.
4. At completion save the local log from the caller. Return to Drafts on the same PC. Choose **Check log** beside that draft and select the JSON file. Keep the local timing log in place. The checker uses the desktop event history, display acknowledgments and caller clock. It compares effective picks including traded ownership, measures input readiness, and counts failed or unfinished clicks against the first 100. A repeat never restarts a turn clock.
5. Confirm physical conditions, spoken audibility, use of Other, roster and available-list correctness, absence of blocking problems, and willingness to use the app on draft day separately. Browser tests use synthetic voices and accelerated clocks. They cannot establish these conditions.

The browser asks before leaving an active run and, where local-file storage is available, retains the last log for that file's draft, mock and seed. Reopen the same HTML in the same browser profile and choose **Save previous log** before starting over. This recovers the evidence, not the running clock. If storage is unavailable, save the log periodically.

The checker warns about failed clicks, missing ready receipts and telling the caller before clicking Record. Failed clicks still count as over the limit for Mock 1 speed. If the log cannot establish that your board was ready within 15 seconds on a turn that counts, that turn fails. During forced-close recovery, turns are reported but exempt until the first catch-up or the two-minute limit.

The checker measures from the previous announcement's end to the next call's start, excluding speech, your turns and the planned break. A gap more than two seconds off pace triggers a warning. The mock fails the pace check if any 10 consecutive gaps average more than two seconds slower than the setting. At a 20-second pace, one 22.1-second gap among otherwise on-time calls passes with a warning. Ten in a row fail. A hidden caller window is logged and reported. Keep it visible to avoid browser timer throttling.
