# DraftCompass Windows prototype

Phase U exercises the pick-1 layout in a Windows 11 x64 desktop window. The board reads a saved draft and its pinned data pack. Team and position filters and row selection work. Confirm is disabled. The pilot runs in the Microsoft Edge WebView2 Runtime already installed on Windows.

## Run from the ZIP

1. For a Windows 11 PC with Smart App Control on, download `DraftCompass-<version>-Windows-x64-signed-pilot` from the approved Windows spike package run. PR and default manual builds produce `DraftCompass-<version>-Windows-x64-unsigned-pilot`. The artifact contains the application ZIP, SHA-256, size, dependency list and `SELF-TEST.json` with the packaged version and headless results. The signed artifact also includes `SIGNATURES.json` with the same version, the source commit, publishers and signature counts.
2. Compare the SHA-256 of `DraftCompass-<version>-Windows-x64.zip` with the value in `SHA256.txt`, then extract the ZIP and keep the entire `DraftCompass` folder together.
3. Disconnect networking and double-click `DraftCompass.exe` inside that folder. This opens the fictional sample draft, equivalent to `--smoke`.
4. To use your own saved draft, open PowerShell in that same folder and run the command below with your local files and draft ID.

```powershell
.\DraftCompass.exe --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' --pack 'C:\DraftCompass-local\datapack.sqlite'
```

If the Windows window fails to open, record the signed workflow run and collect the `DraftCompass-startup-*.log` file named in the error dialog. The log records the startup stages, including WebView2 initialization and initial local navigation, and preserves the underlying exception. Successful launches also write a startup log in `%TEMP%`.

For the #67 diagnostic, download the signed pilot through the browser, verify its checksum, extract it with Explorer to a fresh folder, and launch it with Smart App Control on. Keep the downloaded files as extracted for this first attempt. Record the artifact, the launch outcome and the last startup stage in #67 and #48. If Windows blocks the executable before it starts, record the Windows message instead.

For a separate retry of the verified signed pilot, use PowerShell's `Unblock-File -LiteralPath` on the exact verified ZIP and extract it again into a new folder. Record that result separately. [Startup investigation](https://github.com/rstevens26/DraftCompass/issues/67)

A missing or mismatched pack requires the exact pack used when the saved draft was created. The ZIP contains the fictional sample files and dependency notices in `Notices`.

## Pilot versions

The version comes from `pyproject.toml` and appears in the window title, artifact and ZIP names, and reports. The first signed pilot was 0.1.0 and used the original, unversioned artifact name. When Rob tests a later pilot, tag its source commit `v<version>`. Increment the minor version for the next pilot and the patch version for a fix-only rebuild. Version 1.0.0 is the draft-day release in the project roadmap. [First signed pilot](https://github.com/rstevens26/DraftCompass/actions/runs/50206732242) · [Versioning decision](https://github.com/rstevens26/DraftCompass/issues/68)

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

Dispatch **Windows spike package** on `main` with **Request a signed fictional-data pilot from main** enabled. The packaging job reports the expected signature count. Rob identifies the intended run in Issue [#64](https://github.com/rstevens26/DraftCompass/issues/64) or on his decision card and personally approves the GitHub environment deployment. Codex does not approve or rerun a signing deployment. GitHub Actions readers can download the signed artifact and see the validated publisher name. The artifact expires after seven days.

After signing, the job clears Azure CLI credentials, verifies every EXE, DLL and PYD after ZIP extraction, and runs the outbound-blocked headless self-test before upload. The self-test process receives no GitHub OIDC request token or URL. CI completion and the Smart App Control launch on a Windows 11 PC are recorded separately in Issue [#48](https://github.com/rstevens26/DraftCompass/issues/48).

## Windows pilot results

Record the unzipped application's results in Issue #48. The workflow's headless result is in `SELF-TEST.json`.

| Windows 11 x64 check | Result |
| --- | --- |
| Sample draft and own pinned draft both start offline. Record approximate time to a visible board. | Pending Windows desktop check |
| Own archive pack matches the ranked rows in `design/pick-01.html` at pick 1. | Pending Windows desktop check |
| Confirm stays visible at 768 × 600 and 125% scaling. Record usable window dimensions. | Pending Windows desktop check |
| Tab order is sensible and focus is visible. | Pending Windows desktop check |
| Narrator announces both filter names and a player row. | Pending Windows desktop check |
| Rob's layout approval. | Pending Windows desktop check |
