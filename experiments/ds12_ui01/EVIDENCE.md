# DS-12-UI01 evidence (S-UI1a–e)

Single development machine, one run per measurement unless stated, synthetic data. Every number below is
backed by `evidence/*.json`. Evidence classes: **[A]** automated, **[H]** human-observed, **[M]** measured.
Nothing here is an ADR decision. No fixed pass thresholds were invented.

## Environment (recorded, no host inventory)

CPython 3.12.16 (MSC v.1944, AMD64, managed runtime, unmodified; SQLite not used). Windows 11. PySide6_Essentials 6.12.1 +
shiboken6 6.12.1 (Qt 6.12.1), installed only into throw-away venvs outside the repository. Display actually present:
**1 monitor, Qt device-pixel ratio 2.0 (200 % scaling), 1600×1000 logical px**, 60 Hz. No global setting was changed.

## Summary

| Check | Result |
|---|---|
| S-UI1a Chinese input | **PARTIAL.** Automated Unicode, paste, synthetic key and synthetic IME-event tests pass [A]. Human Windows-IME interaction: **NOT_RUN** (owner procedure in README). |
| S-UI1b High DPI | **PASS at the one real condition (200 %, one monitor)**; 100 % and 150 % only as Qt process-level emulation; no OS 100/150 %, no multi-monitor, no monitor move. |
| S-UI1c Model/View + background IO | **Measured, no UI-thread stall observed above ~4.7 ms from IO alone**; numbers below. |
| S-UI1d Offline non-admin install | **PARTIAL.** Fresh-venv, local-wheel-only, hash-locked install passed with negative controls. Clean Windows account / network-disabled machine **not run**. |
| S-UI1e Component and licence inventory | **Inventory complete; no GPL-only component is loaded or required by the Widgets scope. But the unmodified wheel contains GPL-only Qt libraries and GPL tools, and no LGPL text, so redistribution needs a pruning and notices step (open items below).** |

Recommendation: **PySide6 CONDITIONALLY PREFERRED — specific checks remain** (human IME, clean-account offline install,
OS-level scale/monitor checks, licence packaging). No concrete failure was found that justifies a fallback evaluation.

## S-UI1a — Chinese input

Automated [A] (27 tests, offscreen and on the real `windows` platform, all pass; code in `tests/`):
- Mixed CJK / Latin / µ μ λ Å Å (precomposed and combining) / super- and subscripts / full-width / emoji incl. ZWJ sequence / NBSP / U+2028 / tab round-trip **byte-for-byte** through `setPlainText`, paste (`insertFromMimeData`) and the mock `save_note` (UTF-8 bytes and SHA-256 compared). A lone surrogate is rejected with an error, never replaced.
- Synthetic `QInputMethodEvent` sequence (preedit → commit, preedit → cancel → commit) leaves exactly the committed text; preedit is not stored. **This simulates the event stream; it is not the Windows IME.**
- The editor advertises input-method support (`WA_InputMethodEnabled`, `ImEnabled`). Precondition only.

Findings that affect design:
1. `QPlainTextEdit.toPlainText()` silently turns NBSP (U+00A0) into a space and U+2028/2029 into `\n`. The spike therefore stores `document().toRawText()` with U+2029 → `\n` (`NoteEdit.note_text`). Remaining normalization, asserted in tests: **CR and CRLF become `\n`; a literal U+2029 becomes `\n`.** Exact byte-for-byte storage of such characters is not possible through the editor and must be a documented contract.
2. **Test-tool defect:** with PySide6 6.12.1 on Windows, `QTest.keyClicks()` with a non-Latin-1 character (e.g. `λ`, `中`) terminates the interpreter without a Python traceback, and `QTest.keyClick("µ")` delivers mojibake (`Â`). Tests inject `QKeyEvent` with text instead. Not a widget defect, but `QTest` key helpers must not be used for CJK/scientific text.

Human IME [H]: **NOT_RUN.** A Chinese IME is configured for the user account, but I cannot drive or observe it. Owner procedure: README.

## S-UI1b — High DPI

Conditions actually exercised ([M] `evidence/dpi.json`; programmatic clipping check on controls, headers and columns, plus visual inspection of widget grabs):

| Condition | Real? | Result |
|---|---|---|
| Windows 200 %, 1 monitor (Qt DPR 2.0) | **yes (actual OS condition)** | Text and controls crisp (no bitmap-scaled text), CJK and µ λ Å ⁻¹ ₂ glyphs render; no clipped controls or headers; no elided cells in the visible rows. |
| Qt DPR 1.0 (`QT_SCALE_FACTOR=0.5`) | emulation, process-level only | No clipped controls. At the 1280 px default window the list pane must scroll horizontally to reach Date/Source (visual inspection). |
| Qt DPR 1.5 (`QT_SCALE_FACTOR=0.75`) | emulation, process-level only | No clipped controls; same horizontal-scroll limitation. |

Not exercised: OS-level 100 % or 150 %, any second monitor, moving the window between monitors, accessibility font scaling.
Cosmetic: the evidence table's last (SHA-256) column and its Source cells are truncated at the default width (scrollable). Column widths derive from `QFontMetrics`, so they follow font and DPI. An initial layout elided ID/Kind/Status/Date; found by inspection, fixed, and now covered by the programmatic column check.

