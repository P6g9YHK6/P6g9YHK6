#!/usr/bin/env python3
# generates the green terminal stat cards used in the profile README
# usage: GITHUB_TOKEN=... python3 cards.py <user> <out_dir>

import datetime
import json
import os
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from html import escape
from zoneinfo import ZoneInfo

BG = "#0d1117"
GREEN = "#00ff41"
DIM = "#003b00"
TEXT = "#c9d1d9"
MUTED = "#6e7681"
RED = "#ff0040"
FONT = "'Fira Code','JetBrains Mono',Consolas,monospace"

QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    followers { totalCount }
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        isFork
        stargazerCount
        releases(first: 1, orderBy: {field: CREATED_AT, direction: DESC}) {
          nodes { tagName publishedAt }
        }
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


YEARS_QUERY = """
query($login: String!) {
  user(login: $login) { contributionsCollection { contributionYears } }
}
"""

YEAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
  }
}
"""

TZ = ZoneInfo("Europe/Zurich")
# daily forgejo counts, pushed here from the homelab by the streak-feed job on forgejo
FORGEJO_DAYS = "https://raw.githubusercontent.com/{user}/{user}/forgejo-data/forgejo-days.json"


# law texts in markdown, they drown out every real language
LANGS_SKIP_PREFIX = "lex-helvetica"
# mostly upstream code, but github does not flag them as forks
LANGS_SKIP = {"panda", "SunnyPilot-TeslaHW1"}


def fetch(user, token, query=QUERY, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": {"login": user, **variables}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if "errors" in body:
        raise SystemExit(body["errors"])
    return body["data"]["user"]


def github_days(user, token):
    years = fetch(user, token, YEARS_QUERY)["contributionsCollection"]["contributionYears"]
    days = {}
    for y in years:
        cc = fetch(user, token, YEAR_QUERY, **{"from": f"{y}-01-01T00:00:00Z", "to": f"{y}-12-31T23:59:59Z"})
        for w in cc["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                if d["contributionCount"]:
                    days[d["date"]] = d["contributionCount"]
    return days


def forgejo_days(user):
    # no fallback: failing here skips the publish step, so the last good cards stay up
    for attempt in range(3):
        try:
            with urllib.request.urlopen(FORGEJO_DAYS.format(user=user), timeout=30) as r:
                return json.load(r)
        except (OSError, ValueError) as e:
            error = e
            if attempt < 2:
                time.sleep(5)
    raise SystemExit(f"no forgejo days, keeping the previous cards: {error}")


def frame(width, height, title, inner):
    # shared chrome: scanlines, a fake window bar and a blinking cursor
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<defs>
  <pattern id="scan" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="{GREEN}" opacity="0.04"/></pattern>
  <style>
    text {{ font-family: {FONT}; }}
    .t {{ fill: {GREEN}; font-size: 15px; font-weight: 700; }}
    .l {{ fill: {TEXT}; font-size: 13px; }}
    .v {{ fill: {GREEN}; font-size: 13px; font-weight: 700; }}
    .m {{ fill: {MUTED}; font-size: 11px; }}
    .cur {{ animation: blink 1s steps(1) infinite; }}
    .in {{ animation: fade .4s ease-out backwards; }}
    @keyframes blink {{ 50% {{ opacity: 0; }} }}
    @keyframes fade {{ from {{ opacity: 0; }} }}
  </style>
</defs>
<rect width="{width}" height="{height}" rx="8" fill="{BG}"/>
<rect width="{width}" height="{height}" rx="8" fill="url(#scan)"/>
<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" fill="none" stroke="{DIM}"/>
<circle cx="18" cy="16" r="5" fill="{RED}"/><circle cx="34" cy="16" r="5" fill="#ffbd2e"/><circle cx="50" cy="16" r="5" fill="{GREEN}"/>
<text x="70" y="21" class="m">root@p6g9yhk6: ~</text>
<text x="20" y="50" class="t">{escape(title)}<tspan class="cur">_</tspan></text>
{inner}
</svg>
"""


