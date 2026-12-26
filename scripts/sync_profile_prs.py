#!/usr/bin/env python3
"""Sync external merged and active pull requests into README.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_USERNAME = "surferttt"
DEFAULT_API_BASE = "https://api.github.com"
PER_PAGE = 100
MAX_PAGES = 10

MERGED_START = "<!-- MERGED_PRS_START -->"
MERGED_END = "<!-- MERGED_PRS_END -->"
ACTIVE_START = "<!-- ACTIVE_PRS_START -->"
ACTIVE_END = "<!-- ACTIVE_PRS_END -->"

LEADING_BRACKET_RE = re.compile(r"^(?:\[[^\]]+\]\s*)+")
CONVENTIONAL_PREFIX_RE = re.compile(
    r"^(?:feat|fix|docs|style|refactor|perf|test|tests|build|ci|chore|revert|ui)"
    r"(?:\([^)]*\))?!?:\s*",
    re.IGNORECASE,
)
TRAILING_ISSUE_REF_RE = re.compile(r"\s*\(#\d+\)\s*$")
NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"')
REPO_FROM_API_URL_RE = re.compile(r"^https?://[^/]+/repos/([^/]+/[^/]+)$")
REPO_FROM_HTML_URL_RE = re.compile(r"^https?://[^/]+/([^/]+/[^/]+)/pull/\d+")


@dataclass(frozen=True)
class PullRequestItem:
    repo: str
    number: int
    title: str
    html_url: str
    state: str
    merged_at: str | None
    updated_at: str
    draft: bool


def extract_repo_full_name(item: dict[str, Any]) -> str | None:
    repo_url = str(item.get("repository_url") or "")
    match = REPO_FROM_API_URL_RE.match(repo_url)
    if match:
        return match.group(1)

    html_url = str(item.get("html_url") or "")
    match = REPO_FROM_HTML_URL_RE.match(html_url)
    if match:
        return match.group(1)

    return None


def parse_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = NEXT_LINK_RE.search(link_header)
    return match.group(1) if match else None


def fetch_json_page(url: str, token: str | None, timeout: int = 30) -> tuple[dict[str, Any], str | None]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "surferttt-profile-sync",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise RuntimeError(f"Unexpected HTTP status {status} for {url}")
            body = response.read().decode("utf-8")
            link_header = response.headers.get("Link")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"GitHub API HTTP {exc.code} for {url}: {detail[:300]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting GitHub API ({url}): {exc.reason}") from exc

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON returned by GitHub API ({url}): {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise RuntimeError(f"Unexpected GitHub Search API payload structure from {url}")

    return payload, parse_next_link(link_header)


def fetch_author_prs(
    username: str,
    token: str | None = None,
    api_base: str = DEFAULT_API_BASE,
    timeout: int = 30,
) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode(
        {
            "q": f"is:pr author:{username}",
            "sort": "updated",
            "order": "desc",
            "per_page": str(PER_PAGE),
            "page": "1",
        }
    )
    next_url: str | None = f"{api_base.rstrip('/')}/search/issues?{query}"
    items: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, int]] = set()
    pages_fetched = 0

    while next_url and pages_fetched < MAX_PAGES:
        payload, link_next = fetch_json_page(next_url, token=token, timeout=timeout)
        pages_fetched += 1
        page_items = payload["items"]

        for raw in page_items:
            if not isinstance(raw, dict):
                continue
            repo = extract_repo_full_name(raw)
            number = raw.get("number")
            if repo is None or not isinstance(number, int):
                continue
            key = (repo.lower(), number)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            items.append(raw)

        total_count = payload.get("total_count")
        if link_next:
            next_url = link_next
        elif (
            isinstance(total_count, int)
            and len(items) < min(total_count, PER_PAGE * MAX_PAGES)
            and len(page_items) == PER_PAGE
        ):
            next_page = pages_fetched + 1
            query = urllib.parse.urlencode(
                {
                    "q": f"is:pr author:{username}",
                    "sort": "updated",
                    "order": "desc",
                    "per_page": str(PER_PAGE),
                    "page": str(next_page),
                }
            )
            next_url = f"{api_base.rstrip('/')}/search/issues?{query}"
        else:
            next_url = None

    return items


def load_highlights(path: Path) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_merged = data.get("merged_highlights") or {}
    raw_names = data.get("repo_display_names") or {}

    merged_highlights = {
        repo.lower(): {
            "name": str(entry["name"]).strip(),
            "summary": str(entry["summary"]).strip(),
        }
        for repo, entry in raw_merged.items()
    }
    display_names = {repo.lower(): str(name).strip() for repo, name in raw_names.items()}
    for repo_lower, entry in merged_highlights.items():
        display_names.setdefault(repo_lower, entry["name"])

    return merged_highlights, display_names


def filter_external_prs(
    raw_items: list[dict[str, Any]],
    username: str,
) -> tuple[list[PullRequestItem], list[PullRequestItem]]:
    merged: list[PullRequestItem] = []
    active: list[PullRequestItem] = []
    seen: set[tuple[str, int]] = set()
    owner_self = username.lower()

    for raw in raw_items:
        pr_meta = raw.get("pull_request")
        if not isinstance(pr_meta, dict):
            continue

        repo = extract_repo_full_name(raw)
        if not repo or "/" not in repo:
            continue

        owner = repo.split("/", 1)[0].lower()
        if owner == owner_self:
            continue

        number = raw.get("number")
        html_url = str(raw.get("html_url") or "").strip()
        if not isinstance(number, int) or not html_url:
            continue

        key = (repo.lower(), number)
        if key in seen:
            continue
        seen.add(key)

        merged_at = pr_meta.get("merged_at")
        merged_at_str = str(merged_at).strip() if merged_at else None
        state = str(raw.get("state") or "").lower()
        draft = bool(raw.get("draft", False))
        updated_at = str(raw.get("updated_at") or "").strip()
        title = str(raw.get("title") or "").strip()

        item = PullRequestItem(
            repo=repo,
            number=number,
            title=title,
            html_url=html_url,
            state=state,
            merged_at=merged_at_str,
            updated_at=updated_at,
            draft=draft,
        )

        if item.merged_at:
            merged.append(item)
        elif item.state == "open" and not item.draft:
            active.append(item)

    return merged, active


def format_repo_display_name(repo_full_name: str, display_names: dict[str, str]) -> str:
    known = display_names.get(repo_full_name.lower())
    if known:
        return known

    repo_name = repo_full_name.split("/", 1)[-1]
    if any(ch.isupper() for ch in repo_name) or "." in repo_name:
        return repo_name

    parts = [part for part in re.split(r"[-_]+", repo_name) if part]
    if not parts:
        return repo_name
    return " ".join(part.capitalize() for part in parts)


def clean_pr_title(title: str) -> str:
    cleaned = title.strip()
    cleaned = LEADING_BRACKET_RE.sub("", cleaned).strip()
    cleaned = CONVENTIONAL_PREFIX_RE.sub("", cleaned).strip()
    cleaned = LEADING_BRACKET_RE.sub("", cleaned).strip()
    cleaned = TRAILING_ISSUE_REF_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.rstrip(". ")
    if not cleaned:
        return "Merged contribution"

    if cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def render_merged_section(
    merged_prs: list[PullRequestItem],
    merged_highlights: dict[str, dict[str, str]],
    display_names: dict[str, str],
) -> str:
    if not merged_prs:
        return "_No merged external pull requests yet._"

    grouped: dict[str, list[PullRequestItem]] = {}
    for pr in merged_prs:
        grouped.setdefault(pr.repo.lower(), []).append(pr)

    sorted_groups = sorted(
        grouped.items(),
        key=lambda kv: (
            max((p.merged_at or "") for p in kv[1]),
            kv[0],
        ),
        reverse=True,
    )

    lines: list[str] = []
    for repo_key, prs in sorted_groups:
        canonical_repo = prs[0].repo
        ordered_prs = sorted(prs, key=lambda p: p.number)
        pr_links = ", ".join(f"[#{p.number}]({p.html_url})" for p in ordered_prs)

        highlight = merged_highlights.get(repo_key)
        if highlight:
            name = highlight["name"]
            summary = highlight["summary"].rstrip()
            if not summary.endswith("."):
                summary += "."
        else:
            name = format_repo_display_name(canonical_repo, display_names)
            latest_first = sorted(prs, key=lambda p: (p.merged_at or "", p.number), reverse=True)
            titles: list[str] = []
            for pr in latest_first[:2]:
                cleaned = clean_pr_title(pr.title)
                if cleaned not in titles:
                    titles.append(cleaned)
            summary = "; ".join(titles)
            if len(latest_first) > 2:
                summary += f" (+{len(latest_first) - 2} more)"
            if not summary.endswith("."):
                summary += "."

        lines.append(f"- **{name}** — {summary} ({pr_links})")

    return "\n".join(lines)


def render_active_section(
    active_prs: list[PullRequestItem],
    display_names: dict[str, str],
) -> str:
    if not active_prs:
        return "_No open pull requests at the moment._"

    grouped: dict[str, list[PullRequestItem]] = {}
    for pr in active_prs:
        grouped.setdefault(pr.repo.lower(), []).append(pr)

    sorted_groups = sorted(
        grouped.items(),
        key=lambda kv: (
            max((p.updated_at or "") for p in kv[1]),
            kv[0],
        ),
        reverse=True,
    )

    segments: list[str] = []
    for _, prs in sorted_groups:
        canonical_repo = prs[0].repo
        name = format_repo_display_name(canonical_repo, display_names)
        ordered_prs = sorted(prs, key=lambda p: p.number)
        links = ", ".join(f"[#{p.number}]({p.html_url})" for p in ordered_prs)
        segments.append(f"**{name}** ({links})")

    return " · ".join(segments)


def replace_marker_block(content: str, start_marker: str, end_marker: str, replacement: str) -> str:
    start_idx = content.find(start_marker)
    end_idx = content.find(end_marker)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(f"Missing or malformed marker pair: {start_marker} ... {end_marker}")

    before = content[: start_idx + len(start_marker)]
    after = content[end_idx:]
    return f"{before}\n{replacement}\n{after}"


def update_readme_content(
    readme_text: str,
    merged_markdown: str,
    active_markdown: str,
) -> str:
    updated = replace_marker_block(readme_text, MERGED_START, MERGED_END, merged_markdown)
    updated = replace_marker_block(updated, ACTIVE_START, ACTIVE_END, active_markdown)
    return updated


def sync_profile_readme(
    username: str,
    readme_path: Path,
    highlights_path: Path,
    token: str | None = None,
    api_base: str = DEFAULT_API_BASE,
    check_only: bool = False,
) -> bool:
    merged_highlights, display_names = load_highlights(highlights_path)
    raw_items = fetch_author_prs(username=username, token=token, api_base=api_base)
    merged_prs, active_prs = filter_external_prs(raw_items, username=username)

    merged_md = render_merged_section(merged_prs, merged_highlights, display_names)
    active_md = render_active_section(active_prs, display_names)

    raw_bytes = readme_path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw_bytes else "\n"
    original_text = raw_bytes.decode("utf-8").replace("\r\n", "\n")

    updated_text = update_readme_content(original_text, merged_md, active_md)
    changed = updated_text != original_text

    if changed and not check_only:
        output_bytes = updated_text.replace("\n", newline).encode("utf-8")
        readme_path.write_bytes(output_bytes)

    return changed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Sync GitHub profile PR sections in README.md.")
    parser.add_argument("--username", default=DEFAULT_USERNAME, help="GitHub username to query.")
    parser.add_argument(
        "--readme",
        type=Path,
        default=repo_root / "README.md",
        help="Path to README.md.",
    )
    parser.add_argument(
        "--highlights",
        type=Path,
        default=repo_root / "scripts" / "pr_highlights.json",
        help="Path to pr_highlights.json.",
    )
    parser.add_argument(
        "--api-base",
        default=DEFAULT_API_BASE,
        help="GitHub REST API base URL.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Do not write README.md; exit with code 1 if updates are needed.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None

    try:
        changed = sync_profile_readme(
            username=args.username,
            readme_path=args.readme,
            highlights_path=args.highlights,
            token=token,
            api_base=args.api_base,
            check_only=args.check,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Error syncing profile PRs: {exc}", file=sys.stderr)
        return 1

    if args.check and changed:
        print("README.md is out of date.", file=sys.stderr)
        return 1

    print("Updated README.md." if changed else "README.md is already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