## S-UI1c — Model/View and background IO ([M] `evidence/launch.json`, `evidence/interactive.json`)

Method: real `windows` platform and visible window. Interactions are **scripted inside the process** (synthetic `QKeyEvent`, scrollbar moves, `selectRow`, header sort indicator, filter text), not human input. Each step includes the repaint it triggers. UI-thread stall = gap between ticks of a 5 ms precise-timer heartbeat on the UI thread minus 5 ms. Service calls run on one service worker thread; the 256 MiB write+fsync+read+SHA-256 job runs on the IO pool. 10,000 synthetic rows, page size 200, at most 12 cached pages. Timer resolution and the ~16 ms repaint cadence bound all sub-16 ms figures. `ops` phases include my loop's own synchronous repaints, so their stall figures are an upper bound on UI-thread busy time per step, not pure toolkit stall. The final run replaces an earlier run in which the IO job overlapped only the first ~2 s of the scripted operations; it was changed to restart IO jobs back-to-back (5 jobs). Run-to-run difference seen in the worst `ops_no_io` stall: 97.6 ms (first run) vs 71.7 ms (final).

**Launch** (8 process launches, spawn → first page applied + 20 event pumps, includes interpreter start): median **1592 ms**, first 1689, best 1566, worst 1689. In-process median breakdown: imports 480, QApplication 65, synthetic-service generation 75, window build 249, show → first page 394 ms. Working set at ready: median 131 MiB.

**UI-thread stall (ms)**

| Phase | n | median | p95 | max |
|---|---|---|---|---|
| Idle baseline (3 s) | 601 | 0.0 | 1.4 | 3.7 |
| Background IO only (256 MiB, 2.26 s, 45 % CPU) | 452 | 0.0 | 2.3 | 4.7 |
| Scripted ops, no IO (11.7 s) | 808 | 10.5 | 15.0 | 71.7 |
| Scripted ops, IO running continuously (14.7 s) | 789 | 13.4 | 29.0 | 53.6 |
| Service delayed 200 ms/page, sort ×5, UI waiting | 204 | 0.0 | 1.5 | 3.7 |

With a 200 ms service the first page appeared after 203–204 ms while the UI thread stayed responsive (stall max 3.7 ms), i.e. page retrieval does not block the UI thread.

**Latency (ms), without IO → with IO running** (median / p95 / max)

| Operation | n | without IO | with IO |
|---|---|---|---|
| Page fetch, submit → applied (uncached page) | 40 | 15.3 / 16.8 / 17.9 | 1.5 / 34.1 / 44.5 |
| Page fetch, service side only | 40 | 0.02 / 0.04 / 0.08 | 0.03 / 0.04 / 0.05 |
| Sort (7 columns × 2 directions), query → first page | 13 | 6.2 / 10.0 / 11.9 | 4.2 / 6.6 / 7.0 |
| Filter (11 needles incl. CJK, empty-result), query → first page | 11 | 3.3 / 5.1 / 5.1 | 6.6 / 8.7 / 8.7 |
| Selection → detail + evidence shown | 60 | 18.2 / 21.6 / 78.3 | 20.5 / 34.6 / 53.0 |
| Key Down step incl. repaint | 80 | 6.7 / 8.3 / 21.2 | 7.1 / 9.6 / 20.2 |
| Scroll step incl. repaint (600 steps) | 600 | 15.7 / 20.0 / 32.2 | 18.7 / 26.6 / 58.7 |

Memory (process working set, MiB): 176 after launch → 195 after all operations → **peak 198**; commit 103 → 115. IO job verified its hash. No service errors. CPU fraction of wall time: idle 3 %, IO only 45 %, ops 92 %, ops + IO 110 % (multi-thread).

Not measured: human-perceived smoothness, GPU/compositor frame times, a larger or real data set, long runs, multi-monitor, a slow disk. The observed worst case with IO running was a 58.7 ms scroll step and a 53.6 ms heartbeat gap.

## S-UI1d — offline, non-admin install ([M] `evidence/offline_install.json`)

Done: fresh venv from the unmodified managed runtime; `pip install --no-index --find-links <local wheels> --require-hashes -r requirements-spike.txt` with an empty pip cache, `--isolated`, and a process-local dead proxy. The log shows only `Looking in links`; the cache stayed 0 bytes; install took 4.8 s; import OK; 27/27 tests pass in the fresh env; real-window launch OK; uninstall removes both packages. Negative controls: no wheels → install fails; wrong hash → install fails with hash mismatch. Process was **not elevated**.

**Not done:** clean Windows account; machine with networking disabled (the dead proxy only blocks proxy-aware traffic; `--no-index` is the real guarantee); install of the runtime itself into a per-user folder; write-set audit (no file-system tracing, so "no writes outside the install folder and data root" is unverified); launcher and shortcut.

## S-UI1e — component and licence inventory ([M] `evidence/inventory.json`)

**Runtime:** CPython 3.12.16, PSF-2.0 (ships `LICENSE.txt` with bundled-component notices).

