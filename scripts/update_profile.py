"""Refresh the three GitHub statistics in the profile's Neofetch card."""

import json
import os
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CARD = Path(__file__).resolve().parents[1] / "assets" / "neofetch.svg"
QUERY = """
query Profile($login: String!, $after: String) {
  user(login: $login) {
    contributionsCollection { totalCommitContributions }
    repositories(first: 100, after: $after, privacy: PUBLIC, ownerAffiliations: [OWNER]) {
      totalCount
      nodes { isFork stargazerCount }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


def fetch_stats(login, token):
    cursor = None
    stars = 0
    while True:
        payload = {"query": QUERY, "variables": {"login": login, "after": cursor}}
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
        user = result["data"]["user"]
        repos = user["repositories"]
        stars += sum(repo["stargazerCount"] for repo in repos["nodes"] if not repo["isFork"])
        if not repos["pageInfo"]["hasNextPage"]:
            return {
                "repo-count": repos["totalCount"],
                "star-count": stars,
                "commit-count": user["contributionsCollection"]["totalCommitContributions"],
            }
        cursor = repos["pageInfo"]["endCursor"]


def update_card(stats):
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.parse(CARD).getroot()
    changed = False
    for key, count in stats.items():
        node = root.find(f".//*[@id='{key}']")
        if node is None or not isinstance(count, int) or count < 0:
            raise ValueError(f"Invalid statistic: {key}")
        text = f"{count:,}"
        if node.text != text:
            node.text = text
            changed = True
    if changed:
        CARD.write_bytes(ET.tostring(root, encoding="utf-8") + b"\n")


if __name__ == "__main__":
    update_card(fetch_stats(os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"]))
