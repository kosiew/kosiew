#!/usr/bin/env python3
"""Draw an SVG card of PRs a user merged or reviewed in others' public repos.

Usage: GITHUB_TOKEN=... python3 scripts/merged_prs.py USER OUTPUT.svg
"""
import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import date, timedelta
from html import escape

TOP_REPOS = 4
SEARCH_LIMIT = 1000  # GitHub search never returns more results than this
WIDTH, HEIGHT, PAD = 467, 195, 25
BAR_WIDTH = WIDTH - 2 * PAD
REVIEWED_X = WIDTH - PAD
MERGED_X = REVIEWED_X - 85
LANGUAGE_X = MERGED_X - 60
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


def run_search(search, cursor, token):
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
    return result["data"]["search"]


def fetch_repos(search, token, start=date(2008, 1, 1), end=None):
    """Return one repo entry per PR that matches the search."""
    end = end or date.today() + timedelta(days=1)
    dated = f"{search} created:{start}..{end}"
    page = run_search(dated, None, token)
    expected = page["issueCount"]
    if expected > SEARCH_LIMIT and start < end:
        middle = start + (end - start) // 2
        return fetch_repos(search, token, start, middle) + fetch_repos(
            search, token, middle + timedelta(days=1), end
        )
    repos = [node["repository"] for node in page["nodes"] if node]
    while page["pageInfo"]["hasNextPage"]:
        page = run_search(dated, page["pageInfo"]["endCursor"], token)
        repos += [node["repository"] for node in page["nodes"] if node]
    # Fail rather than publish an undercount.
    if len(repos) != expected:
        sys.exit(f"Expected {expected} PRs, got {len(repos)} for: {dated}")
    return repos


def render(user, merged_repos, reviewed_repos):
    repos = merged_repos + reviewed_repos
    merged = Counter(r["nameWithOwner"] for r in merged_repos)
    reviewed = Counter(r["nameWithOwner"] for r in reviewed_repos)
    by_repo = merged + reviewed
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

    rows, y = [], 100
    for name, _ in ranked[:TOP_REPOS]:
        language = languages[name]["name"]
        label = name if len(name) <= 32 else name[:31] + "…"
        rows.append(
            f'<circle cx="{PAD + 5}" cy="{y - 4}" r="5" fill="{escape(colors[language])}"/>'
            f'<text class="repo" x="{PAD + 18}" y="{y}">{escape(label)}</text>'
            f'<text class="lang" x="{LANGUAGE_X}" y="{y}" text-anchor="end">{escape(language)}</text>'
            f'<text class="repo" x="{MERGED_X}" y="{y}" text-anchor="end">{merged[name]}</text>'
            f'<text class="repo" x="{REVIEWED_X}" y="{y}" text-anchor="end">{reviewed[name]}</text>'
        )
        y += 20
    rest = ranked[TOP_REPOS:]
    if rest:
        noun = "project" if len(rest) == 1 else "projects"
        rows.append(
            f'<text class="lang" x="{PAD + 18}" y="{y}">{len(rest)} more {noun}</text>'
            f'<text class="lang" x="{MERGED_X}" y="{y}" text-anchor="end">'
            f"{sum(merged[name] for name, _ in rest)}</text>"
            f'<text class="lang" x="{REVIEWED_X}" y="{y}" text-anchor="end">'
            f"{sum(reviewed[name] for name, _ in rest)}</text>"
        )

    summary = "; ".join(
        f"{name}: {merged[name]} merged, {reviewed[name]} reviewed" for name, _ in ranked
    )
    newline = "\n  "
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">{escape(user)}'s pull requests: {len(merged_repos)} merged, {len(reviewed_repos)} reviewed</title>
  <desc id="desc">{escape(summary)}</desc>
  <style>
    text {{ font-family: 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; }}
    .header {{ font-size: 18px; font-weight: 600; fill: #fff; }}
    .total {{ font-size: 12px; font-weight: 600; fill: #fff; }}
    .repo {{ font-size: 13px; font-weight: 600; fill: #c9c9c9; }}
    .lang {{ font-size: 12px; fill: #9f9f9f; }}
  </style>
  <rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="4.5" fill="#151515" stroke="#e4e2e2"/>
  <text class="header" x="{PAD}" y="35">Open Source Pull Requests</text>
  <text class="total" x="{MERGED_X}" y="78" text-anchor="end">{len(merged_repos)} merged</text>
  <text class="total" x="{REVIEWED_X}" y="78" text-anchor="end">{len(reviewed_repos)} reviewed</text>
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
    others = f"is:pr is:public -user:{user}"
    merged = fetch_repos(f"{others} is:merged author:{user}", token)
    reviewed = fetch_repos(f"{others} reviewed-by:{user} -author:{user}", token)
    if not merged and not reviewed:
        sys.exit(f"No merged or reviewed PRs found for {user}")
    svg = render(user, merged, reviewed)
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    with open(output, "w", encoding="utf-8") as file:
        file.write(svg)


if __name__ == "__main__":
    main()
