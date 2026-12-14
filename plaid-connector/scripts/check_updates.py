#!/usr/bin/env python3
"""
check_updates.py -- once a day, compare this installed skill with its copy on GitHub.
Author:  Jibril Sulaiman (with Claude Code), 2026-12-10
Lives:   <skill>/scripts/check_updates.py, the same file in every skill. The skill's own
         GitHub copy is named in <skill>/scripts/update_source.json:
           {"repo": "owner/name", "path": "folder/in/repo", "branch": "main"}

Usage (Python 3.8+, standard library only, works on Windows, macOS and Linux):
  python scripts/check_updates.py            check (at most once a day; otherwise repeats today's result)
  python scripts/check_updates.py --force    check now, even if already checked today
  python scripts/check_updates.py --update   back up this skill, then copy in GitHub's changed and new
                                             files (only after the person says yes)

What it prints, first line:
  UP TO DATE                  the installed copy matches GitHub
  UPDATE AVAILABLE            GitHub has a newer version than the last check saw; files listed
  LOCAL CHANGES               the installed copy differs, but GitHub hasn't changed since the last
                              check: edits made here, or a customised copy. Nothing to pull.
  DIFFERENT (FIRST CHECK)     differs, and there's no earlier check to tell which side is newer
  CHECKED TODAY               already checked today; shows that result
  CANNOT CHECK                GitHub couldn't be reached (offline, rate limit, private repo)
Exit code: 0 up to date or checked today, 10 update available, 11 local changes or different, 2 can't check.

It reads GitHub's public API without signing in. For a private repo, or if the hourly limit
runs out, it uses GITHUB_TOKEN / GH_TOKEN, or `gh auth token` when the GitHub CLI is signed in.
Personal files are never compared or overwritten: config.json, private/, *.jsonl, *.log, caches.
State (last check per skill): ~/.claude/skill-update-checks.json. Backups: ~/.claude/skill-backups/.
It never pushes and never deletes a file.
"""
import argparse, datetime, hashlib, json, os, re, shutil, subprocess, sys, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
STATE = os.path.join(os.path.expanduser("~"), ".claude", "skill-update-checks.json")
BACKUPS = os.path.join(os.path.expanduser("~"), ".claude", "skill-backups")
SKIP = re.compile(r"(^|/)(config\.json|private/.*|.*\.jsonl|.*\.log|__pycache__/.*|.*\.pyc|\.git/.*|"
                  r"node_modules/.*|\.venv/.*|\.DS_Store)$")
TEXT = re.compile(r"\.(md|txt|ps1|psm1|py|sh|js|mjs|cjs|ts|cs|json|ya?ml|ini|csv|html|css|svg|toml|cfg)$", re.I)


def token():
    for k in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    if shutil.which("gh"):
        try:
            t = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10).stdout.strip()
            return t or None
        except Exception:
            return None
    return None


def api(url, tok, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "skill-update-check",
                                               "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json"})
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read() if raw else json.loads(r.read().decode("utf-8"))


def get(url, raw=False):
    """Try without signing in first; fall back to a token (private repo or rate limit)."""
    try:
        return api(url, None, raw)
    except urllib.error.HTTPError as e:
        if e.code not in (401, 403, 404, 429):
            raise
        tok = token()
        if not tok:
            raise
        return api(url, tok, raw)


def blob_sha(path, rel):
    data = open(path, "rb").read()
    if TEXT.search(rel):
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def local_files():
    out = {}
    for root, dirs, files in os.walk(SKILL):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules", ".venv", "private")]
        for f in files:
            full = os.path.join(root, f)
            rel = os.path.relpath(full, SKILL).replace(os.sep, "/")
            if not SKIP.search(rel):
                out[rel] = blob_sha(full, rel)
    return out


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save_state(s):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(s, open(STATE, "w", encoding="utf-8"), indent=1)


