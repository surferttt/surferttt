#!/usr/bin/env python3
"""Offline unit tests for scripts/sync_profile_prs.py and scripts/render_terminal_card.py."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_terminal_card as card_mod
import sync_profile_prs as mod


SAMPLE_HIGHLIGHTS = {
    "merged_highlights": {
        "langgenius/dify": {
            "name": "Dify",
            "summary": "Plugin provider construction in credential error handling.",
            "pr_summaries": {
                "48404": "Plugin provider construction in credential error handling",
            },
        },
        "infiniflow/ragflow": {
            "name": "RAGFlow",
            "summary": "Preserve usage and structured output in non-streaming agent responses.",
            "pr_summaries": {
                "24428": "Preserve usage and structured output in non-streaming agent responses",
            },
        },
        "zeroclaw-labs/zeroclaw": {
            "name": "ZeroClaw",
            "summary": "Workspace Markdown memory loading & KV-cache-preserving prompt ordering.",
            "pr_summaries": {
                "13510": "Workspace Markdown memory loading",
                "13670": "KV-cache-preserving prompt ordering",
            },
        },
        "lancedb/lancedb": {
            "name": "LanceDB",
            "summary": "Hybrid search null-score handling & multi-vector fusion validation.",
            "pr_summaries": {
                "5646": "Hybrid search null-score handling",
                "5647": "multi-vector fusion validation",
            },
        },
        "comet-ml/opik": {
            "name": "Opik",
            "summary": "Forward `task_span` to callable metrics in combined objectives.",
            "pr_summaries": {
                "10343": "Forward `task_span` to callable metrics in combined objectives",
            },
        },
    },
    "repo_display_names": {
        "NousResearch/hermes-agent": "Hermes Agent",
        "bytedance/deer-flow": "DeerFlow",
        "ggml-org/llama.cpp": "llama.cpp",
        "zhayujie/CowAgent": "CowAgent",
    },
}

SAMPLE_STARS = {
    "langgenius/dify": 164024,
    "infiniflow/ragflow": 97394,
    "zhayujie/cowagent": 48630,
    "zeroclaw-labs/zeroclaw": 33958,
    "comet-ml/opik": 23746,
    "lancedb/lancedb": 12177,
    "nousresearch/hermes-agent": 278424,
    "ggml-org/llama.cpp": 141380,
    "bytedance/deer-flow": 87956,
}


def make_pr(
    repo: str,
    number: int,
    *,
    title: str = "fix: example change",
    state: str = "open",
    merged_at: str | None = None,
    updated_at: str = "2026-12-20T00:00:00Z",
    draft: bool = False,
    is_pr: bool = True,
) -> dict:
    item: dict = {
        "number": number,
        "title": title,
        "state": state,
        "draft": draft,
        "updated_at": updated_at,
        "repository_url": f"https://api.github.com/repos/{repo}",
        "html_url": f"https://github.com/{repo}/pull/{number}",
    }
    if is_pr:
        item["pull_request"] = {
            "url": f"https://api.github.com/repos/{repo}/pulls/{number}",
            "merged_at": merged_at,
        }
    return item


SAMPLE_README = """# Header

Keep everything outside markers untouched.

<!-- MERGED_SUMMARY_START -->
old summary
<!-- MERGED_SUMMARY_END -->

<!-- MERGED_PRS_START -->
old merged
<!-- MERGED_PRS_END -->

Middle prose preserved.

<!-- ACTIVE_PRS_START -->
old active
<!-- ACTIVE_PRS_END -->

<!-- ZH_MERGED_PRS_START -->
old zh
<!-- ZH_MERGED_PRS_END -->

