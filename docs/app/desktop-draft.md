# Desktop draft controller

The Phase F controller opens one saved draft on Windows 11 x64. It uses the exact workspace, draft ID and pinned pack passed at launch. The read-only Phase U pilot is still accessible through `--smoke`, or `--pilot` with an explicit saved draft.

```powershell
.\DraftCompass.exe --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' --pack 'C:\DraftCompass-local\datapack.sqlite'
```

The board shows all available ranked players when both filters are clear and five slots when a filter is active. It keeps the snapshot rank and marks the five recommendations where available. Select a player to see the scoring panel and open the confirmation dialog. Only the final Record pick button submits an anchored draft event. The next board replays the saved journal.

The local WebView2 host uses named JSON messages for board read, display acknowledgment and confirmation. This keeps the locked local document and its existing script policy while avoiding pywebview's evaluation-based callback path. Python owns the active draft session and the canonical payload associated with each display ID. Phase C checks pick number, owner, event sequence and retry identity. An OS lock prevents concurrent desktop instances from sharing a workspace.

The browser suite connects the desktop page to the real controller with synthetic SQLite. Packaging verifies both shells headlessly. Native Windows interaction, final layout and Narrator still depend on the staged desktop checks in Issue #48 and Phase F.