**Wheels** (PyPI, Windows x86-64, `cp310-abi3`, Requires-Python `>=3.10,<3.16`; SHA-256 equals the PyPI-published digest; PyPI attestations not checked):

| File | Bytes | SHA-256 |
|---|---|---|
| `pyside6_essentials-6.12.1-cp310-abi3-win_amd64.whl` | 81,906,382 | `b5b31abbf2d5c64e8b756d81b198744ef62b0a3c47f0e33ca87523fdd369a9ea` |
| `shiboken6-6.12.1-cp310-abi3-win_amd64.whl` | 1,284,082 | `2f1946526681a6b18c5cb9bc3dd40c30d1eb1e074d5ae092ab05ecdd9b50b8ff` |

Smallest set for Widgets: Essentials + shiboken6 (no `PySide6` meta-package, no Addons). Essentials requires `shiboken6==6.12.1` only.

**Footprint:** wheels 79.3 MiB; installed PySide6 207.8 MiB (2,513 files) + shiboken6 3.0 MiB; fresh venv 227.8 MiB with pip (11.9 MiB before install). Files actually **loaded** by the running window: 15 files, **40.0 MiB** (Qt6Core/Gui/Widgets, QtCore/Gui/Widgets bindings, `qwindows` platform plugin, `qmodernwindowsstyle`, pyside6/shiboken6 runtime, MSVC runtime). Rest of the PySide6 directory by category (MiB): other Qt libs and bindings 77.2, software OpenGL 19.7, tools 13.5, translations 13.6, QML 11.9 (1,784 files), dev files 8.9, plugins 6.2, GPL-only libs 3.1. Pruning feasibility and the resulting size were not tested.

**Bundled components in the Essentials wheel:** 76 Qt6 DLLs, 24 binding modules (`.pyd`), 46 plugins (platforms, styles, imageformats, sqldrivers, tls, qmltooling, …), 14 tool executables, QML tree, `opengl32sw.dll`, MSVC runtime DLLs, 6 SBOM files. Full lists in the JSON.

**Licences**
- Wheel metadata (both wheels): `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; the wheel's SBOM adds `LicenseRef-Qt-Commercial` as a fourth option. Only `LicenseRef-Qt-Commercial.txt` (470 bytes) is shipped inside the wheels.
- **The wheels contain no LGPL-3.0 or GPL text, no Qt third-party notices and no source offer.** They must be obtained and shipped by the distributor from official sources.
- Official Qt licensing page (doc.qt.io/qt-6/licensing.html, read during this task) lists as **GPL-only for open-source Qt**: Qt Lottie, Qt Qml Compiler, Qt Quick Timeline (and others not in this wheel). The Essentials wheel **contains** `Qt6Lottie`, `Qt6LottieVectorImageGenerator`, `Qt6LottieVectorImageHelpers`, `Qt6QmlCompiler`, `Qt6QuickTimeline`, `Qt6QuickTimelineBlendTrees`. None is loaded by the Widgets spike.
- The wheel's own tools SBOM lists the Qt tools as `GPL-3.0-only` with `Qt-GPL-exception-1.0`; the wheel ships 14 such executables (`designer`, `linguist`, `assistant`, `uic`, `rcc`, `qmllint`, …). None is loaded.
- Confirmation requested by the task: **no unapproved or GPL-only component is required or loaded for the Widgets scope**; QtCore/QtGui/QtWidgets carry the LGPL-3.0 option in the SBOM. Verified for the loaded set only; third-party code inside the Qt libraries was not enumerated.

**LGPL obligations and status (not legal advice; the owner decides)**

| Obligation | Status |
|---|---|
| Dynamic linking, no static link | Met by design: separate `.pyd`/DLLs. |
| Replaceability of the LGPL libraries | Path: swap the wheel in the private package directory (`--require-hashes` pins must be updated). Only same-wheel reinstall was tested. |
| Ship LGPL-3.0 / GPL-3.0 texts and Qt/third-party notices | **Open**; not in the wheels. |
| Corresponding source / written offer for Qt and PySide | **Open**; sources are published by the Qt project (code.qt.io), pinned version needed. |
| Exclude GPL-only libraries and GPL tools from any distribution | **Open**; requires a pruning step, whose effect on loading was not tested beyond observing that they are not loaded. |
| LGPLv3 "installation information" clause for user products | Owner decision, not assessed. |
| Third-party components inside Qt, `opengl32sw.dll` (software OpenGL), MSVC redistributables | **Not inventoried / verified.** |

## Outstanding

1. S-UI1a with a real Windows IME (owner, README procedure).
2. S-UI1d on a clean Windows account or machine with networking disabled, including per-user install, launch and uninstall with a write-set audit.
3. S-UI1b at OS-level 100 % and 150 %, and with two monitors including a window move.
4. Licence packaging: pruning list, official licence texts and notices, third-party inventory, source offer; owner call on the LGPL installation-information clause.
5. Spike limits: synthetic events not human input; one machine; one run per configuration.

Test code, wheel hashes, scripts and measurements are reproducible; the environments, wheels and raw logs stay outside the repository.
