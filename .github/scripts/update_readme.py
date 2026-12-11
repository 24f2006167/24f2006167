#!/usr/bin/env python3
"""Sync the GitHub profile README and animated assets/dashboard.svg with live GitHub data.

Rewrites the marker-delimited sections of README.md:
    STATS_TOP / STATS_FOOTER - live headline badges
    AUTO_FEATURED            - featured cards for newly deployed public repos
    ALL_PROJECTS             - curated + auto-discovered project table
    RECENT                   - most recently pushed public repositories
    FEED                     - recent public GitHub activity (pushes, PRs, releases)
    ACHIEVEMENT_STATS        - live app count & contribution milestone badges
    UPDATED_AT               - footer stamp (only updated when content changes)

Also regenerates assets/dashboard.svg with animated KPI tiles, a 12-month
contribution bar chart, and code-volume language bars from GitHub GraphQL.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any

USERNAME = os.environ.get("GITHUB_USER", "24f2006167")
README_PATH = Path(__file__).resolve().parents[2] / "README.md"
DASHBOARD_PATH = README_PATH.parent / "assets" / "dashboard.svg"
DASHBOARD_DARK_PATH = README_PATH.parent / "assets" / "dashboard-dark.svg"
GRAPHQL_URL = "https://api.github.com/graphql"

WINDOW_DAYS = 364
RECENT_LIMIT = 5
FEED_LIMIT = 6
TOP_LANGUAGES = 5
EXCLUDED_LANGUAGES = {"Jupyter Notebook", "Dockerfile", "Makefile", "Shell"}

IGNORED_REPOS = {
    "24f2006167",
    "Shitanshu06",
    "github-actions-test",
    "hello-cloudbuild-env",
    "hello-cloudbuild-app",
    "Bonus_point",
    "GA_6",
    "tds-ga5",
    "TDS_GA4",
    "tds_invoice_q",
    "TDS-GA2-2026",
    "t22026-tds-ga0-q25",
    "tds-email",
    "latency-api",
    "jwt-verify-service",
    "multimodal-qa-api",
    "Project_1",
    "portfolio",
    "Prototype",
    "dl-genai-project",
    "vehicle-parking-app",
    "Oilspils",
}

CURATED_FEATURED_NAMES = {
    "shitanshu-portfolio",
    "SE-SEP2026-Team-013",
    "jobfit-ai",
    "career-platform-backend",
    "Smart-MCQ-Solver-DeBERTa",
    "core-fusion",
    "Arcade-Tracker",
}

# Ordered flagship / known projects.
#   private: True -> no code or live link exposed
#   code: None    -> omit source link (e.g. private repo with public demo)
CURATED: dict[str, dict[str, Any]] = {
    "shitanshu-portfolio": {
        "icon": "🌐",
        "title": "Engineering Portfolio",
        "domain": "3D WebGL / Showcase",
        "stack": "Next.js 16.5 · React 19 · R3F · Three.js",
        "live": "https://shitanshu-portfolio.vercel.app",
        "status": "🟢 Live",
    },
    "jobfit-ai": {
        "icon": "🎯",
        "title": "JobFit AI",
        "domain": "AI / NLP / Full-Stack",
        "stack": "Next.js 14 · FastAPI · pgvector · Redis",
        "live": "https://jobfit-ai-gilt.vercel.app",
        "status": "🟢 Live",
    },
    "career-platform-backend": {
        "icon": "🚀",
        "title": "Nexvora Career Platform",
        "domain": "Full-Stack / Online Judge",
        "stack": "Next.js 16 · FastAPI · PostgreSQL 16",
        "live": "https://career-platform-backend.vercel.app",
        "status": "🟢 Live",
    },
    "Smart-MCQ-Solver-DeBERTa": {
        "icon": "🧠",
        "title": "Smart MCQ Solver (DeBERTa-v3)",
        "domain": "NLP / Deep Learning",
        "stack": "PyTorch · Transformers · Gradio 5.x",
        "live": "https://huggingface.co/spaces/Shitanshu06/smart-mcq-solver",
        "status": "🟢 Live",
    },
    "core-fusion": {
        "icon": "🎮",
        "title": "Core Fusion",
        "domain": "HTML5 Game / Playables",
        "stack": "Phaser 3.86 · Vite · YT Playables SDK",
        "live": "https://core-fusion-nine.vercel.app",
        "code": None,
        "status": "🟢 Live",
    },
    "Arcade-Tracker": {
        "icon": "🕹️",
        "title": "STS Arcade Tracker",
        "domain": "3D Viz / Full-Stack",
        "stack": "Three.js · R3F · Supabase · Next.js",
        "live": "https://googlearcadepointscalculator.vercel.app",
        "status": "🟢 Live",
    },
    "SE-SEP2026-Team-013": {
        "icon": "🤝",
        "title": "MentorBridge",
        "domain": "Full-Stack / ML Matching",
        "stack": "Vue 3.5 · FastAPI · Supabase · LightGBM",
        "status": "🔒 Private",
        "private": True,
    },
    "RailPulse": {
        "icon": "🚆",
        "title": "RailPulse",
        "domain": "Distributed Sim / AI",
        "stack": "Next.js · FastAPI · Kafka · PostGIS · RAG",
        "status": "✅ Complete",
    },
    "NEXUS-GRID": {
        "icon": "⚡",
        "title": "NEXUS-GRID",
        "domain": "Systems Architecture",
        "stack": "Distributed Systems",
        "status": "🔬 Active",
    },
    "Smart-MCQ-Solver-DeBERTa-v3-base": {
        "icon": "🤖",
        "title": "MCQ Solver (DeBERTa-v3-base)",
        "domain": "NLP / ML Research",
        "stack": "PyTorch · Transformers",
        "status": "🔬 Research",
    },
    "tds-ga7-release-gate": {
        "icon": "⚙️",
        "title": "TDS GA7 Release Gate",
        "domain": "MLOps / CI-CD",
        "stack": "Python · Shell · GitHub Actions",
        "status": "🟡 Course",
    },
    "Vehicle_parking_app_V2": {
        "icon": "🚗",
        "title": "Vehicle Parking App V2",
        "domain": "Full-Stack Web",
        "stack": "Vue · Python · Flask · SQLite",
        "status": "✅ Complete",
    },
    "marketing-customer-segmentation-dashboard": {
        "icon": "📊",
        "title": "Marketing Customer Segmentation",
        "domain": "Data Science",
        "stack": "Python · scikit-learn · Pandas · Seaborn",
        "status": "✅ Complete",
    },
    "retail-sales-analytics": {
        "icon": "🛒",
        "title": "Retail Sales Analytics",
        "domain": "Data Analysis",
        "stack": "Python · Jupyter · Matplotlib",
        "status": "✅ Complete",
    },
    "comment-category-prediction": {
        "icon": "💬",
        "title": "Comment Category Prediction",
        "domain": "NLP / Kaggle",
        "stack": "Python · scikit-learn · Jupyter",
        "status": "✅ Complete",
    },
}

PROFILE_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    publicOwnedRepos: repositories(privacy: PUBLIC, ownerAffiliations: OWNER) {
      totalCount
    }
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""

REPOS_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    repositories(
      first: 100
      after: $cursor
      ownerAffiliations: OWNER
      isFork: false
      orderBy: {field: PUSHED_AT, direction: DESC}
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        description
        homepageUrl
        url
        isPrivate
        isArchived
        pushedAt
        primaryLanguage { name }
        repositoryTopics(first: 6) { nodes { topic { name } } }
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


def graphql(token: str, query: str, variables: dict[str, Any], retries: int = 3) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            GRAPHQL_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": f"{USERNAME}-profile-updater",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code in {502, 503, 504} and attempt < retries:
                time.sleep(2**attempt)
                continue
            raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            if attempt < retries:
                time.sleep(2**attempt)
                continue
            raise RuntimeError(f"GitHub GraphQL network error: {exc.reason}") from exc

        if "errors" in data:
            raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
        return data["data"]
    raise RuntimeError("GitHub GraphQL request failed after retries.")


def fetch_profile(token: str, since: datetime, until: datetime) -> dict[str, Any]:
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    variables = {"login": USERNAME, "from": since.strftime(fmt), "to": until.strftime(fmt)}
    return graphql(token, PROFILE_QUERY, variables)["user"]


def fetch_repositories(token: str) -> list[dict[str, Any]]:
    repos: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        page = graphql(token, REPOS_QUERY, {"login": USERNAME, "cursor": cursor})["user"]["repositories"]
        repos.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            return repos
        cursor = page["pageInfo"]["endCursor"]


def fetch_events(token: str) -> list[dict[str, Any]]:
    req = urllib.request.Request(
        f"https://api.github.com/users/{USERNAME}/events/public?per_page=100",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{USERNAME}-profile-updater",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"warning: could not fetch events: {exc}", file=sys.stderr)
        return []


def cell(text: str, limit: int | None = None) -> str:
    text = " ".join(text.split())
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text.replace("|", "\\|")


def humanize_repo_name(name: str) -> str:
    acronyms = {"ai", "ml", "nlp", "api", "rag", "dsa", "ui", "3d", "cli", "sql", "mcp"}
    words = []
    for word in re.sub(r"[-_]+", " ", name).split():
        if word.lower() in acronyms:
            words.append(word.upper())
        elif word.isupper() and len(word) > 1:
            words.append(word)
        else:
            words.append(word.capitalize())
    return " ".join(words)


def infer_domain(repo: dict[str, Any]) -> str:
    topics = " ".join(t["topic"]["name"] for t in repo["repositoryTopics"]["nodes"])
    text = f"{repo['name']} {repo.get('description') or ''} {topics}".lower()
    words = set(re.findall(r"[a-z0-9]+", text))
    language = (repo.get("primaryLanguage") or {}).get("name")

    if words & {"nlp", "llm", "rag", "transformer", "transformers", "pytorch", "ml", "ai"}:
        return "AI / ML"
    if words & {"three", "webgl", "3d", "game", "phaser", "sim"}:
        return "3D / Interactive"
    if words & {"fastapi", "next", "nextjs", "react", "vue", "fullstack", "api"}:
        return "Full-Stack"
    if words & {"data", "pandas", "jupyter", "analytics"}:
        return "Data Science"
    return f"{language} Project" if language else "Engineering"


def format_stack(repo: dict[str, Any]) -> str:
    parts: list[str] = []
    language = (repo.get("primaryLanguage") or {}).get("name")
    if language:
        parts.append(language)
    for node in repo["repositoryTopics"]["nodes"]:
        topic = node["topic"]["name"].replace("-", " ").title()
        if topic.lower() not in {p.lower() for p in parts}:
            parts.append(topic)
        if len(parts) >= 4:
            break
    return " · ".join(parts) if parts else "Software"


def is_showcase(repo: dict[str, Any]) -> bool:
    return not repo["isPrivate"] and not repo["isArchived"] and repo["name"] not in IGNORED_REPOS


def language_totals(public: list[dict[str, Any]]) -> list[tuple[str, float]]:
    totals: dict[str, int] = defaultdict(int)
    for repo in public:
        if not is_showcase(repo):
            continue
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            if name not in EXCLUDED_LANGUAGES:
                totals[name] += edge["size"]
    grand = sum(totals.values()) or 1
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:TOP_LANGUAGES]
    return [(name, size / grand) for name, size in ranked]


def monthly_contributions(contrib: dict[str, Any], now: datetime) -> list[tuple[str, int]]:
    by_month: dict[str, int] = defaultdict(int)
    for week in contrib["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            by_month[day["date"][:7]] += day["contributionCount"]

    months: list[tuple[str, int]] = []
    y, m = now.year, now.month
    for offset in range(11, -1, -1):
        mm = m - offset
        yy = y
        while mm <= 0:
            mm += 12
            yy -= 1
        key = f"{yy:04d}-{mm:02d}"
        label = datetime(yy, mm, 1).strftime("%b")
        months.append((label, by_month.get(key, 0)))
    return months


def build_dashboard_svg(
    public_count: int,
    active_count: int,
    public_repos: list[dict[str, Any]],
    contrib: dict[str, Any],
    now: datetime,
    theme: str = "dark",
) -> str:
    width, height = 880, 320
    commits = contrib["totalCommitContributions"]
    total_contribs = contrib["contributionCalendar"]["totalContributions"]
    months = monthly_contributions(contrib, now)
    langs = language_totals(public_repos)

    if theme == "light":
        bg = "#f6f8fa"
        card_bg = "#ffffff"
        border = "#d0d7de"
        ink = "#1f2328"
        ink_mid = "#31363b"
        muted = "#57606a"
        subtle = "#6e7781"
        accent = "#0969da"
        accent2 = "#0d9488"
        bar_active = "#8c959f"
        bar_empty = "#eaeef2"
        track_bg = "#eaeef2"
        lang_colors = ["#0969da", "#0d9488", "#6366f1", "#6e7781", "#8c959f"]
    else:
        bg = "#0d1117"
        card_bg = "#161b22"
        border = "#30363d"
        ink = "#f0f6fc"
        ink_mid = "#c9d1d9"
        muted = "#8b949e"
        subtle = "#8b949e"
        accent = "#38bdf8"
        accent2 = "#2dd4bf"
        bar_active = "#3b434d"
        bar_empty = "#21262d"
        track_bg = "#21262d"
        lang_colors = ["#38bdf8", "#2dd4bf", "#818cf8", "#8b949e", "#484f58"]

    kpis = [
        ("Public repositories", f"{public_count:,}", "owned non-fork"),
        ("Commits", f"{commits:,}", "last 12 months"),
        ("Contributions", f"{total_contribs:,}", "commits, PRs & issues"),
        ("Active repositories", f"{active_count:,}", "pushed in 12 months"),
    ]

    sans = "'Space Grotesk','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif"
    mono = "'IBM Plex Mono','JetBrains Mono','SF Mono',Menlo,Consolas,monospace"

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="GitHub engineering activity dashboard ({escape(theme)})">',
        "  <defs>",
        f'    <linearGradient id="accent-line" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{accent}"/><stop offset="1" stop-color="{accent2}"/></linearGradient>',
        f'    <linearGradient id="sweep-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{accent}" stop-opacity="0"/><stop offset="0.5" stop-color="{accent}" stop-opacity="0.9"/><stop offset="1" stop-color="{accent2}" stop-opacity="0"/></linearGradient>',
        f'    <clipPath id="dash-clip"><rect width="{width}" height="{height}" rx="12"/></clipPath>',
        "  </defs>",
        "  <style>",
        "    .rise { animation: rise 0.65s cubic-bezier(0.2, 0.8, 0.2, 1) both; }",
        "    .grow-x { transform-box: fill-box; transform-origin: left center; animation: growX 0.9s cubic-bezier(0.2, 0.8, 0.2, 1) both; }",
        "    .grow-y { transform-box: fill-box; transform-origin: center bottom; animation: growY 0.8s cubic-bezier(0.2, 0.8, 0.2, 1) both; }",
        "    .pulse { animation: pulse 2.2s ease-in-out infinite; }",
        "    .peak-glow { animation: peakGlow 2.4s ease-in-out infinite; }",
        "    .sweep { animation: sweep 5.5s linear infinite; }",
        "    @keyframes rise { from { opacity: 0.85; transform: translateY(4px); } to { opacity: 1; transform: none; } }",
        "    @keyframes growX { from { transform: scaleX(0.35); } to { transform: scaleX(1); } }",
        "    @keyframes growY { from { transform: scaleY(0.35); } to { transform: scaleY(1); } }",
        "    @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }",
        "    @keyframes peakGlow { 0%, 100% { opacity: 1; } 50% { opacity: 0.68; } }",
        "    @keyframes sweep { from { transform: translateX(-220px); } to { transform: translateX(940px); } }",
        "    @media (prefers-reduced-motion: reduce) { .rise, .grow-x, .grow-y, .pulse, .peak-glow, .sweep { animation: none; opacity: 1; transform: none; } }",
        "  </style>",
        '  <g clip-path="url(#dash-clip)">',
        f'  <rect width="{width}" height="{height}" rx="12" fill="{bg}"/>',
        f'  <rect x="24" y="0" width="{width - 48}" height="2" rx="1" fill="url(#accent-line)" fill-opacity="0.35"/>',
        '  <rect class="sweep" x="0" y="0" width="200" height="2" fill="url(#sweep-grad)"/>',
        # Header
        f'  <circle class="pulse" cx="32" cy="30" r="4" fill="{accent2}"/>',
        f'  <text x="46" y="34" fill="{ink}" font-family="{sans}" font-size="14" font-weight="600">GitHub Activity</text>',
        f'  <text x="160" y="34" fill="{muted}" font-family="{sans}" font-size="13">·  Last 12 months</text>',
        f'  <text x="{width - 24}" y="34" fill="{muted}" font-family="{mono}" font-size="12" text-anchor="end">@{escape(USERNAME)}</text>',
        f'  <line x1="24" y1="48" x2="{width - 24}" y2="48" stroke="{border}" stroke-width="1"/>',
    ]

    # 4 KPI Cards
    card_w, gap = 196, 16
    for i, (label, val, sub) in enumerate(kpis):
        x = 24 + i * (card_w + gap)
        delay = 0.08 + i * 0.09
        out += [
            f'  <g class="rise" style="animation-delay:{delay:.2f}s">',
            f'    <rect x="{x}" y="64" width="{card_w}" height="74" rx="8" fill="{card_bg}" stroke="{border}" stroke-width="1"/>',
            f'    <text x="{x + 14}" y="84" fill="{muted}" font-family="{sans}" font-size="11.5">{escape(label)}</text>',
            f'    <text x="{x + 14}" y="111" fill="{ink}" font-family="{sans}" font-size="22" font-weight="700">{escape(val)}</text>',
            f'    <text x="{x + 14}" y="128" fill="{subtle}" font-family="{mono}" font-size="10.5">{escape(sub)}</text>',
            "  </g>",
        ]

    # Left panel: 12-month contribution bars
    peak_label, peak_val = max(months, key=lambda kv: kv[1]) if months else ("—", 0)
    max_val = max((v for _, v in months), default=1) or 1
    out += [
        f'  <text x="24" y="168" fill="{ink_mid}" font-family="{sans}" font-size="12.5" font-weight="600">Monthly contributions</text>',
        f'  <text x="434" y="168" fill="{accent}" font-family="{mono}" font-size="11" text-anchor="end">Peak: {escape(peak_label)} ({peak_val})</text>',
        f'  <line x1="24" y1="276" x2="434" y2="276" stroke="{border}" stroke-width="1"/>',
    ]

    bar_w, bar_gap, max_bar_h = 22, 12, 82
    base_y = 276
    for i, (m_label, count) in enumerate(months):
        bx = 28 + i * (bar_w + bar_gap)
        bh = max(4, round((count / max_val) * max_bar_h)) if count > 0 else 2
        by = base_y - bh
        is_peak = count == peak_val and count > 0
        fill = accent if is_peak else (bar_active if count > 0 else bar_empty)
        bdelay = 0.25 + i * 0.04
        bar_cls = "grow-y peak-glow" if is_peak else "grow-y"
        out.append(
            f'  <rect class="{bar_cls}" style="animation-delay:{bdelay:.2f}s" x="{bx}" y="{by}" width="{bar_w}" height="{bh}" rx="3" fill="{fill}"/>'
        )
        if is_peak:
            out.append(f'  <circle class="pulse" cx="{bx + bar_w / 2:.1f}" cy="{by - 8}" r="3" fill="{accent2}"/>')
        label_fill = ink_mid if is_peak else subtle
        out.append(
            f'  <text x="{bx + bar_w / 2:.1f}" y="292" fill="{label_fill}" font-family="{mono}" font-size="10" text-anchor="middle">{escape(m_label[0])}</text>'
        )

    # Right panel: Top languages
    out += [
        f'  <line x1="451" y1="156" x2="451" y2="296" stroke="{border}" stroke-width="1"/>',
        f'  <text x="468" y="168" fill="{ink_mid}" font-family="{sans}" font-size="12.5" font-weight="600">Top languages</text>',
        f'  <text x="856" y="168" fill="{subtle}" font-family="{mono}" font-size="11" text-anchor="end">code volume</text>',
    ]
    track_x, track_w = 562, 232
    for i, (lang_name, share) in enumerate(langs):
        ly = 188 + i * 22
        color = lang_colors[i % len(lang_colors)]
        fill_w = max(6.0, share * track_w)
        ldelay = 0.35 + i * 0.08
        out += [
            f'  <g class="rise" style="animation-delay:{ldelay:.2f}s">',
            f'    <text x="468" y="{ly + 9}" fill="{ink_mid}" font-family="{sans}" font-size="12">{escape(lang_name)}</text>',
            f'    <rect x="{track_x}" y="{ly}" width="{track_w}" height="7" rx="3.5" fill="{track_bg}"/>',
            f'    <rect class="grow-x" style="animation-delay:{ldelay + 0.15:.2f}s" x="{track_x}" y="{ly}" width="{fill_w:.1f}" height="7" rx="3.5" fill="{color}"/>',
            f'    <text x="856" y="{ly + 9}" fill="{muted}" font-family="{mono}" font-size="11.5" text-anchor="end">{share * 100:.1f}%</text>',
            "  </g>",
        ]

    out.append("  </g>")
    out.append(f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="none" stroke="{border}" stroke-width="1"/>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def build_auto_featured(repos: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for repo in repos:
        name = repo["name"]
        if (
            name in IGNORED_REPOS
            or name in CURATED_FEATURED_NAMES
            or repo.get("isPrivate")
            or repo.get("isArchived")
        ):
            continue
        homepage = (repo.get("homepageUrl") or "").strip()
        topics = {t["topic"]["name"].lower() for t in repo.get("repositoryTopics", {}).get("nodes", [])}
        if not homepage and "featured" not in topics:
            continue

        title = CURATED.get(name, {}).get("title") or humanize_repo_name(name)
        desc = cell(repo.get("description") or f"Built with {format_stack(repo)}.", 180)
        badges = []
        if homepage:
            badges.append(
                f"[![Live App](https://img.shields.io/badge/▲%20LIVE%20APP-0F172A?style=for-the-badge&logo=vercel&logoColor=38BDF8)]({homepage})"
            )
        badges.append(
            f"[![GitHub Repo](https://img.shields.io/badge/SOURCE%20CODE-181717?style=for-the-badge&logo=github&logoColor=white)]({repo['url']})"
        )
        stack_tags = " ".join(f"`{s.strip()}`" for s in format_stack(repo).split("·"))

        blocks.append(
            "\n".join(
                [
                    "---",
                    "",
                    f"### ✨ {title}",
                    "",
                    *badges,
                    "",
                    f"> {desc}",
                    "",
                    stack_tags,
                ]
            )
        )
    return "\n\n".join(blocks)


def build_projects(repos: list[dict[str, Any]]) -> str:
    by_name = {r["name"]: r for r in repos}
    rows: list[str] = []
    seen: set[str] = set()

    def make_row(icon: str, title: str, domain: str, stack: str, code: str | None, live: str | None, status: str) -> str:
        links = []
        if live:
            links.append(f"[Live]({live})")
        if code:
            links.append(f"[Code]({code})")
        return f"| {icon} | **{cell(title)}** | {cell(domain)} | {cell(stack)} | {' · '.join(links) or '—'} | {status} |"

    for name, meta in CURATED.items():
        repo = by_name.get(name)
        if repo is not None and repo["isArchived"]:
            continue
        seen.add(name)
        if meta.get("private"):
            code = None
            live = None
        else:
            code = meta["code"] if "code" in meta else f"https://github.com/{USERNAME}/{name}"
            live = meta.get("live")
        rows.append(make_row(meta["icon"], meta["title"], meta["domain"], meta["stack"], code, live, meta["status"]))

    for repo in repos:
        if repo["name"] in seen or not is_showcase(repo):
            continue
        homepage = (repo.get("homepageUrl") or "").strip() or None
        rows.append(
            make_row(
                "📦",
                humanize_repo_name(repo["name"]),
                infer_domain(repo),
                format_stack(repo),
                repo["url"],
                homepage,
                "🟢 Live" if homepage else "🔬 Active",
            )
        )

    header = [
        "| # | Project | Domain | Tech Stack | Links | Status |",
        "|---|---------|--------|------------|-------|--------|",
    ]
    return "\n".join(header + rows)


def build_recent(repos: list[dict[str, Any]]) -> str:
    recent = [r for r in repos if is_showcase(r)][:RECENT_LIMIT]
    if not recent:
        return "_No recent public repository updates._"
    lines = ["| Repository | Stack | Last push |", "|---|---|---|"]
    for repo in recent:
        title = CURATED.get(repo["name"], {}).get("title") or humanize_repo_name(repo["name"])
        stack = CURATED.get(repo["name"], {}).get("stack") or format_stack(repo)
        pushed = (repo.get("pushedAt") or "")[:10] or "—"
        lines.append(f"| [{cell(title)}]({repo['url']}) | {cell(stack, 48)} | `{pushed}` |")
    return "\n".join(lines)


def ago(iso: str, now: datetime) -> str:
    try:
        then = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return "—"
    seconds = max(0, int((now - then).total_seconds()))
    if seconds < 3600:
        return f"{max(1, seconds // 60)}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    if seconds < 86400 * 30:
        return f"{seconds // 86400}d ago"
    return then.strftime("%Y-%m-%d")


def describe_event(event: dict[str, Any]) -> str | None:
    kind, payload = event.get("type"), event.get("payload", {})
    if kind == "PushEvent":
        count = payload.get("size") or len(payload.get("commits") or []) or 1
        return f"⬆️ Pushed {count} commit{'s' if count != 1 else ''}"
    if kind == "CreateEvent":
        return f"🆕 Created {payload.get('ref_type', 'repository')}"
    if kind == "PullRequestEvent":
        action = payload.get("action", "updated")
        merged = payload.get("pull_request", {}).get("merged")
        return "🔀 Merged pull request" if action == "closed" and merged else f"🔀 {action.capitalize()} pull request"
    if kind == "IssuesEvent":
        return f"🐛 {payload.get('action', 'updated').capitalize()} issue"
    if kind == "ReleaseEvent":
        return "🏷️ Published release"
    return None


def build_feed(events: list[dict[str, Any]], now: datetime) -> str:
    rows: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for event in events:
        repo = event.get("repo", {}).get("name", "").split("/")[-1]
        text = describe_event(event)
        if not repo or not text or repo in IGNORED_REPOS or not event.get("public", True):
            continue
        created = event.get("created_at", "")
        key = (repo, text, created[:13])
        if key in seen:
            continue
        seen.add(key)
        title = CURATED.get(repo, {}).get("title") or humanize_repo_name(repo)
        link = f"[{cell(title)}](https://github.com/{USERNAME}/{repo})"
        if CURATED.get(repo, {}).get("private"):
            link = f"{cell(title)} 🔒"
        rows.append(f"| {ago(created, now)} | {text} | {link} |")
        if len(rows) >= FEED_LIMIT:
            break
    if not rows:
        return "_No recent public activity._"
    return "\n".join(["| When | Activity | Repository |", "|---|---|---|"] + rows)


def replace_section(content: str, tag: str, replacement: str) -> str:
    pattern = re.compile(
        rf"(<!-- {re.escape(tag)}:START -->).*?(<!-- {re.escape(tag)}:END -->)",
        re.DOTALL,
    )
    if not pattern.search(content):
        raise ValueError(f"Missing marker <!-- {tag}:START --> / <!-- {tag}:END --> in {README_PATH}")
    body = f"\n{replacement}\n" if replacement.strip() else "\n"
    return pattern.sub(lambda m: f"{m.group(1)}{body}{m.group(2)}", content, count=1)


def main() -> int:
    dry_run = "--dry-run" in sys.argv[1:]
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GH_TOKEN or GITHUB_TOKEN environment variable is required.")

    now = datetime.now(timezone.utc)
    year = now.year
    since = now - timedelta(days=WINDOW_DAYS)
    profile = fetch_profile(token, since, now)
    contrib = profile["contributionsCollection"]
    public_count = profile["publicOwnedRepos"]["totalCount"]
    commits = contrib["totalCommitContributions"]
    total_contribs = contrib["contributionCalendar"]["totalContributions"]

    repos = fetch_repositories(token)
    events = fetch_events(token)
    public_repos = [r for r in repos if not r["isPrivate"]]

    cutoff = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    active_count = sum(
        1 for r in public_repos
        if not r["isArchived"] and r["name"] not in IGNORED_REPOS and (r.get("pushedAt") or "") >= cutoff
    )

    live_apps_count = sum(
        1
        for r in repos
        if not r.get("isArchived")
        and r["name"] not in IGNORED_REPOS
        and CURATED.get(r["name"], {}).get("status") != "🔒 Private"
        and (
            (not r.get("isPrivate") and bool((r.get("homepageUrl") or "").strip()))
            or CURATED.get(r["name"], {}).get("status") == "🟢 Live"
        )
    )
    visible_names = {r["name"] for r in repos}
    for cname, meta in CURATED.items():
        if cname not in visible_names and meta.get("status") == "🟢 Live":
            live_apps_count += 1

    langs = language_totals(public_repos)
    top_lang, top_share = langs[0] if langs else ("Python", 0.79)

    readme = README_PATH.read_text(encoding="utf-8")
    original = readme

    stats_top = "\n".join(
        [
            f"![Profile Views](https://komarev.com/ghpvc/?username={USERNAME}&color=0284c7&style=flat-square&label=PROFILE+VIEWS)",
            "&nbsp;",
            f"![Repos](https://img.shields.io/badge/PUBLIC%20REPOS-{public_count}-0284c7?style=flat-square)",
            "&nbsp;",
            f"![Commits {year}](https://img.shields.io/badge/COMMITS%20(12%20MO)-{commits}-0284c7?style=flat-square)",
            "&nbsp;",
            f"![Contributions](https://img.shields.io/badge/CONTRIBUTIONS%20(12%20MO)-{total_contribs}-0284c7?style=flat-square)",
        ]
    )

    stats_footer = "\n".join(
        [
            f"![Stats](https://img.shields.io/badge/{total_contribs}_Contributions-12_Months-0284C7?style=flat-square)",
            "&nbsp;",
            f"![Repos](https://img.shields.io/badge/{public_count}_Repositories-Public-0284C7?style=flat-square)",
            "&nbsp;",
            f"![Commits](https://img.shields.io/badge/{commits}_Commits-12_Months-0284C7?style=flat-square)",
            "&nbsp;",
            f"![Top Language](https://img.shields.io/badge/{top_lang}-{top_share * 100:.1f}%25-0284C7?style=flat-square&logo=python&logoColor=white)",
        ]
    )

    achievement_stats = "\n".join(
        [
            f"![Live Apps](https://img.shields.io/badge/🚀_Live_Apps-{live_apps_count}_Deployed_on_Vercel_%2B_HF-0284C7?style=for-the-badge)",
            f"![Activity](https://img.shields.io/badge/📈_{total_contribs}_Contributions-Last_12_Months-0EA5E9?style=for-the-badge)",
            f"![Top Language](https://img.shields.io/badge/🐍_{top_lang}_{top_share * 100:.1f}%25-Across_{public_count}_Public_Repos-14B8A6?style=for-the-badge)",
        ]
    )

    sections = {
        "STATS_TOP": stats_top,
        "AUTO_FEATURED": build_auto_featured(repos),
        "ALL_PROJECTS": build_projects(repos),
        "RECENT": build_recent(repos),
        "FEED": build_feed(events, now),
        "ACHIEVEMENT_STATS": achievement_stats,
        "STATS_FOOTER": stats_footer,
    }
    for tag, body in sections.items():
        readme = replace_section(readme, tag, body)

    dashboard_light = build_dashboard_svg(public_count, active_count, public_repos, contrib, now, theme="light")
    dashboard_dark = build_dashboard_svg(public_count, active_count, public_repos, contrib, now, theme="dark")
    previous_light = DASHBOARD_PATH.read_text(encoding="utf-8") if DASHBOARD_PATH.exists() else ""
    previous_dark = DASHBOARD_DARK_PATH.read_text(encoding="utf-8") if DASHBOARD_DARK_PATH.exists() else ""

    if readme == original and dashboard_light == previous_light and dashboard_dark == previous_dark:
        print("README.md and dashboard SVGs are already up to date.")
        return 0

    stamp = (
        f"<sub>⚡ Designed &amp; engineered by <strong>Shitanshu Chaurasiya</strong> · "
        f"Updated {now.strftime('%B %Y')} · Auto-synced via GitHub Actions 🚀</sub>"
    )
    readme = replace_section(readme, "UPDATED_AT", stamp)

    if dry_run:
        print(readme)
        return 0

    DASHBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    DASHBOARD_PATH.write_text(dashboard_light, encoding="utf-8")
    DASHBOARD_DARK_PATH.write_text(dashboard_dark, encoding="utf-8")
    README_PATH.write_text(readme, encoding="utf-8")
    print(
        f"Synced profile: {public_count} public repos, {active_count} active (12 mo), "
        f"{commits} commits, {total_contribs} contributions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
