"""S-UI1e inventory: wheels, hashes, bundled Qt components, loaded modules, licence flags, footprint.

  python -X utf8 tools/inventory.py --env <venv> --wheels <dir> --pypi-json <dir> --out inventory.json
  python -X utf8 tools/inventory.py --probe-loaded      # child mode: prints modules loaded by the real window

Output holds no absolute host paths. Licence conclusions come from the wheels' own metadata/SBOMs and
from the official Qt licensing page; anything not verifiable from those is reported as unverified.
"""

from __future__ import annotations

import argparse
import ctypes
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# Modules the official Qt licensing page (doc.qt.io/qt-6/licensing.html, fetched during this task)
# lists as GPL-only for open-source Qt, mapped to library names that exist in PySide6_Essentials.
GPL_ONLY_QT_LIB_PREFIXES = ("Qt6Lottie", "Qt6QmlCompiler", "Qt6QuickTimeline")
# GPL-3.0-only (+ Qt GPL exception 1.0) per the wheel's own tools SBOM: Qt tools and utilities.
GPL_TOOLS = ("assistant.exe", "designer.exe", "linguist.exe", "lrelease.exe", "lupdate.exe", "qmlcachegen.exe",
             "qmlformat.exe", "qmlimportscanner.exe", "qmllint.exe", "qmlls.exe", "qmltyperegistrar.exe", "rcc.exe",
             "svgtoqml.exe", "uic.exe")


