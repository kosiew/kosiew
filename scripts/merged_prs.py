#!/usr/bin/env python3
"""Draw an SVG card of a user's merged PRs in other people's public repos.

Usage: GITHUB_TOKEN=... python3 scripts/merged_prs.py USER OUTPUT.svg
"""
import json
import os
import sys
import urllib.request
from collections import Counter
from html import escape

TOP_REPOS = 5
WIDTH, HEIGHT, PAD = 467, 195, 25
BAR_WIDTH = WIDTH - 2 * PAD
NO_LANGUAGE = {"name": "Other", "color": "#858585"}

QUERY = """
query($search: String!, $cursor: String) {
  search(query: $search, type: ISSUE, first: 100, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest {
      repository { nameWithOwner primaryLanguage { name color } }
    } }
  }
}"""


def fetch_repos(user, token):
    """Return one repo entry per merged PR."""
    search = f"author:{user} is:pr is:merged is:public -user:{user}"
    repos, cursor = [], None
    while True:
        body = {"query": QUERY, "variables": {"search": search, "cursor": cursor}}
        request = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}", "User-Agent": "merged-prs-card"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
        if result.get("errors"):
            sys.exit(f"GitHub API error: {result['errors']}")
        page = result["data"]["search"]
        repos += [node["repository"] for node in page["nodes"] if node]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    # GitHub search returns at most 1,000 results; fail rather than undercount.
    if not repos or len(repos) != page["issueCount"]:
        sys.exit(f"Expected {page['issueCount']} merged PRs, got {len(repos)}")
    return repos


def render(user, repos):
    by_repo = Counter(r["nameWithOwner"] for r in repos)
    languages = {
        r["nameWithOwner"]: r["primaryLanguage"] or NO_LANGUAGE for r in repos
    }
    by_language = Counter()
    colors = {}
    for name, count in by_repo.items():
        language = languages[name]
        by_language[language["name"]] += count
        colors[language["name"]] = language["color"] or NO_LANGUAGE["color"]

    ranked = sorted(by_repo.items(), key=lambda item: (-item[1], item[0].lower()))
    total = len(repos)

    bar, x = [], 0.0
    for name, count in by_language.most_common():
        width = BAR_WIDTH * count / total
        bar.append(
            f'<rect x="{PAD + x:.2f}" y="50" width="{width:.2f}" height="8" '
            f'fill="{escape(colors[name])}"/>'
        )
        x += width

    rows, y = [], 82
    for name, count in ranked[:TOP_REPOS]:
        language = languages[name]["name"]
        label = name if len(name) <= 36 else name[:35] + "…"
        rows.append(
            f'<circle cx="{PAD + 5}" cy="{y - 4}" r="5" fill="{escape(colors[language])}"/>'
            f'<text class="repo" x="{PAD + 18}" y="{y}">{escape(label)}</text>'
            f'<text class="lang" x="{WIDTH - PAD - 45}" y="{y}" text-anchor="end">{escape(language)}</text>'
            f'<text class="repo" x="{WIDTH - PAD}" y="{y}" text-anchor="end">{count}</text>'
        )
        y += 20
    rest = ranked[TOP_REPOS:]
    if rest:
        noun = "project" if len(rest) == 1 else "projects"
        rows.append(
            f'<text class="lang" x="{PAD + 18}" y="{y}">{len(rest)} more {noun}</text>'
            f'<text class="lang" x="{WIDTH - PAD}" y="{y}" text-anchor="end">'
            f"{sum(count for _, count in rest)}</text>"
        )

    summary = ", ".join(f"{name}: {count}" for name, count in ranked)
    newline = "\n  "
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">{escape(user)}'s merged pull requests: {total}</title>
  <desc id="desc">{escape(summary)}</desc>
  <style>
    text {{ font-family: 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; }}
    .header {{ font-size: 18px; font-weight: 600; fill: #fff; }}
    .repo {{ font-size: 13px; font-weight: 600; fill: #c9c9c9; }}
    .lang {{ font-size: 12px; fill: #9f9f9f; }}
  </style>
  <rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="4.5" fill="#151515" stroke="#e4e2e2"/>
  <text class="header" x="{PAD}" y="35">Merged Pull Requests</text>
  <text class="header" x="{WIDTH - PAD}" y="35" text-anchor="end">{total}</text>
  <clipPath id="bar"><rect x="{PAD}" y="50" width="{BAR_WIDTH}" height="8" rx="4"/></clipPath>
  <g clip-path="url(#bar)">{"".join(bar)}</g>
  {newline.join(rows)}
</svg>
"""


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set")
    user, output = sys.argv[1:]
    svg = render(user, fetch_repos(user, token))
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    with open(output, "w", encoding="utf-8") as file:
        file.write(svg)


if __name__ == "__main__":
    main()