def main():
    ap = argparse.ArgumentParser(description="Compare this skill with its GitHub copy, at most once a day.")
    ap.add_argument("--force", action="store_true", help="check now even if already checked today")
    ap.add_argument("--update", action="store_true", help="back up, then copy in GitHub's changed and new files")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    src = json.load(open(os.path.join(HERE, "update_source.json"), encoding="utf-8"))
    repo, prefix, branch = src["repo"], src.get("path", "").strip("/"), src.get("branch", "main")
    name = os.path.basename(SKILL)
    key = os.path.normcase(SKILL)
    today = datetime.date.today().isoformat()
    state = load_state()
    prev = state.get(key, {})

    if not a.force and not a.update and prev.get("date") == today:
        print("CHECKED TODAY: " + prev.get("result", ""))
        print("(Run with --force to check again.)")
        return 10 if prev.get("result", "").startswith("UPDATE") else 0

    if os.path.isdir(os.path.join(SKILL, ".git")) and a.update:
        r = subprocess.run(["git", "-C", SKILL, "pull", "--ff-only"], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip() or "git pull done")
        return 0 if r.returncode == 0 else 2

    try:
        tree = get(f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1")
        commits = get(f"https://api.github.com/repos/{repo}/commits?sha={branch}&per_page=1" + (f"&path={prefix}" if prefix else ""))
    except Exception as e:
        msg = f"CANNOT CHECK: couldn't read github.com/{repo} ({e}). The skill may not be current."
        print(msg)
        return 2

    pre = prefix + "/" if prefix else ""
    remote = {t["path"][len(pre):]: t["sha"] for t in tree.get("tree", [])
              if t["type"] == "blob" and t["path"].startswith(pre) and not SKIP.search(t["path"][len(pre):])}
    head = commits[0] if commits else {}
    head_sha = head.get("sha", "")
    head_desc = f"{head_sha[:7]} {head.get('commit', {}).get('committer', {}).get('date', '')[:10]} " \
                f"{head.get('commit', {}).get('message', '').splitlines()[0] if head else ''}".strip()

    local = local_files()
    changed = sorted(k for k in remote if k in local and local[k] != remote[k])
    only_gh = sorted(k for k in remote if k not in local)
    only_here = sorted(k for k in local if k not in remote)

    if a.update:
        if not (changed or only_gh):
            print("UP TO DATE: nothing to copy from GitHub.")
            return 0
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bk = os.path.join(BACKUPS, f"{name}-{stamp}")
        shutil.copytree(SKILL, bk, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", ".venv"))
        for rel in changed + only_gh:
            data = get(f"https://api.github.com/repos/{repo}/contents/{pre}{rel}?ref={branch}", raw=True)
            dest = os.path.join(SKILL, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            open(dest, "wb").write(data)
        state[key] = {"date": today, "seen": head_sha, "result": f"UP TO DATE with {repo} ({head_desc})"}
        save_state(state)
        print(f"UPDATED from github.com/{repo} ({head_desc}): {len(changed)} changed, {len(only_gh)} new.")
        print(f"Backup of the old copy: {bk}")
        if only_here:
            print("Kept files that exist only here: " + ", ".join(only_here))
        return 0

    files = []
    if changed:
        files.append("changed: " + ", ".join(changed))
    if only_gh:
        files.append("only on GitHub: " + ", ".join(only_gh))
    if only_here:
        files.append("only here: " + ", ".join(only_here))

    if not files:
        result, code = f"UP TO DATE with github.com/{repo} ({head_desc})", 0
    elif prev.get("seen") and prev["seen"] != head_sha:
        result, code = f"UPDATE AVAILABLE from github.com/{repo}: new commit {head_desc}. " + "; ".join(files), 10
    elif prev.get("seen"):
        result, code = (f"LOCAL CHANGES: this copy differs from github.com/{repo}, which hasn't changed since the "
                        f"last check ({head_desc}). Edits made here, or a customised copy. " + "; ".join(files)), 11
    else:
        result, code = (f"DIFFERENT (FIRST CHECK) from github.com/{repo}, latest commit {head_desc}. "
                        + "; ".join(files)), 11
    state[key] = {"date": today, "seen": head_sha, "result": result}
    save_state(state)
    print(result)
    if code == 10:
        print("Ask the person before updating. To update: python scripts/check_updates.py --update")
    return code


if __name__ == "__main__":
    sys.exit(main())
