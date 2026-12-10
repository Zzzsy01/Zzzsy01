"""Refresh public PR records and activity; use saved JSON files for previews."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html import escape
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

USER = "Zzzsy01"
ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- PR-WALL:START -->", "<!-- PR-WALL:END -->"
ACTIVITY_START, ACTIVITY_END = "<!-- PUBLIC-ACTIVITY:START -->", "<!-- PUBLIC-ACTIVITY:END -->"
BOOKMARKS_START, BOOKMARKS_END = "<!-- BOOKMARKS:START -->", "<!-- BOOKMARKS:END -->"


def get(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-public-widgets"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request("https://api.github.com/" + path, headers=headers), timeout=30) as response:
        return json.load(response)


def badge(label, count, color):
    return (f'<img src="https://img.shields.io/badge/{quote(label.replace("-", "--"))}-{quote(str(count).replace("-", "--"))}-{color}?style=flat-square&amp;labelColor=1a1b27" '
            f'alt="{escape(label)}: {escape(str(count))}" />')


def public_prs(prs):
    return [pr for pr in prs if pr["base"]["repo"].get("private") is False
            and pr["user"]["login"].casefold() == USER.casefold()]


def status(pr):
    if pr["merged"] is True:
        return "merged"
    if pr["state"] == "open":
        return "open"
    if pr["state"] == "closed":
        return "closed-unmerged"
    raise ValueError("Unexpected pull request state")


def fetch_prs():
    prs, page = [], 1
    while True:
        params = urlencode({"q": f"author:{USER} is:pr is:public", "per_page": 100, "page": page})
        result = get("search/issues?" + params)
        if result["incomplete_results"] or result["total_count"] > 1000:
            raise ValueError("GitHub returned incomplete public PR search results")
        for item in result["items"]:
            prs.append(get(item["pull_request"]["url"].removeprefix("https://api.github.com/")))
        if page * 100 >= result["total_count"]:
            break
        page += 1
    return {"user": USER, "updated_at": datetime.now(timezone.utc).isoformat(), "pull_requests": prs}


def snapshot(data):
    prs = []
    for pr in public_prs(data["pull_requests"]):
        status(pr)
        repo = pr["base"]["repo"]
        prs.append({key: pr[key] for key in ("number", "title", "html_url", "state", "merged", "created_at")}
                   | {"user": {"login": USER}, "base": {"repo": {
                       "full_name": repo["full_name"], "private": False,
                       "owner": {"avatar_url": repo["owner"]["avatar_url"]}}}})
    return {"user": USER, "updated_at": data["updated_at"], "pull_requests": prs}


def render_wall(data):
    colors = {"merged": "bb9af7", "open": "9ece6a", "closed-unmerged": "7aa2f7"}
    labels = {"merged": "Merged", "open": "Open", "closed-unmerged": "Closed"}

    prs = public_prs(data["pull_requests"])
    counts = Counter(status(pr) for pr in prs)
    lines = ["#### Pull Requests", "",
             '<p>' + badge("Public_PRs", len(prs), "ff9e64") + " "
             + " ".join(badge(labels[key], counts[key], colors[key]) for key in colors)
             + "</p>", "",
             "| Status | Repository / PR | Summary |", "| --- | --- | --- |"]
    for pr in sorted(prs, key=lambda item: item["created_at"], reverse=True):
        state = status(pr)
        label = {"merged": "`Merged`", "open": "`Open`", "closed-unmerged": "`Closed`"}[state]
        title = escape(pr["title"]).replace("\n", " ").replace("|", "&#124;")
        title = re.sub(r"[\\`*_[\]{}!#]", lambda match: f"&#{ord(match.group())};", title)
        name = pr["base"]["repo"]["full_name"]
        lines.append(f'| {label} | [{name} #{pr["number"]}]({pr["html_url"]}) | {title} |')
    lines.extend(["", f'<sub>Updated {escape(data["updated_at"][:10])} · '
                  f'<a href="https://github.com/search?q=author%3A{USER}+is%3Apr+is%3Apublic&amp;type=pullrequests">'
                  "View all public PRs ↗</a></sub>", ""])
    return "\n".join(lines)


def event_item(event):
    if event.get("public") is not True:
        return None
    repo, payload, kind = event["repo"]["name"], event["payload"], event["type"]
    url = "https://github.com/" + quote(repo, safe="/")
    if kind == "PushEvent":
        label = "🔧 推送到 " + payload["ref"].removeprefix("refs/heads/")
        url += "/commit/" + quote(payload["head"], safe="")
    elif kind in {"PullRequestEvent", "IssuesEvent"}:
        number = payload["number"] if kind == "PullRequestEvent" else payload["issue"]["number"]
        label = ("🌷 PR" if kind == "PullRequestEvent" else "🐛 Issue") + f' #{number} · {payload["action"]}'
        url += ("/pull/" if kind == "PullRequestEvent" else "/issues/") + str(number)
    elif kind == "IssueCommentEvent":
        label = f'💬 讨论 #{payload["issue"]["number"]}'
        url += f'/issues/{payload["issue"]["number"]}#issuecomment-{payload["comment"]["id"]}'
    elif kind == "ReleaseEvent":
        label = "📦 发布 · " + payload["release"]["tag_name"]
        url += "/releases/tag/" + quote(payload["release"]["tag_name"], safe="")
    elif kind == "CreateEvent":
        label = "🌱 创建 " + {"branch": "分支", "tag": "标签", "repository": "仓库"}[payload["ref_type"]]
        if payload["ref_type"] != "repository":
            label += " · " + payload["ref"]
            url += "/tree/" + quote(payload["ref"], safe="")
    elif kind == "WatchEvent":
        label = "⭐ 收藏开源项目"
    else:
        return None
    return {"public": True, "created_at": event["created_at"], "repo": repo, "label": label, "url": url}


def activity_snapshot(repositories, events, starred):
    fields = ("full_name", "private", "fork", "archived", "language", "size", "pushed_at", "html_url")
    return {"user": USER, "updated_at": datetime.now(timezone.utc).isoformat(),
            "repositories": [{key: repo[key] for key in fields} for repo in repositories
                             if repo.get("private") is False and repo["owner"]["login"].casefold() == USER.casefold()],
            "events": sorted([item for event in events if (item := event_item(event)) is not None],
                             key=lambda item: item["created_at"], reverse=True),
            "starred": [{key: repo[key] for key in ("full_name", "html_url", "description", "language", "stargazers_count")}
                        | {"private": False, "avatar_url": repo["owner"]["avatar_url"],
                           "license": repo["license"]["spdx_id"] if repo["license"] else None}
                        for repo in starred if repo.get("private") is False]}


def fetch_activity():
    repositories, events, page = [], [], 1
    while True:
        batch = get(f"users/{USER}/repos?type=owner&per_page=100&page={page}")
        repositories.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    # GitHub exposes at most 300 public events from the past 30 days.
    for page in range(1, 4):
        batch = get(f"users/{USER}/events/public?per_page=100&page={page}")
        events.extend(batch)
        if len(batch) < 100:
            break
    data = activity_snapshot(repositories, events, get(f"users/{USER}/starred?sort=created&direction=desc&per_page=6"))
    for event in data["events"][:5]:
        if "/commit/" in event["url"]:
            commit = get(f'repos/{event["repo"]}/commits/{event["url"].rsplit("/", 1)[1]}')
            event["label"] += " · " + commit["commit"]["message"].splitlines()[0]
    return data


def render_bookmarks(data):
    repos = [repo for repo in data["starred"] if repo.get("private") is False]
    lines = ["#### Recently Starred", "", "<table>"]
    for index, repo in enumerate(repos):
        if index % 2 == 0:
            lines.append("<tr>")
        owner, name = repo["full_name"].split("/", 1)
        description = repo["description"] or "Public repository."
        description = description[:107] + "..." if len(description) > 110 else description
        lines.extend(['<td width="50%" valign="top">',
                      f'<a href="{escape(repo["html_url"], quote=True)}"><strong>{escape(owner)}/{escape(name)}</strong></a><br/>',
                      f'<sub>{escape(description)}</sub><br/>',
                      f'<sub>{escape(repo["language"] or "Misc")} · ★ {repo["stargazers_count"]} · {escape(repo["license"] or "No license")}</sub>',
                      "</td>"])
        if index % 2 == 1 or index == len(repos) - 1:
            lines.append("</tr>")
    lines.extend(["</table>", "", f'<sub><a href="https://github.com/{USER}?tab=stars">View all starred repositories ↗</a></sub>', ""])
    return "\n".join(lines)


def render_activity(data, prs):
    repos = sorted([repo for repo in data["repositories"] if repo.get("private") is False],
                   key=lambda repo: repo["pushed_at"], reverse=True)
    events = sorted([event for event in data["events"] if event.get("public") is True],
                    key=lambda event: event["created_at"], reverse=True)
    forked = sum(repo["fork"] for repo in repos)
    open_prs = sum(status(pr) == "open" for pr in public_prs(prs["pull_requests"]))
    search = "https://github.com/search?" + urlencode({"q": f"author:{USER} is:pr is:open is:public", "type": "pullrequests"})
    issues = "https://github.com/search?" + urlencode({"q": f"author:{USER} is:issue is:public", "type": "issues"})
    lines = ["#### Recent Activity", "",
             "<p>" + " ".join([badge("Public", len(repos), "bb9af7"),
                               badge("Original", len(repos) - forked, "7aa2f7"),
                               badge("Fork", forked, "ff9e64"),
                               f'<a href="{escape(search, quote=True)}">{badge("Open_PRs", open_prs, "9ece6a")}</a>']) + "</p>", ""]

    def event_list(items):
        return ["<ul>"] + [f'<li><code>{escape(item["created_at"][:10])}</code> · '
                           f'<a href="{escape(item["url"], quote=True)}">{escape(item["label"])}</a> '
                           f'<sub>({escape(item["repo"])})</sub></li>' for item in items] + ["</ul>"]

    lines.extend(event_list(events[:5]) if events else ["No recent public activity."])
    lines.extend(["", f'<sub>Synced {escape(data["updated_at"][:10])} · '
                  f'<a href="{escape(issues, quote=True)}">Issues ↗</a> · '
                  f'<a href="https://github.com/{USER}?tab=repositories">All Repositories ↗</a></sub>', ""])
    return "\n".join(lines)


def check():
    closed = {"state": "closed", "merged": False}
    assert status(closed) == "closed-unmerged"
    assert status({"state": "closed", "merged": True}) == "merged"
    assert status({"state": "open", "merged": False}) == "open"
    public = {"base": {"repo": {"private": False}}, "user": {"login": USER}}
    private = {"base": {"repo": {"private": True}}, "user": {"login": USER}}
    assert public_prs([public, private]) == [public]
    push = {"public": True, "type": "PushEvent", "created_at": "2026-09-30T01:00:00Z",
            "repo": {"name": f"{USER}/{USER}"}, "payload": {"ref": "refs/heads/main", "head": "abc123"}}
    assert event_item(push)["url"].endswith("/commit/abc123")
    assert event_item(push | {"public": False}) is None
    assert event_item(push | {"type": "DeleteEvent"}) is None
    pr_event = push | {"type": "PullRequestEvent", "payload": {"number": 5, "action": "opened"}}
    assert event_item(pr_event)["url"].endswith("/pull/5")
    repo = {"full_name": f"{USER}/{USER}", "private": False, "owner": {"login": USER},
            "fork": False, "archived": False, "language": None, "size": 1,
            "pushed_at": push["created_at"], "html_url": f"https://github.com/{USER}/{USER}"}
    older = push | {"created_at": "2026-09-29T01:00:00Z"}
    data = activity_snapshot([repo, repo | {"private": True}], [older, push, push | {"public": False}], [])
    assert len(data["repositories"]) == 1 and len(data["events"]) == 2
    assert data["events"][0]["created_at"] == push["created_at"]
    assert "<script>" not in render_activity(data | {"events": [event_item(push) | {"label": "<script>alert(1)</script>"}]}, {"pull_requests": []})
    assert "<table>" in render_bookmarks(data)
    assert "License-Apache--2.0-" in badge("License", "Apache-2.0", "90BBA7")
    print("Public PR classification, privacy filtering, event links, ordering and escaping passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-file", type=Path)
    parser.add_argument("--activity-from-file", type=Path)
    parser.add_argument("--output", type=Path, help="Write a preview only; leave README and snapshot unchanged")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check()
        return
    data = snapshot(json.loads(args.from_file.read_text(encoding="utf-8")) if args.from_file else fetch_prs())
    activity = json.loads(args.activity_from_file.read_text(encoding="utf-8")) if args.activity_from_file else fetch_activity()
    blocks = [(START, END, render_wall(data)), (ACTIVITY_START, ACTIVITY_END, render_activity(activity, data)),
              (BOOKMARKS_START, BOOKMARKS_END, render_bookmarks(activity))]
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text("\n\n".join(block[2] for block in blocks), encoding="utf-8")
        return
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    for start, end, content in blocks:
        if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
            raise ValueError(f"README must contain one ordered {start} marker pair")
        text = text[:text.index(start) + len(start)] + "\n\n" + content + "\n" + text[text.index(end):]
    # Fetch and render everything before writing; an API failure preserves the saved displays.
    target = ROOT / "assets/data/public-prs.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target.parent / "public-activity.json").write_text(json.dumps(activity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    readme.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
