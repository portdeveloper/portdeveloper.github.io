#!/usr/bin/env python3
"""Cross-post missing (or specific) articles to Medium via agent-desktop.

Medium deprecated its public write API and no longer issues integration tokens,
so this script drives your signed-in Medium Chrome window through Medium's
official web importer (https://medium.com/p/import), which preserves
rel="canonical" pointing back to https://portdeveloper.github.io/articles/<slug>.html.

Usage:
  python3 publish_medium.py --dry-run                       # list missing articles
  python3 publish_medium.py                                 # import & publish all missing
  python3 publish_medium.py articles-src/<slug>.md          # import & publish one article
  python3 publish_medium.py --window-id w-90                # target a specific Chrome window

Requires:
  - agent-desktop installed on PATH (macOS Accessibility granted for Chrome)
  - A Google Chrome window signed in to Medium (@port_dev)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from build import SITE_URL, parse_md

REPO = Path(__file__).resolve().parent
SRC = REPO / "articles-src"
MEDIUM_FEED = "https://medium.com/feed/@port_dev"


def _norm_title(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def fetch_medium_titles() -> set[str]:
    req = urllib.request.Request(MEDIUM_FEED, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        root = ET.fromstring(resp.read())
    titles = set()
    for it in root.findall("./channel/item"):
        t = (it.findtext("title") or "").strip()
        if t:
            titles.add(_norm_title(t))
    return titles


def find_missing_articles() -> list[tuple[Path, dict]]:
    published = fetch_medium_titles()
    missing: list[tuple[Path, dict]] = []
    for p in sorted(SRC.glob("*.md")):
        front, _ = parse_md(p)
        if front.get("medium_url"):
            continue
        if _norm_title(front["title"]) not in published:
            missing.append((p, front))
    missing.sort(key=lambda pair: pair[1]["published_at"], reverse=True)
    return missing


def insert_medium_url(md_path: Path, medium_url: str) -> None:
    """Append `medium_url: "<url>"` to YAML frontmatter, preserving the rest."""
    text = md_path.read_text(encoding="utf-8")
    if not text.startswith("---\n") or "\nmedium_url:" in text:
        return
    end = text.index("\n---\n", 4)
    insertion = f'\nmedium_url: "{medium_url}"'
    md_path.write_text(text[:end] + insertion + text[end:], encoding="utf-8")


def ad(*args: str) -> dict:
    r = subprocess.run(["agent-desktop", *args], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"ok": False, "raw": r.stdout + r.stderr}


def in_webarea(m: dict) -> bool:
    return any(p == "webarea" or p.startswith("webarea:") for p in m.get("path", []))


def find_medium_window(explicit_id: str | None) -> str:
    if explicit_id:
        return explicit_id
    wins = ad("list-windows", "--app", "Google Chrome")
    candidates = wins.get("data") or []
    for w in candidates:
        wid = w["id"]
        addr = ad("find", "--app", "Google Chrome", "--window-id", wid, "--role", "textfield", "--name", "Address")
        if addr.get("ok"):
            for m in addr["data"]["matches"]:
                if "medium.com" in (m.get("value") or ""):
                    return wid
        tabs = ad("find", "--app", "Google Chrome", "--window-id", wid, "--role", "radiobutton")
        if tabs.get("ok"):
            for m in tabs["data"]["matches"]:
                if "tablist" in m.get("path", []) and "medium" in (m.get("name") or "").lower():
                    return wid
    raise SystemExit(
        "ERROR: Could not find a Chrome window with Medium open.\n"
        "Open https://medium.com/me/stories in your signed-in Chrome profile and re-run."
    )


def find_one(wid: str, role: str, name: str | None = None, *, exact: bool = False, webarea_only: bool = True) -> dict | None:
    cmd = ["find", "--app", "Google Chrome", "--window-id", wid, "--role", role]
    if name:
        cmd += ["--name", name]
    d = ad(*cmd)
    if not d.get("ok"):
        return None
    for m in d["data"]["matches"]:
        if webarea_only and not in_webarea(m):
            continue
        if exact and m.get("name") != name:
            continue
        if m.get("ref_id"):
            return m
    return None


def wait_for(wid: str, role: str, name: str, *, timeout: float = 20, exact: bool = False, webarea_only: bool = True) -> dict | None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        m = find_one(wid, role, name, exact=exact, webarea_only=webarea_only)
        if m:
            return m
        time.sleep(0.8)
    return None


def get_url(wid: str) -> str:
    m = find_one(wid, "textfield", "Address", webarea_only=False)
    return (m or {}).get("value") or ""


def wait_url_contains(wid: str, substr: str, timeout: float = 20) -> str:
    t0 = time.time()
    while time.time() - t0 < timeout:
        u = get_url(wid)
        if substr in u:
            return u
        time.sleep(0.8)
    return ""


def goto_import_page(wid: str) -> dict | None:
    uf = find_one(wid, "textfield", "http://www.yoursite.org/your-post")
    if uf:
        return uf
    imp_link = find_one(wid, "link", "Import a story", exact=True)
    if not imp_link:
        stories = wait_for(wid, "link", "Stories", timeout=8, exact=True)
        if stories:
            ad("click", stories["ref_id"])
            imp_link = wait_for(wid, "link", "Import a story", timeout=6, exact=True)
        if not imp_link:
            rel = find_one(wid, "button", "Reload", webarea_only=False)
            if rel:
                ad("click", rel["ref_id"])
            imp_link = wait_for(wid, "link", "Import a story", timeout=12, exact=True)
    if not imp_link:
        # Fallback: open /p/import directly in the focused Medium window
        subprocess.run(["open", "-a", "Google Chrome", "https://medium.com/p/import"])
        return wait_for(wid, "textfield", "http://www.yoursite.org/your-post", timeout=15)
    ad("click", imp_link["ref_id"])
    return wait_for(wid, "textfield", "http://www.yoursite.org/your-post", timeout=15)


def import_and_publish(wid: str, front: dict, prev_urls: set[str]) -> str:
    slug = front["slug"]
    url = f"{SITE_URL}/articles/{slug}.html"
    desc = (front.get("description") or "").strip()
    if len(desc) > 138:
        desc = desc[:135].rsplit(" ", 1)[0] + "..."

    url_field = goto_import_page(wid)
    if not url_field:
        raise RuntimeError(f"Could not open Medium importer (current url: {get_url(wid)})")

    ad("set-value", url_field["ref_id"], url)
    imp_btn = wait_for(wid, "button", "Import", timeout=10, exact=True)
    if not imp_btn:
        raise RuntimeError("Import button not found")
    ad("click", imp_btn["ref_id"])

    see_btn = wait_for(wid, "button", "See your story", timeout=30, exact=True)
    if not see_btn:
        raise RuntimeError(f"See your story did not appear (current url: {get_url(wid)})")
    ad("click", see_btn["ref_id"])

    wait_url_contains(wid, "/edit", timeout=15)
    time.sleep(2.0)

    # Advance /edit -> /submission (retry up to 3x in case draft is still saving)
    reached_sub = False
    for _ in range(3):
        if "/submission" in get_url(wid):
            reached_sub = True
            break
        pub_btn = wait_for(wid, "button", "Publish", timeout=12, exact=True)
        if not pub_btn:
            break
        if "disabled" in (pub_btn.get("states") or []):
            time.sleep(2.0)
            continue
        ad("click", pub_btn["ref_id"])
        if wait_url_contains(wid, "/submission", timeout=8):
            reached_sub = True
            break
        time.sleep(1.5)

    if not reached_sub:
        raise RuntimeError(f"Did not reach Medium submission screen (current url: {get_url(wid)})")

    sub_field = wait_for(wid, "textfield", "Story preview subtitle", timeout=12)
    if sub_field and desc:
        ad("set-value", sub_field["ref_id"], desc)
        time.sleep(0.4)

    final_pub = wait_for(wid, "button", "Publish", timeout=10, exact=True)
    if not final_pub:
        raise RuntimeError("Final Publish button not found")
    ad("click", final_pub["ref_id"])

    t0 = time.time()
    while time.time() - t0 < 20:
        cur = get_url(wid).split("?")[0]
        if "/@port_dev/" in cur and cur not in prev_urls:
            prev_urls.add(cur)
            return f"https://{cur}"
        time.sleep(1.0)

    raise RuntimeError(f"Did not redirect to published Medium URL (stuck at {get_url(wid)})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("md_paths", nargs="*", type=Path, help="Specific articles-src/*.md files (default: all missing from Medium RSS)")
    parser.add_argument("--dry-run", action="store_true", help="Only print which articles are missing on Medium")
    parser.add_argument("--window-id", default=None, help="Explicit Chrome window ID from `agent-desktop list-windows`")
    args = parser.parse_args()

    if args.md_paths:
        targets = [(p, parse_md(p)[0]) for p in args.md_paths]
    else:
        targets = find_missing_articles()

    if not targets:
        print("All articles in articles-src/ are already on Medium.")
        return 0

    if args.dry_run:
        print(f"Missing on Medium ({len(targets)}):")
        for p, front in targets:
            print(f"  - {front['slug']} ({front['title']})")
        return 0

    wid = find_medium_window(args.window_id)
    ad("--headed", "focus-window", "--window-id", wid)
    time.sleep(0.8)

    prev_urls: set[str] = set()
    cur = get_url(wid).split("?")[0]
    if "/@port_dev/" in cur:
        prev_urls.add(cur)

    for idx, (p, front) in enumerate(targets, 1):
        print(f"[{idx}/{len(targets)}] Importing {front['slug']} ...", flush=True)
        pub_url = import_and_publish(wid, front, prev_urls)
        insert_medium_url(p, pub_url)
        print(f"  published: {pub_url} (saved medium_url to {p.name})", flush=True)
        time.sleep(1.5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