def stats_card(u, merged, forgejo):
    cc = u["contributionsCollection"]
    year = [d["date"] for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    repos = [r for r in u["repositories"]["nodes"] if not r["isFork"]]
    rows = [
        ("stars.collected", sum(r["stargazerCount"] for r in u["repositories"]["nodes"])),
        ("commits.365d", cc["totalCommitContributions"]),
        ("private+forgejo.365d", cc["restrictedContributionsCount"] + sum(forgejo.get(d, 0) for d in year)),
        ("pull_requests.365d", cc["totalPullRequestContributions"]),
        ("issues.opened.365d", cc["totalIssueContributions"]),
        ("contributions.365d", sum(merged.get(d, 0) for d in year)),
        ("repos.original", len(repos)),
        ("agents.following", u["followers"]["totalCount"]),
    ]
    out = []
    for i, (k, v) in enumerate(rows):
        y = 82 + i * 22
        dots = "." * (24 - len(k))
        out.append(
            f'<g class="in" style="animation-delay:{i * 120}ms">'
            f'<text x="20" y="{y}" class="l">&gt; {k}<tspan fill="{DIM}">{dots}</tspan></text>'
            f'<text x="330" y="{y}" class="v" text-anchor="end">{v:,}</text></g>'
        )
    out.append(f'<text x="20" y="{82 + len(rows) * 22 + 4}" class="m">[ok] no anomalies found (lie)</text>')
    return frame(350, 282, "▓▒░ system diagnostics", "\n".join(out))


def langs_card(u):
    totals = {}
    for r in u["repositories"]["nodes"]:
        if r["isFork"] or r["name"] in LANGS_SKIP or r["name"].startswith(LANGS_SKIP_PREFIX):
            continue
        for e in r["languages"]["edges"]:
            totals[e["node"]["name"]] = totals.get(e["node"]["name"], 0) + e["size"]
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    top, rest = ranked[:7], sum(v for _, v in ranked[7:])
    if rest:
        top.append(("other", rest))
    whole = sum(v for _, v in top) or 1
    shades = ["#00ff41", "#00d936", "#00b82e", "#009625", "#00751d", "#005a16", "#00410f", MUTED]
    out = []
    x = 20.0
    for i, (name, size) in enumerate(top):
        w = 310 * size / whole
        out.append(f'<rect x="{x:.1f}" y="66" width="{w:.1f}" height="10" fill="{shades[i]}"/>')
        x += w
    for i, (name, size) in enumerate(top):
        y = 100 + i * 21
        pct = 100 * size / whole
        bar = "█" * round(pct / 5) or "▏"
        out.append(
            f'<g class="in" style="animation-delay:{i * 120}ms">'
            f'<rect x="20" y="{y - 9}" width="9" height="9" fill="{shades[i]}"/>'
            f'<text x="36" y="{y}" class="l">{escape(name)}</text>'
            f'<text x="150" y="{y}" class="v" font-size="11">{bar}</text>'
            f'<text x="330" y="{y}" class="l" text-anchor="end">{pct:.1f}%</text></g>'
        )
    return frame(350, 282, "▓▒░ payload composition", "\n".join(out))


def clip(text, width):
    return escape(text if len(text) <= width else text[: width - 1] + "…")


def top_card(u):
    repos = sorted(u["repositories"]["nodes"], key=lambda r: r["stargazerCount"], reverse=True)[:6]
    peak = max((r["stargazerCount"] for r in repos), default=0) or 1
    out = []
    for i, r in enumerate(repos):
        y = 82 + i * 22
        out.append(
            f'<g class="in" style="animation-delay:{i * 120}ms">'
            f'<text x="20" y="{y}" class="l">{clip(r["name"], 23)}</text>'
            f'<rect x="212" y="{y - 9}" width="{70 * r["stargazerCount"] / peak:.1f}" height="9" fill="{GREEN}"/>'
            f'<text x="330" y="{y}" class="v" text-anchor="end">★ {r["stargazerCount"]}</text></g>'
        )
    return frame(350, 210, "▓▒░ most wanted", "\n".join(out))


def releases_card(u):
    rel = [(n["publishedAt"], r["name"], n["tagName"]) for r in u["repositories"]["nodes"] for n in r["releases"]["nodes"] if n["publishedAt"]]
    out = []
    for i, (date, name, tag) in enumerate(sorted(rel, reverse=True)[:6]):
        y = 82 + i * 22
        out.append(
            f'<g class="in" style="animation-delay:{i * 120}ms">'
            f'<text x="20" y="{y}" class="l">{clip(name, 20)}</text>'
            f'<text x="186" y="{y}" class="v" style="font-size:11px">{clip(tag, 10)}</text>'
            f'<text x="330" y="{y}" class="m" text-anchor="end">{date[:10]}</text></g>'
        )
    return frame(350, 210, "▓▒░ latest drops", "\n".join(out))


def activity_card(u, merged):
    days = [d for w in u["contributionsCollection"]["contributionCalendar"]["weeks"] for d in w["contributionDays"]][-91:]
    counts = [merged.get(d["date"], 0) for d in days]
    peak = max(counts) or 1
    width, height = 860, 250
    left, right, top, bottom = 50, 20, 70, 210
    step = (width - left - right) / (len(counts) - 1)
    pts = [(left + i * step, bottom - (bottom - top) * c / peak) for i, c in enumerate(counts)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{left},{bottom} {line} {pts[-1][0]:.1f},{bottom}"
    grid = []
    for frac in (0, 0.5, 1):
        y = bottom - (bottom - top) * frac
        grid.append(f'<line x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{DIM}" stroke-dasharray="2 4"/>')
        grid.append(f'<text x="{left - 8}" y="{y + 4:.1f}" class="m" text-anchor="end">{round(peak * frac)}</text>')
    labels = [
        f'<text x="{left}" y="{bottom + 22}" class="m">{days[0]["date"]}</text>',
        f'<text x="{width - right}" y="{bottom + 22}" class="m" text-anchor="end">{days[-1]["date"]}</text>',
        f'<text x="{width / 2}" y="{bottom + 22}" class="m" text-anchor="middle">signal strength, last 90 days</text>',
    ]
    length = int(sum(((pts[i][0] - pts[i - 1][0]) ** 2 + (pts[i][1] - pts[i - 1][1]) ** 2) ** 0.5 for i in range(1, len(pts)))) + 1
    inner = "\n".join(grid + labels) + f"""
<defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{GREEN}" stop-opacity="0.35"/><stop offset="1" stop-color="{GREEN}" stop-opacity="0"/></linearGradient></defs>
<polygon points="{area}" fill="url(#fill)" class="in" style="animation-delay:1.2s"/>
<polyline points="{line}" fill="none" stroke="{GREEN}" stroke-width="2" stroke-linejoin="round"
  stroke-dasharray="{length}" style="animation: draw 2s ease-out backwards"/>
<style>@keyframes draw {{ from {{ stroke-dashoffset: {length}; }} }}</style>"""
    return frame(width, height, "▓▒░ signal activity", inner)


def streaks(days, today):
    active = sorted(datetime.date.fromisoformat(d) for d, c in days.items() if c)
    best = (0, None, None)
    run, start, prev = 0, None, None
    for d in active:
        if prev and (d - prev).days == 1:
            run += 1
        else:
            run, start = 1, d
        if run > best[0]:
            best = (run, start, d)
        prev = d
    # like most streak counters, today does not break the streak until it is over
    current = (0, None, None)
    if prev and (today - prev).days <= 1:
        current = (run, start, prev)
    return current, best


def streak_card(days):
    current, best = streaks(days, datetime.datetime.now(TZ).date())
    cols = [
        (150, "total.contributions", f"{sum(days.values()):,}"),
        (430, "streak.current", f"{current[0]}d"),
        (710, "streak.longest", f"{best[0]}d"),
    ]
    out = []
    for i, (x, label, value) in enumerate(cols):
        hot = f";fill:{RED}" if label == "streak.current" and current[0] else ""
        out.append(
            f'<g class="in" style="animation-delay:{i * 150}ms">'
            f'<text x="{x}" y="92" class="m" text-anchor="middle">&gt; {label}</text>'
            f'<text x="{x}" y="138" class="t" text-anchor="middle" style="font-size:40px{hot}">{value}</text></g>'
        )
    for x in (290, 570):
        out.append(f'<line x1="{x}" x2="{x}" y1="76" y2="148" stroke="{DIM}" stroke-dasharray="2 4"/>')
    return frame(860, 170, "▓▒░ uptime", "\n".join(out))


def main():
    user, out = sys.argv[1], sys.argv[2]
    token = os.environ["GITHUB_TOKEN"]
    u = fetch(user, token)
    days = github_days(user, token)
    forgejo = forgejo_days(user)
    for d, c in forgejo.items():
        days[d] = days.get(d, 0) + c
    os.makedirs(out, exist_ok=True)
    cards = (
        ("stats.svg", stats_card(u, days, forgejo)),
        ("langs.svg", langs_card(u)),
        ("top.svg", top_card(u)),
        ("releases.svg", releases_card(u)),
        ("activity.svg", activity_card(u, days)),
        ("streak.svg", streak_card(days)),
    )
    for _, svg in cards:
        ET.fromstring(svg)  # a malformed card should fail the run, not get published
    for name, svg in cards:
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(svg)


if __name__ == "__main__":
    main()
