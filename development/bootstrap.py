"""Prepare detached development slots. Preview by default; no model/app actions."""
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

URL = "https://github.com/wishion-Ni/PRIMS.git"
REMOTES = {URL, URL.removesuffix(".git"), "git@github.com:wishion-Ni/PRIMS.git"}
MAIN = "80fc6efb1973846e0d8ba87d97daa20f38aaeace"
CANDIDATE = "3cf7b9ff9e0607f3b931bda4646af8ddbd37c388"
REF = "refs/heads/task/DS-03-DS-11"
SLOTS = ("00-governance", "01-domain", "02-intelligence", "03-engineering",
         "04-critical-review", "05-claude-impl")

def git(*args, cwd=None):
    cmd = ["git", *map(str, args)]
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                            encoding="utf-8", errors="strict", timeout=180)
    if result.returncode:
        raise RuntimeError(f"Git command failed ({result.returncode}): {args[0]}; inspect locally.")
    return result.stdout.strip()

def safe_path(value):
    p = Path(os.path.abspath(value))
    for item in (p, *p.parents):
        if item.exists() or item.is_symlink():
            st = item.lstat()
            if item.is_symlink() or getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                raise RuntimeError(f"Link/reparse path unsupported: {item}")
            if not item.is_dir():
                raise RuntimeError(f"Not a directory: {item}")
    return p

def same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

def verify_refs(remote, cwd=None):
    lines = git("ls-remote", remote, "refs/heads/main", REF, cwd=cwd).splitlines()
    refs = dict((ref, sha) for sha, ref in (line.split() for line in lines))
    if refs.get("refs/heads/main") != MAIN or refs.get(REF) != CANDIDATE:
        raise RuntimeError("Remote baseline drift; stop and coordinate a new pinned plan.")

def verify_repo(repo):
    if not same(git("rev-parse", "--show-toplevel", cwd=repo), repo):
        raise RuntimeError("Primary repository path mismatch.")
    if git("remote", "get-url", "origin", cwd=repo) not in REMOTES:
        raise RuntimeError("Unexpected origin.")
    if git("status", "--porcelain", "--untracked-files=normal", cwd=repo):
        raise RuntimeError("Primary worktree dirty; preserve existing changes.")
    return git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=repo)

def verify_slot(path, common):
    if not same(git("rev-parse", "--show-toplevel", cwd=path), path):
        raise RuntimeError(f"Unexpected existing slot: {path}")
    if not same(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=path), common):
        raise RuntimeError(f"Slot belongs to another repository: {path}")
    if git("rev-parse", "HEAD", cwd=path) != CANDIDATE or git("rev-parse", "--abbrev-ref", "HEAD", cwd=path) != "HEAD":
        raise RuntimeError(f"Existing slot has different HEAD/branch: {path}")
    if git("status", "--porcelain", "--untracked-files=normal", cwd=path):
        raise RuntimeError(f"Existing slot dirty: {path}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--allow-clone", action="store_true")
    args = parser.parse_args()
    base = safe_path(args.base)
    repo = safe_path(args.repo or base / "PRIMS")
    wt, lab, private = [safe_path(base / name) for name in ("PRIMS-WT", "PRIMS-Lab", "PRIMS-Private")]
    roots = (repo, wt, lab, private)
    for i, p in enumerate(roots):
        for q in roots[i + 1:]:
            if same(p, q) or any(same(parent, q) for parent in p.parents) or any(same(parent, p) for parent in q.parents):
                raise RuntimeError("Repository, worktree, synthetic and private roots must be disjoint.")
    # Refuse nesting under an unrelated Git worktree (including a parent of base).
    for p in roots:
        for parent in p.parents:
            if (parent / ".git").exists():
                raise RuntimeError("A proposed root is nested inside an existing Git worktree.")
    slots = [safe_path(wt / name) for name in SLOTS]
    dirs = [safe_path(lab / name) for name in ("fixtures", "runtime", "databases", "backups", "restore", "exports", "benchmarks", "test-logs")]
    dirs += [safe_path(lab / "runtime" / name) for name in SLOTS]
    dirs += [safe_path(private / name) for name in ("operations", "resource-usage", "local-reviews", "handoffs")]
    for p in (wt, lab, private, *dirs):
        for item in (p, *p.parents):
            marker = item / ".git"
            if marker.exists() or marker.is_symlink():
                raise RuntimeError(f"Non-source directory overlaps a Git worktree: {item}")
    common = verify_repo(repo) if repo.exists() else None
    if common is None and not args.allow_clone:
        raise RuntimeError("No repository at chosen location. Verify no existing checkout, then use --allow-clone explicitly.")
    for slot in slots:
        if slot.exists():
            if common is None:
                raise RuntimeError(f"Existing slot without primary repository: {slot}")
            verify_slot(slot, common)
    verify_refs("origin" if common else URL, repo if common else None)
    print(json.dumps({"mode": "apply" if args.apply else "preview", "repo": str(repo),
                      "candidate": CANDIDATE, "slots": [str(s) for s in slots],
                      "directories": [str(d) for d in dirs],
                      "note": "Detached staging only; no claims or app/session actions."}, indent=2))
    if not args.apply:
        return
    if common is None:
        repo.parent.mkdir(parents=True, exist_ok=True)
        git("clone", URL, repo)
        common = verify_repo(repo)
    git("fetch", "origin", cwd=repo)
    verify_refs("origin", repo)
    if git("rev-parse", "origin/main", cwd=repo) != MAIN or git("rev-parse", "origin/task/DS-03-DS-11", cwd=repo) != CANDIDATE:
        raise RuntimeError("Fetched refs differ from pinned plan.")
    wt.mkdir(parents=True, exist_ok=True)
    for slot in slots:
        safe_path(slot)
        if not slot.exists():
            git("worktree", "add", "--detach", slot, CANDIDATE, cwd=repo)
        verify_slot(slot, common)
        print(f"Verified detached slot: {slot}")
    for d in dirs:
        safe_path(d).mkdir(parents=True, exist_ok=True)
    verify_refs("origin", repo)
    verify_repo(repo)
    print("SETUP_COMPLETE: local folders and exact detached slots only.")
    print("App sessions, resource authority, private ACLs, task claims, Windows tests and independent review remain separately verified.")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        sys.exit(1)