Footer preserved.
"""


class SyncProfilePrsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.merged_highlights = {
            k.lower(): v for k, v in SAMPLE_HIGHLIGHTS["merged_highlights"].items()
        }
        self.display_names = {
            k.lower(): v for k, v in SAMPLE_HIGHLIGHTS["repo_display_names"].items()
        }
        for repo, entry in self.merged_highlights.items():
            self.display_names.setdefault(repo, entry["name"])

    def test_filter_excludes_self_closed_unmerged_draft_and_issues(self) -> None:
        raw_items = [
            make_pr("surferttt/RepoForge", 1, state="closed", merged_at="2026-12-20T01:00:00Z"),
            make_pr("Surferttt/surferttt", 2, state="open"),
            make_pr("lancedb/lancedb", 5646, state="closed", merged_at="2026-12-12T07:06:15Z"),
            make_pr("lancedb/lancedb", 5646, state="closed", merged_at="2026-12-12T07:06:15Z"),
            make_pr("langgenius/dify", 99999, state="closed", merged_at=None),
            make_pr("bytedance/deer-flow", 9234, state="open", draft=True),
            make_pr("bytedance/deer-flow", 9235, state="open", draft=False),
            make_pr("comet-ml/opik", 10339, state="open", is_pr=False),
        ]

        merged, active = mod.filter_external_prs(raw_items, username="surferttt")
        self.assertEqual([(p.repo, p.number) for p in merged], [("lancedb/lancedb", 5646)])
        self.assertEqual([(p.repo, p.number) for p in active], [("bytedance/deer-flow", 9235)])

    def test_merged_sorts_by_stars_desc_and_combines_multi_pr_summaries(self) -> None:
        raw_items = [
            make_pr("lancedb/lancedb", 5647, state="closed", merged_at="2026-12-12T07:06:34Z"),
            make_pr("lancedb/lancedb", 5646, state="closed", merged_at="2026-12-12T07:06:15Z"),
            make_pr("zeroclaw-labs/zeroclaw", 13510, state="closed", merged_at="2026-12-20T12:48:54Z"),
            make_pr("zeroclaw-labs/zeroclaw", 13670, state="closed", merged_at="2026-12-30T08:13:18Z"),
            make_pr("langgenius/dify", 48404, state="closed", merged_at="2026-12-12T13:33:56Z"),
        ]
        merged, _ = mod.filter_external_prs(raw_items, username="surferttt")
        rendered = mod.render_merged_section(
            merged, self.merged_highlights, self.display_names, repo_stars=SAMPLE_STARS
        )

        lines = rendered.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("- **Dify** (`164k★`) — Plugin provider construction"))
        self.assertEqual(
            lines[1],
            "- **ZeroClaw** (`34k★`) — Workspace Markdown memory loading & KV-cache-preserving prompt ordering. "
            "([#13510](https://github.com/zeroclaw-labs/zeroclaw/pull/13510), "
            "[#13670](https://github.com/zeroclaw-labs/zeroclaw/pull/13670))",
        )
        self.assertEqual(
            lines[2],
            "- **LanceDB** (`12k★`) — Hybrid search null-score handling & multi-vector fusion validation. "
            "([#5646](https://github.com/lancedb/lancedb/pull/5646), "
            "[#5647](https://github.com/lancedb/lancedb/pull/5647))",
        )

    def test_new_pr_in_highlighted_repo_falls_back_cleanly(self) -> None:
        raw_items = [
            make_pr("zeroclaw-labs/zeroclaw", 13510, state="closed", merged_at="2026-12-20T12:48:54Z"),
            make_pr("zeroclaw-labs/zeroclaw", 13670, state="closed", merged_at="2026-12-30T08:13:18Z"),
            make_pr(
                "zeroclaw-labs/zeroclaw",
                14099,
                state="closed",
                merged_at="2026-12-31T01:00:00Z",
                title="feat(router): add adaptive fallback timeout (#14000)",
            ),
        ]
        merged, _ = mod.filter_external_prs(raw_items, username="surferttt")
        rendered = mod.render_merged_section(
            merged, self.merged_highlights, self.display_names, repo_stars=SAMPLE_STARS
        )
        self.assertIn("#14099", rendered)
        self.assertIn("(+1 more)", rendered)

    def test_unknown_merged_repo_cleans_conventional_prefixes_and_issue_tags(self) -> None:
        self.assertEqual(
            mod.clean_pr_title("[issue-10339] [SDK] fix(eval): forward task_span (#10339)"),
            "Forward task_span",
        )
        self.assertEqual(
            mod.clean_pr_title("feat(merge-graphs)!: add opt-in --unify-labels (#5694)"),
            "Add opt-in --unify-labels",
        )
        self.assertEqual(
            mod.clean_pr_title("ui: save system messages added to existing chats."),
            "Save system messages added to existing chats",
        )

        raw_items = [
            make_pr(
                "acme-org/vector-kit",
                42,
                state="closed",
                merged_at="2026-12-25T10:00:00Z",
                title="feat(index): add hybrid BM25 fusion (#12)",
            ),
        ]
        merged, _ = mod.filter_external_prs(raw_items, username="surferttt")
        rendered = mod.render_merged_section(merged, self.merged_highlights, self.display_names)
        self.assertEqual(
            rendered,
            "- **Vector Kit** — Add hybrid BM25 fusion. ([#42](https://github.com/acme-org/vector-kit/pull/42))",
        )

    def test_active_section_and_zh_section_sync_consistently(self) -> None:
        self.assertEqual(
            mod.render_active_section([], self.display_names),
            "_No open pull requests at the moment._",
        )

        raw_items = [
            make_pr("zeroclaw-labs/zeroclaw", 13510, state="closed", merged_at="2026-12-20T12:48:54Z"),
            make_pr("zeroclaw-labs/zeroclaw", 13670, state="closed", merged_at="2026-12-30T08:13:18Z"),
            make_pr("infiniflow/ragflow", 24428, state="closed", merged_at="2026-12-30T06:17:10Z"),
            make_pr("NousResearch/hermes-agent", 169594, updated_at="2026-12-17T04:05:01Z"),
            make_pr("NousResearch/hermes-agent", 169577, updated_at="2026-12-14T01:55:25Z"),
            make_pr("ggml-org/llama.cpp", 35066, updated_at="2026-12-18T05:03:29Z"),
            make_pr("bytedance/deer-flow", 9234, updated_at="2026-12-13T08:58:49Z"),
        ]
        merged, active = mod.filter_external_prs(raw_items, username="surferttt")
        active_md = mod.render_active_section(active, self.display_names, repo_stars=SAMPLE_STARS)
        self.assertTrue(active_md.startswith("**Active (4 PRs):** **Hermes Agent**"))
        self.assertIn("**llama.cpp** ([#35066]", active_md)
        self.assertIn("**DeerFlow** ([#9234]", active_md)

        zh_md = mod.render_zh_merged_section(
            merged, self.merged_highlights, self.display_names, repo_stars=SAMPLE_STARS
        )
        self.assertIn("2 仓 3 条 PR", zh_md)
        self.assertIn("~131k★", zh_md)
        self.assertIn("**RAGFlow**（[#24428]", zh_md)
        self.assertIn("**ZeroClaw**（[#13510]", zh_md)
        self.assertIn("[#13670]", zh_md)

    def test_fetch_author_prs_supports_pagination_and_deduplication(self) -> None:
        page1 = (
            {
                "total_count": 2,
                "items": [make_pr("lancedb/lancedb", 5646, state="closed", merged_at="2026-12-12T07:06:15Z")],
            },
            "https://api.github.com/search/issues?q=is%3Apr+author%3Asurferttt&page=2",
        )
        page2 = (
            {
                "total_count": 2,
                "items": [
                    make_pr("lancedb/lancedb", 5646, state="closed", merged_at="2026-12-12T07:06:15Z"),
                    make_pr("comet-ml/opik", 10343, state="closed", merged_at="2026-12-15T11:00:57Z"),
                ],
            },
            None,
        )
        with mock.patch.object(mod, "fetch_json_page", side_effect=[page1, page2]) as mock_fetch:
            items = mod.fetch_author_prs("surferttt")

        self.assertEqual(mock_fetch.call_count, 2)
        self.assertEqual(len(items), 2)

    def test_terminal_card_svg_valid_xml_escaping_and_privacy(self) -> None:
        data = card_mod.TerminalCardData(
            merged_pr_count=8,
            merged_repo_count=6,
            cumulative_stars=379929,
            upstream_names=("Dify & Co", "RAGFlow <v2>", "CowAgent", "ZeroClaw", "Opik", "LanceDB"),
            active_pr_count=11,
            active_repo_count=8,
            active_preview_names=("Hermes Agent", "Orca", "Graphify", "llama.cpp", "DeerFlow", "LightRAG"),
            updated_date="2026-12-31",
        )
        for theme in ("light", "dark"):
            svg_text = card_mod.render_terminal_card_svg(data, theme)
            root = ET.fromstring(svg_text)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertEqual(root.attrib.get("viewBox"), "0 0 848 316")
            self.assertIn("Dify &amp; Co", svg_text)
            self.assertIn("RAGFlow &lt;v2&gt;", svg_text)
            self.assertIn("8 PRs across 6 repos (~380k cumulative ★)", svg_text)
            self.assertIn("2026-12-31 UTC", svg_text)
            self.assertNotIn("m202674022@hust.edu.cn", svg_text)
            self.assertNotIn("dishu", svg_text.lower())
            self.assertNotIn("security", svg_text.lower())

    def test_terminal_card_truncates_long_upstream_lists_safely(self) -> None:
        many = tuple(f"UpstreamRepo{i}" for i in range(1, 15))
        fitted = card_mod.format_delimited_fit(many, max_len=55)
        self.assertLessEqual(len(fitted), 55)
        self.assertIn("(+", fitted)

    def test_sync_readme_and_cards_are_idempotent(self) -> None:
        fake_items = [
            make_pr("comet-ml/opik", 10343, state="closed", merged_at="2026-12-15T11:00:57Z"),
            make_pr("zeroclaw-labs/zeroclaw", 13510, state="closed", merged_at="2026-12-20T12:48:54Z"),
            make_pr("zeroclaw-labs/zeroclaw", 13670, state="closed", merged_at="2026-12-30T08:13:18Z"),
            make_pr("bytedance/deer-flow", 9234, state="open", updated_at="2026-12-13T08:58:49Z"),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            readme = tmp / "README.md"
            highlights = tmp / "pr_highlights.json"
            card_dir = tmp / "dist"
            readme.write_text(SAMPLE_README, encoding="utf-8")
            highlights.write_text(json.dumps(SAMPLE_HIGHLIGHTS), encoding="utf-8")

            with (
                mock.patch.object(mod, "fetch_author_prs", return_value=fake_items),
                mock.patch.object(mod, "fetch_repo_stars", return_value=SAMPLE_STARS),
            ):
                changed_1 = mod.sync_profile_readme(
                    "surferttt",
                    readme,
                    highlights,
                    render_card_dir=card_dir,
                    updated_date="2026-12-31",
                )
                after_1 = readme.read_text(encoding="utf-8")
                light_1 = hashlib.sha256((card_dir / "terminal-card-light.svg").read_bytes()).hexdigest()
                dark_1 = hashlib.sha256((card_dir / "terminal-card-dark.svg").read_bytes()).hexdigest()

                changed_2 = mod.sync_profile_readme(
                    "surferttt",
                    readme,
                    highlights,
                    render_card_dir=card_dir,
                    updated_date="2026-12-31",
                )
                after_2 = readme.read_text(encoding="utf-8")
                light_2 = hashlib.sha256((card_dir / "terminal-card-light.svg").read_bytes()).hexdigest()
                dark_2 = hashlib.sha256((card_dir / "terminal-card-dark.svg").read_bytes()).hexdigest()

        self.assertTrue(changed_1)
        self.assertFalse(changed_2)
        self.assertEqual(after_1, after_2)
        self.assertEqual(light_1, light_2)
        self.assertEqual(dark_1, dark_2)
        self.assertIn("Keep everything outside markers untouched.", after_1)
        self.assertIn("Middle prose preserved.", after_1)
        self.assertIn("Footer preserved.", after_1)
        self.assertIn("**Merged — 3 PRs across 2 repos (~58k ★)**", after_1)
        self.assertIn("2 仓 3 条 PR", after_1)
        self.assertIn("**ZeroClaw**", after_1)
        self.assertIn("**Opik**", after_1)
        self.assertIn("**DeerFlow**", after_1)

    def test_skip_readme_renders_only_cards_without_touching_readme(self) -> None:
        fake_items = [
            make_pr("langgenius/dify", 48404, state="closed", merged_at="2026-12-12T13:33:56Z"),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            readme = tmp / "README.md"
            highlights = tmp / "pr_highlights.json"
            card_dir = tmp / "dist"
            readme.write_text("UNCHANGED", encoding="utf-8")
            highlights.write_text(json.dumps(SAMPLE_HIGHLIGHTS), encoding="utf-8")

            with (
                mock.patch.object(mod, "fetch_author_prs", return_value=fake_items),
                mock.patch.object(mod, "fetch_repo_stars", return_value=SAMPLE_STARS),
            ):
                code = mod.main(
                    [
                        "--readme",
                        str(readme),
                        "--highlights",
                        str(highlights),
                        "--skip-readme",
                        "--render-card-dir",
                        str(card_dir),
                        "--date",
                        "2026-12-31",
                    ]
                )

            self.assertEqual(code, 0)
            self.assertEqual(readme.read_text(encoding="utf-8"), "UNCHANGED")
            self.assertTrue((card_dir / "terminal-card-light.svg").exists())
            self.assertTrue((card_dir / "terminal-card-dark.svg").exists())

    def test_api_failure_exits_nonzero_and_does_not_overwrite_readme(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            readme = tmp / "README.md"
            highlights = tmp / "pr_highlights.json"
            readme.write_text(SAMPLE_README, encoding="utf-8")
            highlights.write_text(json.dumps(SAMPLE_HIGHLIGHTS), encoding="utf-8")

            with mock.patch.object(mod, "fetch_author_prs", side_effect=RuntimeError("API down")):
                code = mod.main(
                    [
                        "--readme",
                        str(readme),
                        "--highlights",
                        str(highlights),
                    ]
                )

            self.assertEqual(code, 1)
            self.assertEqual(readme.read_text(encoding="utf-8"), SAMPLE_README)

    def test_missing_marker_raises_without_modifying_readme(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            readme = tmp / "README.md"
            highlights = tmp / "pr_highlights.json"
            readme.write_text("# Broken README without markers\n", encoding="utf-8")
            highlights.write_text(json.dumps(SAMPLE_HIGHLIGHTS), encoding="utf-8")

            with (
                mock.patch.object(mod, "fetch_author_prs", return_value=[]),
                mock.patch.object(mod, "fetch_repo_stars", return_value={}),
            ):
                with self.assertRaises(ValueError):
                    mod.sync_profile_readme("surferttt", readme, highlights)

            self.assertEqual(readme.read_text(encoding="utf-8"), "# Broken README without markers\n")


if __name__ == "__main__":
    unittest.main()
