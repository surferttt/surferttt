#!/usr/bin/env python3
"""Zero-dependency SVG generator for the dual-theme terminal profile card."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape


MONO_FONT_STACK = (
    "'JetBrains Mono', 'Cascadia Mono', 'SFMono-Regular', "
    "Consolas, 'Liberation Mono', Menlo, monospace"
)

ASCII_DIAGRAM: tuple[tuple[str, str], ...] = (
    ("    ┌───────────────────────┐", "muted"),
    ("    │  SURFERTTT // AGENT   │", "teal"),
    ("    └───────────┬───────────┘", "muted"),
    ("                │", "muted"),
    ("       ┌────────┼────────┐", "muted"),
    ("       ▼        ▼        ▼", "muted"),
    ("    ┌─────┐  ┌─────┐  ┌─────┐", "muted"),
    ("    │ RAG │  │ MCP │  │EVAL │", "val"),
    ("    └──┬──┘  └──┬──┘  └──┬──┘", "muted"),
    ("       └────────┼────────┘", "muted"),
    ("                ▼", "muted"),
    ("    ┌───────────────────────┐", "muted"),
    ("    │  WORKTREE  ·  HARNESS │", "teal"),
    ("    └───────────────────────┘", "muted"),
)


@dataclass(frozen=True)
class TerminalCardData:
    merged_pr_count: int
    merged_repo_count: int
    cumulative_stars: int
    upstream_names: tuple[str, ...]
    active_pr_count: int
    active_repo_count: int
    active_preview_names: tuple[str, ...]
    updated_date: str


def xml_escape(text: str) -> str:
    """Escape XML special characters including single and double quotes."""
    return escape(text, {"'": "&apos;", '"': "&quot;"})


def format_cumulative_stars_label(total_stars: int) -> str:
    """Format aggregate upstream stars concisely (e.g. 379929 -> ~380k)."""
    if total_stars <= 0:
        return ""
    if total_stars >= 10_000:
        return f"~{round(total_stars / 1000)}k"
    if total_stars >= 1_000:
        return f"~{total_stars / 1000:.1f}k"
    return str(total_stars)


def format_delimited_fit(
    names: tuple[str, ...],
    *,
    max_len: int,
    sep: str = " · ",
    fallback: str = "None yet",
) -> str:
    """Join item names within a fixed character budget, appending '+N' if needed."""
    if not names:
        return fallback

    chosen: list[str] = []
    for idx, name in enumerate(names):
        remaining = len(names) - idx - 1
        candidate = sep.join(chosen + [name])
        suffix = f" (+{remaining})" if remaining > 0 else ""
        if len(candidate) + len(suffix) <= max_len:
            chosen.append(name)
        else:
            if not chosen:
                return name[: max_len - 1].rstrip() + "…"
            break

    omitted = len(names) - len(chosen)
    result = sep.join(chosen)
    if omitted > 0:
        result = f"{result} (+{omitted})"
    return result


def build_oss_merged_line(data: TerminalCardData) -> str:
    if data.merged_pr_count == 0:
        return "0 merged PRs yet"
    pr_word = "PR" if data.merged_pr_count == 1 else "PRs"
    repo_word = "repo" if data.merged_repo_count == 1 else "repos"
    stars_label = format_cumulative_stars_label(data.cumulative_stars)
    if stars_label:
        return f"{data.merged_pr_count} {pr_word} across {data.merged_repo_count} {repo_word} ({stars_label} cumulative ★)"
    return f"{data.merged_pr_count} {pr_word} across {data.merged_repo_count} {repo_word}"


def build_active_prs_line(data: TerminalCardData) -> str:
    if data.active_pr_count == 0:
        return "0 open PRs at the moment"
    repo_word = "repo" if data.active_repo_count == 1 else "repos"
    prefix = f"{data.active_pr_count} open across {data.active_repo_count} {repo_word}"
    budget = 55 - len(prefix) - 3
    if not data.active_preview_names or budget < 10:
        return prefix
    preview = format_delimited_fit(data.active_preview_names, max_len=budget, sep=", ")
    return f"{prefix} ({preview})"


def _palette(theme: str) -> dict[str, str]:
    if theme == "dark":
        return {
            "bg": "#0f141c",
            "topbar": "#161d27",
            "border": "#30363d",
            "ink": "#e6edf3",
            "muted": "#8b949e",
            "key": "#ffa657",
            "val": "#79c0ff",
            "green": "#3fb950",
            "teal": "#2dd4bf",
            "purple": "#d2a8ff",
            "sep": "#262f3d",
        }
    if theme == "light":
        return {
            "bg": "#f6f8fa",
            "topbar": "#eaeef2",
            "border": "#d0d7de",
            "ink": "#1f2328",
            "muted": "#59636e",
            "key": "#953800",
            "val": "#0550ae",
            "green": "#1a7f37",
            "teal": "#0f766e",
            "purple": "#8250df",
            "sep": "#d8dee4",
        }
    raise ValueError(f"Unsupported theme: {theme!r}")


def render_terminal_card_svg(data: TerminalCardData, theme: str) -> str:
    """Render a self-contained light or dark terminal profile card SVG."""
    pal = _palette(theme)

    left_elements: list[str] = []
    for idx, (line, color_key) in enumerate(ASCII_DIAGRAM):
        y = 74.0 + idx * 16.5
        left_elements.append(
            f'  <text x="18" y="{y:.1f}" class="mono" font-size="12.1" '
            f'fill="{pal[color_key]}" xml:space="preserve">{xml_escape(line)}</text>'
        )

    upstreams_value = format_delimited_fit(
        data.upstream_names,
        max_len=55,
        sep=" · ",
        fallback="Tracking open-source PRs",
    )

    rows: list[tuple[str, str, str]] = [
        ("Role", "M.Eng. Control Engineering @ HUST (2026–)", "ink"),
        ("Education", "B.Eng. Automation @ CUG Wuhan (2022–2026)", "muted"),
        ("Focus", "Agent Apps · Harness Engineering · Hybrid RAG · Evals", "val"),
        ("Languages", "Python · Rust · TypeScript · SQL", "ink"),
        ("Tooling", "FastAPI · MCP · SQLite/FTS5 · pgvector · Git Worktree", "ink"),
        ("---", "", ""),
        ("OSS Merged", build_oss_merged_line(data), "green"),
        ("Upstreams", upstreams_value, "val"),
        ("Active PRs", build_active_prs_line(data), "muted"),
        ("Projects", "RepoForge (Agent Harness) · CommerceForge (4-Way RAG)", "purple"),
        ("Location", "Wuhan, China · Open to Agent / LLM Internships", "teal"),
    ]

    right_elements: list[str] = []
    y_pos = 74.0
    for key_label, val_text, color_key in rows:
        if key_label == "---":
            right_elements.append(
                f'  <line x1="304" y1="{y_pos - 4.0:.1f}" x2="824" y2="{y_pos - 4.0:.1f}" '
                f'stroke="{pal["sep"]}" stroke-width="1" stroke-dasharray="4,3"/>'
            )
            y_pos += 10.0
            continue

        right_elements.append(
            f'  <text x="304" y="{y_pos:.1f}" class="mono key" font-size="12.0" '
            f'fill="{pal["key"]}">{xml_escape(key_label)}</text>'
        )
        right_elements.append(
            f'  <text x="392" y="{y_pos:.1f}" class="mono" font-size="12.0" '
            f'fill="{pal["muted"]}">:</text>'
        )
        right_elements.append(
            f'  <text x="406" y="{y_pos:.1f}" class="mono" font-size="12.0" '
            f'fill="{pal[color_key]}">{xml_escape(val_text)}</text>'
        )
        y_pos += 20.4

    aria_label = (
        f"Shaofeng Tan terminal profile card — {data.merged_pr_count} merged PRs "
        f"across {data.merged_repo_count} open-source repositories"
    )
    footer_date = f"{data.updated_date} UTC" if data.updated_date else "Synced daily"

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 848 316" '
            f'width="848" height="316" role="img" aria-label="{xml_escape(aria_label)}">'
        ),
        "  <style>",
        f"    .mono {{ font-family: {MONO_FONT_STACK}; }}",
        "    .key { font-weight: 600; }",
        "    .prompt { font-weight: 700; }",
        "  </style>",
        (
            f'  <rect x="0.75" y="0.75" width="846.5" height="314.5" rx="10" '
            f'fill="{pal["bg"]}" stroke="{pal["border"]}" stroke-width="1.2"/>'
        ),
        (
            '  <path d="M 1 10.75 A 10 10 0 0 1 10.75 1 L 837.25 1 '
            'A 10 10 0 0 1 847 10.75 L 847 36 L 1 36 Z" '
            f'fill="{pal["topbar"]}"/>'
        ),
        f'  <line x1="1" y1="36" x2="847" y2="36" stroke="{pal["border"]}" stroke-width="1"/>',
        '  <circle cx="20" cy="18.5" r="5" fill="#ff5f56" opacity="0.88"/>',
        '  <circle cx="37" cy="18.5" r="5" fill="#ffbd2e" opacity="0.88"/>',
        '  <circle cx="54" cy="18.5" r="5" fill="#27c93f" opacity="0.88"/>',
        (
            f'  <text x="424" y="22.5" text-anchor="middle" class="mono" font-size="11.6" '
            f'fill="{pal["muted"]}">surferttt@hust — profile-fetch --sync=daily</text>'
        ),
        f'  <line x1="286" y1="52" x2="286" y2="292" stroke="{pal["sep"]}" stroke-width="1"/>',
        (
            '  <text x="304" y="55" class="mono prompt" font-size="12.5">'
            f'<tspan fill="{pal["green"]}">surferttt</tspan>'
            f'<tspan fill="{pal["muted"]}">@</tspan>'
            f'<tspan fill="{pal["teal"]}">github</tspan>'
            f'<tspan fill="{pal["muted"]}" font-weight="400">  //  Shaofeng Tan · 谭绍锋</tspan>'
            "</text>"
        ),
        *left_elements,
        *right_elements,
        (
            f'  <text x="20" y="303" class="mono" font-size="10.0" fill="{pal["muted"]}" '
            'opacity="0.82">self-rendered SVG via GitHub Actions · zero external card dependencies</text>'
        ),
        (
            f'  <text x="826" y="303" text-anchor="end" class="mono" font-size="10.0" '
            f'fill="{pal["muted"]}" opacity="0.82">{xml_escape(footer_date)}</text>'
        ),
        "</svg>",
        "",
    ]
    return "\n".join(lines)


def write_terminal_cards(data: TerminalCardData, output_dir: Path) -> tuple[Path, Path]:
    """Write both light and dark terminal card SVGs into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    light_path = output_dir / "terminal-card-light.svg"
    dark_path = output_dir / "terminal-card-dark.svg"
    light_path.write_text(render_terminal_card_svg(data, "light"), encoding="utf-8", newline="\n")
    dark_path.write_text(render_terminal_card_svg(data, "dark"), encoding="utf-8", newline="\n")
    return light_path, dark_path
