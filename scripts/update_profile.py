"""Refresh the editable profile in README.md and render it as a static SVG."""

import json
import os
import re
import textwrap
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from calendar import monthrange
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path

README = Path(__file__).resolve().parents[1] / "README.md"
COLORS = {
    "bio": "#95bfff",
    "langs": "#78cacf",
    "focus": "#b5abeb",
    "contact": "#8ed1b9",
    "stats": "#95cbe8",
}
QUERY = """
query Profile($login: String!, $after: String, $issues: String!, $prs: String!) {
  issues: search(type: ISSUE, query: $issues) { issueCount }
  prs: search(type: ISSUE, query: $prs) { issueCount }
  user(login: $login) {
    createdAt
    followers { totalCount }
    following { totalCount }
    contributionsCollection { totalCommitContributions }
    repositories(first: 100, after: $after, privacy: PUBLIC, ownerAffiliations: [OWNER]) {
      totalCount
      nodes { isFork stargazerCount forkCount }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


def account_age(created, today):
    months = (today.year - created.year) * 12 + today.month - created.month
    year, month = today.year, today.month
    if min(created.day, monthrange(year, month)[1]) > today.day:
        months -= 1
        year, zero_based_month = divmod(year * 12 + month - 2, 12)
        month = zero_based_month + 1
    anniversary = date(year, month, min(created.day, monthrange(year, month)[1]))
    years, months = divmod(months, 12)
    days = (today - anniversary).days
    return ", ".join(f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in
                     ((years, "year"), (months, "month"), (days, "day")))


def fetch_stats(login, token):
    variables = {
        "login": login, "after": None,
        "issues": f"author:{login} is:public is:issue",
        "prs": f"author:{login} is:public is:pr",
    }
    stars = forks = 0
    while True:
        payload = {"query": QUERY, "variables": variables}
        request = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "User-Agent": "github-profile-neofetch"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
        if result.get("errors"):
            raise RuntimeError("; ".join(error["message"] for error in result["errors"]))
        data = result["data"]
        user = data["user"]
        repos = user["repositories"]
        for repo in repos["nodes"]:
            if not repo["isFork"]:
                stars += repo["stargazerCount"]
                forks += repo["forkCount"]
        if not repos["pageInfo"]["hasNextPage"]:
            created = date.fromisoformat(user["createdAt"][:10])
            return {
                "Created": created.isoformat(),
                "Uptime": account_age(created, datetime.now(timezone.utc).date()),
                "Repos": repos["totalCount"],
                "Stars": stars,
                "Followers": user["followers"]["totalCount"],
                "Following": user["following"]["totalCount"],
                "Commits (1y)": user["contributionsCollection"]["totalCommitContributions"],
                "Forks": forks,
                "Issues": data["issues"]["issueCount"],
                "PRs": data["prs"]["issueCount"],
            }
        variables["after"] = repos["pageInfo"]["endCursor"]


def update_fields(original, stats):
    start = "<!-- neofetch:start -->"
    end = "<!-- neofetch:end -->"
    before, rest = original.split(start)
    panel, after = rest.split(end)
    # Only update rows the author has kept in the profile.
    for label, value in stats.items():
        text = f"{value:,}" if isinstance(value, int) else value
        pattern = rf"(<p>\s*<b>{re.escape(label)}</b>[ \t]*)[^<\r\n]*(?=</p>)"
        panel, matches = re.subn(pattern, lambda match: match[1] + text, panel)
        if matches > 1:
            raise ValueError(f"Duplicate statistic: {label}")
    return before + start + panel + end + after


def columns(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def wrap_value(value, limit):
    for line in textwrap.wrap(value, width=limit, break_on_hyphens=False):
        # A full-width character occupies two terminal cells.
        while columns(line) > limit:
            split = limit
            while columns(line[:split]) > limit:
                split -= 1
            yield line[:split]
            line = line[split:].lstrip()
        yield line


def render_card(readme):
    panel = readme.split("<!-- neofetch:start -->")[1].split("<!-- neofetch:end -->")[0]
    source = panel.split("```html", 1)[1].split("```", 1)[0]
    root = ET.fromstring(f"<profile>{source}</profile>")
    portrait = root.findtext("pre").strip("\r\n").splitlines()
    elements = []

    def write(x, y, text, color, size=14, weight=400):
        width = columns(text) * size * 0.55
        if width:
            elements.append(
                f'<text x="{x:g}" y="{y}" font-size="{size}" font-weight="{weight}" '
                f'fill="{color}" textLength="{width:g}" lengthAdjust="spacingAndGlyphs">'
                f'{escape(text, quote=False)}</text>'
            )
        return width

    for i, line in enumerate(portrait):
        # Keep leading and repeated cells when an SVG viewer collapses ASCII spaces.
        write(18, 40 + 14 * i, line.replace(" ", "\u00a0"), "#82b8f3", size=9.5)

    left, right = 381, 850
    y = 28
    for group in root.findall("./div/div"):
        color = COLORS.get(group.get("class"), COLORS["bio"])
        heading = group.findtext("strong").strip()
        start = left + write(left, y, heading, color, weight=600) + 9
        elements.append(f'<path d="M{start:g} {y-5} H{right}" stroke="#778ba0" stroke-dasharray="5 3"/>')
        y += 21
        for row in group.findall("p"):
            label = row.find("b")
            key = label.text.strip() + ":"
            value = (label.tail or "").strip()
            start = left + write(left, y, key, color, weight=600) + 10
            lines = list(wrap_value(value, max(2, 57 - columns(key)))) or [""]
            for index, line in enumerate(lines):
                x = right - columns(line) * 7.7
                if index == 0 and x > start + 8:
                    elements.append(
                        f'<path d="M{start:g} {y} H{x-8:g}" stroke="#778ba0" '
                        'stroke-width="2" stroke-linecap="round" stroke-dasharray="0.1 7.6"/>'
                    )
                write(x, y, line, "#e0ebf4")
                y += 21
        y += 14

    height = max(60 + 14 * (len(portrait) - 1), y - 12)
    content = "\n".join(elements)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="868" height="{height}" '
        f'viewBox="0 0 868 {height}" role="img" aria-labelledby="title">\n'
        '<title id="title">Blue ASCII Stitch and Wu Xuefei’s GitHub profile</title>\n'
        '<rect width="100%" height="100%" fill="#141e2a" stroke="#2d4054"/>\n'
        '<g font-family="Consolas, Menlo, monospace">\n'
        f'{content}\n</g>\n</svg>\n'
    )


def update_readme(path, stats):
    original = path.read_bytes().decode("utf-8")
    updated = update_fields(original, stats)
    graphic = render_card(updated).encode("utf-8")
    card = path.parent / "assets" / "neofetch.svg"
    card.parent.mkdir(exist_ok=True)
    if not card.exists() or card.read_bytes() != graphic:
        card.write_bytes(graphic)
    if updated != original:
        path.write_bytes(updated.encode("utf-8"))


if __name__ == "__main__":
    update_readme(README, fetch_stats(os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"]))
