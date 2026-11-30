#!/usr/bin/env python3
"""Build last-updated.json from git history of each page's source file.

Each SPA route and each standalone legal HTML page gets a calendar date
(America/Toronto) taken from the latest git commit that actually changed
that page's source. Weekly and daily listing refreshes rewrite index.html
only to refresh the weekly-update note and the inlined internships block;
those volatile regions are stripped so Home, Roadmaps, and other shell
views keep their real dates.

Uncommitted (or staged) source changes use today's date in America/Toronto.
Unchanged sources keep either the previously recorded date or `git log -1`.

Usage:
  python3 scripts/write_last_updated.py
  python3 scripts/write_last_updated.py --repo /path --out last-updated.json --index index.html
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TZ = ZoneInfo("America/Toronto")
SCHEMA = 1

START = '<script type="application/json" id="last-updated-data">'
END = "</script>"

# Regions of index.html that weekly-refresh.yml / sync_internships.py rewrite
# without changing other views.
VOLATILE_RES = [
    re.compile(
        r'<script type="application/json" id="weekly-update-data">.*?</script>',
        re.S,
    ),
    re.compile(
        r'<script type="application/json" id="internships-data">.*?</script>',
        re.S,
    ),
    re.compile(
        r'<script type="application/json" id="last-updated-data">.*?</script>',
        re.S,
    ),
    re.compile(r'(<p class="weeksum" data-week-sum>)(.*?)(</p>)', re.S),
    re.compile(r'(<span data-week-date>)(.*?)(</span>)', re.S),
    # Footer time is rewritten when this script syncs the embed.
    re.compile(r'<time id="footerUpdated"[^>]*>.*?</time>', re.S),
]

# Chrome added to standalone legal pages by this script (not a policy-text change).
LEGAL_VOLATILE_RES = [
    re.compile(r'<p class="footer-updated">.*?</p>\s*', re.S),
    re.compile(
        r"<script>\s*\(function\(\)\{\s*var LABELS=\{en:'Last updated'.*?</script>\s*",
        re.S,
    ),
    re.compile(
        r'footer \.footer-updated\{[^}]*\}\s*footer \.footer-updated time\{[^}]*\}\s*'
    ),
]

# route key -> source files (date is the latest among them)
PAGE_SOURCES: dict[str, list[str]] = {
    "home": ["index.html"],
    "roadmaps": ["index.html"],
    "training": ["index.html"],
    "skills": ["index.html"],
    "tools": ["index.html"],
    "tools/resume": ["index.html"],
    "tools/gap": ["index.html"],
    "tools/interview": ["index.html"],
    "guides": ["guides.json"],
    "guides/certs": ["guides.json"],
    "guides/rights": ["guides.json"],
    "guides/pay": ["guides.json"],
    "guides/kit": ["guides.json"],
    "guides/newcomers": ["guides.json"],
    "guides/toolbox": ["guides.json"],
    "guides/designations": ["guides.json"],
    "careers": ["index.html"],
    "finds": ["posts.json"],
    "live": ["jobs-live.json"],
    "internships": ["internships.json"],
    "jobs": ["index.html"],
    "library": ["index.html"],
    "ppe": ["index.html"],
    "about": ["index.html"],
    "legal/terms": ["legal/terms.html"],
    "legal/privacy": ["legal/privacy.html"],
    "legal/copyright": ["legal/copyright.html"],
}

LEGAL_KEYS = {
    "legal/terms": "legal/terms.html",
    "legal/privacy": "legal/privacy.html",
    "legal/copyright": "legal/copyright.html",
}


def today_toronto(now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(TZ)
    return now.astimezone(TZ).date().isoformat()


def strip_volatile(text: str) -> str:
    """Remove refresh-only regions so they do not stamp unchanged views."""
    for pat in VOLATILE_RES:
        if pat.groups == 3:
            text = pat.sub(lambda m: m.group(1) + m.group(3), text)
        else:
            text = pat.sub("", text)
    return text


def significant_text(path: Path, raw: str) -> str:
    if path.name == "index.html":
        return strip_volatile(raw)
    if path.suffix == ".html" and "legal" in path.parts:
        return strip_legal_chrome(raw)
    return raw


def strip_legal_chrome(text: str) -> str:
    for pat in LEGAL_VOLATILE_RES:
        text = pat.sub("", text)
    # Drop a blank line left behind when the footer script is stripped.
    text = re.sub(r"\n+</body>", "\n</body>", text)
    return text


def git(repo: Path, args: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=check,
    )


def git_show(repo: Path, rev: str, rel: str) -> str | None:
    r = git(repo, ["show", f"{rev}:{rel}"])
    if r.returncode != 0:
        return None
    return r.stdout


def git_last_date(repo: Path, rel: str) -> str | None:
    """Latest committer date for this path, as a Toronto calendar date.

    For index.html, skips commits that only rewrote volatile regions
    (weekly-update note, inlined internships, last-updated embed).
    """
    r = git(repo, ["log", "--format=%H %cI", "--", rel])
    if r.returncode != 0 or not r.stdout.strip():
        return None
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    path = Path(rel)
    strip_aware = path.name == "index.html" or (
        path.suffix == ".html" and "legal" in path.parts
    )
    if not strip_aware:
        _sha, iso = lines[0].split(" ", 1)
        return _to_toronto_date(iso)

    for line in lines:
        sha, iso = line.split(" ", 1)
        this = git_show(repo, sha, rel)
        if this is None:
            continue
        this_sig = significant_text(Path(rel), this)
        parent = git_show(repo, f"{sha}^", rel)
        parent_sig = significant_text(Path(rel), parent) if parent is not None else None
        if parent_sig is None or parent_sig != this_sig:
            return _to_toronto_date(iso)
    _sha, iso = lines[-1].split(" ", 1)
    return _to_toronto_date(iso)


def _to_toronto_date(iso: str) -> str:
    # %cI is ISO-8601 with offset, e.g. 2026-11-25T23:50:11+00:00
    when = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return when.astimezone(TZ).date().isoformat()


def is_significantly_dirty(repo: Path, rel: str) -> bool:
    path = repo / rel
    if not path.is_file():
        return False
    working = path.read_text(encoding="utf-8")
    head = git_show(repo, "HEAD", rel)
    if head is None:
        return True
    return significant_text(path, working) != significant_text(path, head)


def load_prev(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def date_for_sources(
    repo: Path,
    sources: list[str],
    prev_date: str | None,
    today: str,
) -> tuple[str, str]:
    """Return (date, source_used)."""
    best_date = None
    best_src = sources[0]
    dirty_src = None
    for src in sources:
        if not (repo / src).is_file():
            continue
        if is_significantly_dirty(repo, src):
            dirty_src = src
            break
    if dirty_src:
        return today, dirty_src
    # Clean tree: prefer git history (accurate even if last-updated.json
    # is missing). Fall back to a previously recorded date, then today.
    for src in sources:
        if not (repo / src).is_file():
            continue
        d = git_last_date(repo, src)
        if d and (best_date is None or d > best_date):
            best_date, best_src = d, src
    if best_date:
        return best_date, best_src
    if prev_date:
        return prev_date, best_src
    return today, best_src


def build(repo: Path, prev: dict, today: str) -> dict:
    prev_pages = (prev or {}).get("pages") or {}
    pages: dict[str, dict] = {}
    for key, sources in PAGE_SOURCES.items():
        prev_entry = prev_pages.get(key) or {}
        date, src = date_for_sources(repo, sources, prev_entry.get("date"), today)
        pages[key] = {"date": date, "source": src}
    return {
        "schema": SCHEMA,
        "timezone": "America/Toronto",
        "generated_at": dt.datetime.now(TZ).replace(microsecond=0).isoformat(),
        "pages": pages,
    }


def sync_index(data: dict, html_path: Path) -> None:
    if not html_path.is_file():
        return
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    html = html_path.read_text(encoding="utf-8")
    pat = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    block = START + "\n" + payload + "\n" + END
    if pat.search(html):
        html = pat.sub(block, html, count=1)
    else:
        # Insert just before internships or weekly-update data, or before app-data.
        anchor = re.search(
            r'<script type="application/json" id="(?:weekly-update-data|internships-data|app-data)">',
            html,
        )
        if anchor:
            html = html[: anchor.start()] + block + "\n" + html[anchor.start() :]
        else:
            print(f"WARNING: could not insert last-updated embed into {html_path}", file=sys.stderr)
            html_path.write_text(html, encoding="utf-8")
            return
    # Prerender the default (home) date so the footer is not empty before JS.
    home = ((data.get("pages") or {}).get("home") or {}).get("date") or ""
    if home:
        long = fmt_long_en(home)
        html, n = re.subn(
            r'(<time id="footerUpdated")([^>]*)(>)(.*?)(</time>)',
            lambda m: f'{m.group(1)} datetime="{home}"{m.group(3)}{long}{m.group(5)}',
            html,
            count=1,
            flags=re.S,
        )
        if n == 0:
            print(f"WARNING: #footerUpdated not found in {html_path}", file=sys.stderr)
    html_path.write_text(html, encoding="utf-8")
    print(f"Synced last-updated.json into {html_path}")


def fmt_long_en(iso: str) -> str:
    months = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ]
    parts = iso.split("-")
    try:
        return f"{months[int(parts[1]) - 1]} {int(parts[2])}, {parts[0]}"
    except Exception:
        return iso


def fmt_long_legal(iso: str) -> str:
    # Legal headings use "5 October 2026"
    months = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ]
    parts = iso.split("-")
    try:
        return f"{int(parts[2])} {months[int(parts[1]) - 1]} {parts[0]}"
    except Exception:
        return iso


LEGAL_FOOTER_TIME_RE = re.compile(
    r'(<time id="footerUpdated")([^>]*)(>)(.*?)(</time>)',
    re.S,
)


def sync_legal(data: dict, repo: Path) -> None:
    pages = data.get("pages") or {}
    for key, rel in LEGAL_KEYS.items():
        path = repo / rel
        if not path.is_file():
            continue
        date = (pages.get(key) or {}).get("date")
        if not date:
            continue
        html = path.read_text(encoding="utf-8")
        long = fmt_long_legal(date)
        if LEGAL_FOOTER_TIME_RE.search(html):
            html = LEGAL_FOOTER_TIME_RE.sub(
                lambda m, d=date, t=long: f'{m.group(1)} datetime="{d}"{m.group(3)}{t}{m.group(5)}',
                html,
                count=1,
            )
            path.write_text(html, encoding="utf-8")
            print(f"Synced last-updated date into {rel}")
        else:
            print(f"WARNING: #footerUpdated not found in {rel}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(ROOT))
    ap.add_argument("--out", default=None, help="Path for last-updated.json (default: <repo>/last-updated.json)")
    ap.add_argument("--index", default=None)
    ap.add_argument("--today", help="Override today's date (YYYY-MM-DD), for tests")
    ap.add_argument("--no-sync", action="store_true", help="Write JSON only; do not patch HTML")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    out = Path(a.out) if a.out else repo / "last-updated.json"
    index = Path(a.index) if a.index else repo / "index.html"
    today = a.today or today_toronto()
    prev = load_prev(out)
    data = build(repo, prev, today)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "today": today, "pages": {k: v["date"] for k, v in data["pages"].items()}}, ensure_ascii=False))
    if not a.no_sync:
        sync_index(data, index)
        sync_legal(data, repo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
