"""Refresh the account age and any public statistics displayed in the README."""

import json
import os
import re
import urllib.request
from calendar import monthrange
from datetime import date, datetime, timezone
from pathlib import Path

README = Path(__file__).resolve().parents[1] / "README.md"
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


def update_readme(path, stats):
    original = path.read_bytes().decode("utf-8")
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
    updated = before + start + panel + end + after
    if updated != original:
        path.write_bytes(updated.encode("utf-8"))


if __name__ == "__main__":
    update_readme(README, fetch_stats(os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"]))
