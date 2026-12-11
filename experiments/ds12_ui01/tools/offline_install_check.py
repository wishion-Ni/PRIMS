"""S-UI1d partial evidence: install the pinned local wheel set into a FRESH venv with no index access.

  python -X utf8 tools/offline_install_check.py --runtime-python <python.exe> --wheels <dir> --work <dir> --out r.json

This is NOT a clean-Windows-account / network-disabled-machine test. It uses --no-index, --require-hashes,
a process-local dead proxy, an empty pip cache, negative controls, import + unit tests, and uninstall.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def run(cmd, env, cwd=None, timeout=600):
    t = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=cwd, timeout=timeout)
    return p.returncode, p.stdout + p.stderr, round(time.perf_counter() - t, 2)


def tree_bytes(root):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(root) for f in fs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime-python", required=True)
    ap.add_argument("--wheels", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res: dict = {"elevated_admin": bool(ctypes.windll.shell32.IsUserAnAdmin())}
    env = {k: v for k, v in os.environ.items() if not k.lower().startswith(("pip_", "http_proxy", "https_proxy", "all_proxy"))}
    env.update({"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9",
                "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONUTF8": "1"})
    venv = os.path.join(a.work, "env-offline")
    cache = os.path.join(a.work, "pipcache-empty")
    for d in (venv, cache):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(cache)
    req = os.path.join(ROOT, "requirements-spike.txt")

    rc, out, s = run([a.runtime_python, "-I", "-m", "venv", venv], env)
    res["venv_create"] = {"rc": rc, "seconds": s}
    py = os.path.join(venv, "Scripts", "python.exe")
    res["venv_bytes_before_install"] = tree_bytes(venv)

    base = [py, "-I", "-m", "pip", "--isolated"]
    # negative control 1: no wheels available + no index => must fail (proves nothing was fetched/cached)
    empty = os.path.join(a.work, "empty-wheel-dir"); os.makedirs(empty, exist_ok=True)
    rc, out, s = run(base + ["install", "--no-index", "--find-links", empty, "--cache-dir", cache, "--require-hashes", "-r", req], env)
    res["negative_control_no_wheels"] = {"rc": rc, "failed_as_expected": rc != 0, "evidence": [l for l in out.splitlines() if "No matching distribution" in l or "Could not find a version" in l][:2]}
    # negative control 2: wrong hash => must fail
    bad = os.path.join(a.work, "bad-hash.txt")
    with open(bad, "w") as f:
        f.write("shiboken6==6.12.1 --hash=sha256:" + "0" * 64 + "\n")
    rc, out, s = run(base + ["install", "--no-index", "--find-links", a.wheels, "--cache-dir", cache, "--require-hashes", "-r", bad], env)
    res["negative_control_wrong_hash"] = {"rc": rc, "failed_as_expected": rc != 0, "hash_mismatch_reported": "HASH" in out.upper() and "DO NOT MATCH" in out.upper()}
    # real install
    rc, out, s = run(base + ["install", "-v", "--no-index", "--find-links", a.wheels, "--cache-dir", cache, "--require-hashes", "-r", req], env)
    lines = out.splitlines()
    res["install"] = {"rc": rc, "seconds": s,
                      "looked_in_links_only": any(l.startswith("Looking in links") for l in lines) and not any(l.startswith("Looking in indexes") for l in lines),
                      "any_download_or_index_request_lines": [l for l in lines if l.startswith(("Downloading", "Collecting")) and "http" in l.lower()][:3],
                      "pip_version": next((l for l in lines if l.startswith("Using pip")), "")[:40],
                      "successfully_installed": [l for l in lines if l.startswith("Successfully installed")]}
    res["installed_bytes"] = tree_bytes(venv)
    res["pip_cache_bytes_after"] = tree_bytes(cache)
    rc, out, s = run([py, "-I", "-c", "import PySide6, shiboken6; from PySide6 import QtCore, QtGui, QtWidgets; print(PySide6.__version__, shiboken6.__version__, QtCore.qVersion())"], env)
    res["import_check"] = {"rc": rc, "output": out.strip()[:80]}
    rc, out, s = run([py, "-I", "-X", "utf8", "-m", "unittest", "discover", "-s", "tests", "-t", "."], dict(env, QT_QPA_PLATFORM="offscreen"), cwd=ROOT)
    res["unit_tests_in_fresh_env"] = {"rc": rc, "seconds": s, "summary": [l for l in out.splitlines() if l.startswith(("Ran ", "OK", "FAILED"))]}
    rc, out, s = run([py, "-X", "utf8", os.path.join(HERE, "launch_child.py")], dict(env, QT_QPA_PLATFORM="windows"), cwd=ROOT)
    res["real_window_launch_in_fresh_env"] = {"rc": rc, "seconds": s, "ready": '"platform": "windows"' in out}
    rc, out, s = run(base + ["uninstall", "-y", "PySide6_Essentials", "shiboken6"], env)
    sp = os.path.join(venv, "Lib", "site-packages")
    res["uninstall"] = {"rc": rc, "PySide6_dir_removed": not os.path.exists(os.path.join(sp, "PySide6")),
                        "shiboken6_dir_removed": not os.path.exists(os.path.join(sp, "shiboken6")),
                        "venv_bytes_after": tree_bytes(venv)}
    shutil.rmtree(venv, ignore_errors=True)
    shutil.rmtree(cache, ignore_errors=True)
    res["not_covered"] = ["clean Windows account", "machine with networking disabled", "per-user folder install of the runtime itself",
                          "write-set audit (no file-system tracing was run)"]
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
