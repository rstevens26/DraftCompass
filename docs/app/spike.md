# DraftCompass Windows prototype

Phase U exercises the pick-1 layout in a Windows 11 x64 desktop window. The board reads a saved draft and its pinned data pack. Team and position filters and row selection work. Confirm is disabled. The pilot runs in the Microsoft Edge WebView2 Runtime already installed on Windows.

## Run from the ZIP

1. Download `DraftCompass-Windows-x64-pilot` from the Windows spike package workflow run. The artifact contains the application ZIP, SHA-256, size, dependency list and headless results.
2. Extract `DraftCompass-Windows-x64.zip` and keep the entire `DraftCompass` folder together. The executable is unsigned.
3. Disconnect networking and double-click `DraftCompass.exe` inside that folder. This opens the fictional sample draft, equivalent to `--smoke`.
4. To use your own saved draft, open PowerShell in that same folder and run the command below with your local files and draft ID.

```powershell
.\DraftCompass.exe --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' --pack 'C:\DraftCompass-local\datapack.sqlite'
```

If Windows reports a WebView2 error, repair Microsoft Edge WebView2 Runtime and retry. A missing or mismatched pack requires the exact pack used when the saved draft was created. The ZIP contains the fictional sample files and dependency notices in `Notices`.

## Check from source

On Windows, from the repo root with Python 3.12 x64 installed:

```powershell
python -m pip install '.[windows-spike]'
python tools/build_spike_assets.py build/spike-assets
python -m draftcompass.app --smoke
python -m draftcompass.app --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' --pack 'C:\DraftCompass-local\datapack.sqlite'
```

The asset builder takes a new directory. For headless verification on either Linux or Windows, run `python -m draftcompass.app --self-test`. The frozen executable writes its result to JSON with `--self-test --evidence PATH`. The reported preparation time covers loading and rendering the board to HTML. Visible startup time is a separate measurement.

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