def sha256_file(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def loaded_modules() -> list[str]:
    psapi, k32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
    arr = (wintypes.HMODULE * 1024)()
    need = wintypes.DWORD()
    psapi.EnumProcessModules(k32.GetCurrentProcess(), arr, ctypes.sizeof(arr), ctypes.byref(need))
    k32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    out = []
    for i in range(need.value // ctypes.sizeof(wintypes.HMODULE)):
        buf = ctypes.create_unicode_buffer(1024)
        k32.GetModuleFileNameW(arr[i], buf, 1024)
        out.append(buf.value)
    return out


def probe_loaded() -> None:
    import time

    from PySide6.QtWidgets import QApplication

    from ds12_ui01.service import MockReviewService
    from ds12_ui01.ui import MIXED_SAMPLE, MainWindow

    app = QApplication([])
    win = MainWindow(MockReviewService(), io_mb=4)
    win.note_edit.setPlainText(MIXED_SAMPLE)
    win.show()
    win.start_io()
    t = time.perf_counter()
    while time.perf_counter() - t < 4:
        app.processEvents(); time.sleep(0.002)
    win.table.selectRow(1)
    for _ in range(100):
        app.processEvents(); time.sleep(0.002)
    mods = loaded_modules()
    win.close()
    print(json.dumps(mods))


def dir_bytes(root: str) -> tuple[int, int]:
    n = b = 0
    for dp, _d, fs in os.walk(root):
        for f in fs:
            n += 1
            b += os.path.getsize(os.path.join(dp, f))
    return n, b


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe-loaded", action="store_true")
    ap.add_argument("--env")
    ap.add_argument("--wheels")
    ap.add_argument("--pypi-json")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.probe_loaded:
        return probe_loaded()

    inv: dict = {}
    # --- wheels (+ verification against the hashes PyPI published for the same files)
    pypi: dict[str, str] = {}
    for jf in glob.glob(os.path.join(a.pypi_json, "*.json")):
        d = json.load(open(jf, encoding="utf-8"))
        for f in d["urls"]:
            pypi[f["filename"]] = f["digests"]["sha256"]
    wheels = []
    for w in sorted(glob.glob(os.path.join(a.wheels, "*.whl"))):
        z = zipfile.ZipFile(w)
        meta = z.read([n for n in z.namelist() if n.endswith(".dist-info/METADATA")][0]).decode("utf-8")
        field = lambda k: next((l.split(": ", 1)[1] for l in meta.splitlines() if l.startswith(k + ": ")), None)  # noqa: E731
        digest = sha256_file(w)
        wheels.append({
            "filename": os.path.basename(w), "bytes": os.path.getsize(w), "sha256": digest,
            "pypi_published_sha256_matches": pypi.get(os.path.basename(w)) == digest,
            "name": field("Name"), "version": field("Version"), "requires_python": field("Requires-Python"),
            "license_expression": field("License-Expression"),
            "license_files_in_wheel": [n.split("/")[-1] for n in z.namelist() if "/licenses/" in n],
            "requires_dist": [l.split(": ", 1)[1] for l in meta.splitlines() if l.startswith("Requires-Dist: ")],
            "files": len(z.namelist()), "uncompressed_bytes": sum(i.file_size for i in z.infolist()),
            "source": "files.pythonhosted.org via pip download (PyPI project metadata fetched from pypi.org JSON API)",
            "sbom_files": [n.split("/")[-1] for n in z.namelist() if "/sboms/" in n],
        })
    inv["wheels"] = wheels

    # --- installed tree
    site = os.path.join(a.env, "Lib", "site-packages")
    pyside, shib = os.path.join(site, "PySide6"), os.path.join(site, "shiboken6")
    files = {}
    for dp, _d, fs in os.walk(pyside):
        for f in fs:
            p = os.path.join(dp, f)
            files[os.path.relpath(p, pyside).replace("\\", "/")] = os.path.getsize(p)
    cat = {"qt_core_gui_widgets_runtime": 0, "other_qt_libs_and_pyd": 0, "qml": 0, "tools_exe": 0, "gpl_only_qt_libs": 0,
           "plugins": 0, "translations": 0, "dev_files(include,typesystems,metatypes,glue,scripts,support,doc,lib)": 0,
           "compiler_runtime_dlls": 0, "software_opengl": 0, "other": 0}
    core = ("Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "pyside6.abi3.dll",
            "__init__.py", "_config.py", "_git_pyside_version.py")
    for rel, sz in files.items():
        top = rel.split("/")[0]
        base = os.path.basename(rel)
        if rel in core or rel.startswith("plugins/platforms/qwindows") or rel.startswith("plugins/styles/") \
                or rel.startswith("plugins/imageformats/") or rel.startswith("plugins/platforminputcontexts/") \
                or rel.startswith("plugins/generic/") or rel.startswith("plugins/iconengines/"):
            k = "qt_core_gui_widgets_runtime"
        elif base in GPL_TOOLS:
            k = "tools_exe"
        elif base.startswith(GPL_ONLY_QT_LIB_PREFIXES):
            k = "gpl_only_qt_libs"
        elif top == "qml":
            k = "qml"
        elif top == "plugins":
            k = "plugins"
        elif top == "translations":
            k = "translations"
        elif top in ("include", "typesystems", "metatypes", "glue", "scripts", "support", "doc", "lib", "sboms"):
            k = "dev_files(include,typesystems,metatypes,glue,scripts,support,doc,lib)"
        elif base.lower() in ("opengl32sw.dll",):
            k = "software_opengl"
        elif base.lower().startswith(("msvcp", "vcruntime", "concrt", "vcamp", "vccorlib", "vcomp")):
            k = "compiler_runtime_dlls"
        elif base.startswith("Qt6") or base.endswith((".pyd", ".pyi", ".dll", ".json")):
            k = "other_qt_libs_and_pyd"
        else:
            k = "other"
        cat[k] += sz
    n_py, b_py = dir_bytes(pyside)
    n_sh, b_sh = dir_bytes(shib)
    n_env, b_env = dir_bytes(a.env)
    mb = lambda b: round(b / (1 << 20), 1)  # noqa: E731
    inv["footprint_mib"] = {
        "wheels_total": mb(sum(w["bytes"] for w in wheels)),
        "installed_PySide6_dir": mb(b_py), "installed_PySide6_files": n_py,
        "installed_shiboken6_dir": mb(b_sh), "installed_shiboken6_files": n_sh,
        "whole_venv_incl_pip_and_venv_stubs": mb(b_env), "whole_venv_files": n_env,
        "PySide6_dir_by_category": {k: mb(v) for k, v in cat.items()},
        "note": "logical file bytes (not NTFS cluster allocation)"}

    # --- Qt libraries / plugins present
    inv["qt_shared_libraries_in_wheel"] = sorted(r for r in files if r.startswith("Qt6") and r.endswith(".dll"))
    inv["python_extension_modules_in_wheel"] = sorted(r[:-4] for r in files if r.endswith(".pyd"))
    inv["plugins_in_wheel"] = {}
    for r in sorted(files):
        if r.startswith("plugins/"):
            _, grp, name = r.split("/", 2) if r.count("/") >= 2 else (None, "?", r)
            inv["plugins_in_wheel"].setdefault(grp, []).append(name)
    inv["qml_files_in_wheel"] = sum(1 for r in files if r.startswith("qml/"))
    inv["tool_executables_in_wheel"] = sorted(b for b in map(os.path.basename, files) if b.endswith(".exe"))

    # --- licence flags
    inv["gpl_only_qt_libraries_present_in_wheel"] = sorted(r for r in files if os.path.basename(r).startswith(GPL_ONLY_QT_LIB_PREFIXES))
    inv["gpl_tools_present_in_wheel"] = sorted(b for b in map(os.path.basename, files) if b in GPL_TOOLS)

    # --- what the running window actually loads
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(HERE, "inventory.py"), "--probe-loaded"],
                       capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, QT_QPA_PLATFORM="windows"), timeout=120)
    mods = json.loads(p.stdout.strip().splitlines()[-1])
    norm = lambda s: s.replace("\\", "/").lower()  # noqa: E731
    root = norm(site)
    inside = sorted({norm(m)[len(root) + 1:] for m in mods if norm(m).startswith(root)})
    inv["loaded_by_running_window"] = {
        "files_under_site_packages": inside,
        "gpl_only_qt_libs_loaded": [m for m in inside if os.path.basename(m).startswith(tuple(x.lower() for x in GPL_ONLY_QT_LIB_PREFIXES))],
        "gpl_tool_executables_loaded": [m for m in inside if os.path.basename(m) in GPL_TOOLS],
        "bytes_of_loaded_site_packages_files": sum(os.path.getsize(os.path.join(site, m)) for m in inside if os.path.exists(os.path.join(site, m))),
        "scope": "main window + service worker + IO worker + note editing, platform windows"}
    inv["loaded_by_running_window"]["MiB"] = mb(inv["loaded_by_running_window"]["bytes_of_loaded_site_packages_files"])

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in inv.items() if k not in ("qt_shared_libraries_in_wheel", "loaded_by_running_window", "plugins_in_wheel", "python_extension_modules_in_wheel")}, indent=1)[:6000])
    print("loaded:", json.dumps(inv["loaded_by_running_window"], indent=1)[:5000])


if __name__ == "__main__":
    main()
