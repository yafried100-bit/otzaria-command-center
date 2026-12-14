#!/usr/bin/env python3
"""Otzaria Command Center: GitHub snapshot (read-only).

Reads public data of a GitHub organization (repositories, issues, pull
requests, milestones, releases, labels) and writes one compact JSON file.
It only sends GET requests. It never creates, edits or deletes anything.

Usage:
    GITHUB_TOKEN=... python3 fetch_snapshot.py ORG OUT.json [--days 120] [--include-forks]
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
ORG = sys.argv[1]
OUT = sys.argv[2]
DAYS = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 120
INCLUDE_FORKS = "--include-forks" in sys.argv
NOW = dt.datetime.now(dt.timezone.utc)
SINCE = (NOW - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
CLOSE_RE = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+(?:([\w.-]+)/([\w.-]+))?#(\d+)", re.I)
errors = []
calls = 0


def request(url):
    """GET one URL with retries; returns (json, next_url)."""
    global calls
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "otzaria-command-center-sync"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(4):
        calls += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                link = r.headers.get("Link", "")
                nxt = re.search(r'<([^>]+)>;\s*rel="next"', link)
                return json.loads(r.read() or b"null"), (nxt.group(1) if nxt else None)
        except urllib.error.HTTPError as e:
            remaining = e.headers.get("X-RateLimit-Remaining")
            if e.code in (403, 429) and remaining == "0":
                wait = max(5, int(e.headers.get("X-RateLimit-Reset", "0")) - int(time.time()) + 2)
                if wait > 900:
                    raise SystemExit(f"rate limit reset is {wait}s away, stopping")
                time.sleep(wait)
                continue
            if e.code in (404, 410, 451):
                errors.append(f"{url}: HTTP {e.code}")
                return None, None
            if e.code >= 500 and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            errors.append(f"{url}: HTTP {e.code}")
            return None, None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            errors.append(f"{url}: {e}")
            return None, None
    return None, None


def get_all(path):
    url, out = f"{API}/{path}", []
    while url:
        data, url = request(url)
        if isinstance(data, list):
            out += data
        elif data is not None:
            out.append(data)
    return out


def get_one(path):
    return request(f"{API}/{path}")[0]


def per_repo(r):
    name = r["name"]
    res = {"issues": [], "prs": [], "ms": [], "rel": [], "labels": []}
    items = {}
    for it in get_all(f"repos/{ORG}/{name}/issues?state=open&per_page=100") + \
            get_all(f"repos/{ORG}/{name}/issues?state=closed&since={SINCE}&per_page=100"):
        items[it["number"]] = it
    open_prs = {p["number"]: p for p in get_all(f"repos/{ORG}/{name}/pulls?state=open&per_page=100")}
    for n, it in items.items():
        base = {"r": name, "n": n, "t": it["title"], "c": it["created_at"], "u": it["updated_at"],
                "x": it.get("closed_at"), "au": (it.get("user") or {}).get("login") or "ghost",
                "a": [a["login"] for a in it.get("assignees") or []],
                "l": [l["name"] for l in it.get("labels", [])],
                "m": (it.get("milestone") or {}).get("title")}
        if "pull_request" in it:
            p = open_prs.get(n, {})
            merged = (it["pull_request"] or {}).get("merged_at")
            state = "merged" if merged else it["state"]
            if state == "open" and (p.get("draft") or it.get("draft")):
                state = "draft"
            ci = []
            for m in CLOSE_RE.finditer(it.get("body") or ""):
                owner, repo, num = m.groups()
                if owner and owner.lower() != ORG.lower():
                    continue
                ci.append([repo or name, int(num)])
            res["prs"].append({**base, "s": state, "mg": merged, "br": (p.get("head") or {}).get("ref") or "",
                               "rr": [u["login"] for u in p.get("requested_reviewers") or []]
                                     + [t["name"] for t in p.get("requested_teams") or []],
                               "rv": [], "rd": None, "ci": ci})
        else:
            res["issues"].append({**base, "s": it["state"], "sr": it.get("state_reason") or "", "lp": []})
    for pr in res["prs"]:
        if pr["s"] != "open":
            continue
        latest = {}
        for rv in get_all(f"repos/{ORG}/{name}/pulls/{pr['n']}/reviews?per_page=100"):
            u = (rv.get("user") or {}).get("login")
            if u and rv["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                latest[u] = rv["state"]
            elif u and rv["state"] == "COMMENTED" and u not in latest:
                latest[u] = "COMMENTED"
        pr["rv"] = [[u, s] for u, s in latest.items()]
        states = set(latest.values())
        pr["rd"] = ("CHANGES_REQUESTED" if "CHANGES_REQUESTED" in states
                    else "APPROVED" if "APPROVED" in states else "REVIEW_REQUIRED")
    for m in get_all(f"repos/{ORG}/{name}/milestones?state=all&per_page=100"):
        res["ms"].append({"r": name, "n": m["number"], "t": m["title"], "due": m.get("due_on"), "s": m["state"],
                          "d": (m.get("description") or "")[:300], "o": m["open_issues"], "c": m["closed_issues"]})
    for rel in get_one(f"repos/{ORG}/{name}/releases?per_page=10") or []:
        res["rel"].append({"r": name, "tag": rel["tag_name"], "t": rel.get("name") or rel["tag_name"],
                           "d": rel.get("published_at"), "pre": rel["prerelease"], "draft": rel["draft"]})
    res["labels"] = [(l["name"], l["color"]) for l in get_all(f"repos/{ORG}/{name}/labels?per_page=100")]
    return res


def main():
    repos = get_all(f"orgs/{ORG}/repos?per_page=100&type=public")
    if not repos:
        raise SystemExit("no repositories returned; refusing to write an empty snapshot")
    snap = {"org": ORG, "fetchedAt": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "windowDays": DAYS,
            "source": "GitHub REST API (קריאה בלבד, GitHub Actions)",
            "repos": [{"n": r["name"], "d": r.get("description") or "", "arch": r["archived"], "priv": r["private"],
                       "fork": r["fork"], "hi": r["has_issues"], "lang": r.get("language"), "p": r["pushed_at"],
                       "oi": r["open_issues_count"], "op": 0} for r in repos],
            "issues": [], "prs": [], "milestones": [], "releases": [], "projects": [], "members": []}
    labels = {}
    for r in repos:
        if r["archived"] or (r["fork"] and not INCLUDE_FORKS):
            continue
        res = per_repo(r)
        snap["issues"] += res["issues"]
        snap["prs"] += res["prs"]
        snap["milestones"] += res["ms"]
        snap["releases"] += res["rel"]
        for ln, c in res["labels"]:
            labels.setdefault(ln, {"c": c, "repos": 0})["repos"] += 1
    snap["labels"] = labels
    snap["members"] = [{"l": m["login"], "name": ""} for m in get_all(f"orgs/{ORG}/public_members?per_page=100")]
    snap["errors"] = errors[:30]
    snap["apiCalls"] = calls
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))
    print(f"repos={len(repos)} issues={len(snap['issues'])} prs={len(snap['prs'])} "
          f"milestones={len(snap['milestones'])} releases={len(snap['releases'])} "
          f"calls={calls} errors={len(errors)}")


if __name__ == "__main__":
    main()
