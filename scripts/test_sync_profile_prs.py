#!/usr/bin/env python3
"""Offline unit tests for scripts/sync_profile_prs.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_profile_prs as mod


SAMPLE_HIGHLIGHTS = {
    "merged_highlights": {
        "zeroclaw-labs/zeroclaw": {
            "name": "ZeroClaw",
            "summary": "Single-agent workspace Markdown memory note loading.",
        },
        "lancedb/lancedb": {
            "name": "LanceDB",
            "summary": "Null-score handling in hybrid search and null row ID validation in multi-vector rank fusion.",
        },
        "comet-ml/opik": {
            "name": "Opik",
            "summary": "Trace context (`task_span`) forwarding to callable metrics in combined optimization objectives.",
        },
        "langgenius/dify": {
            "name": "Dify",
            "summary": "Plugin provider construction in credential error handling.",
        },
    },
    "repo_display_names": {
        "NousResearch/hermes-agent": "Hermes Agent",
        "bytedance/deer-flow": "DeerFlow",
        "ggml-org/llama.cpp": "llama.cpp",
    },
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

<!-- MERGED_PRS_START -->
old merged
<!-- MERGED_PRS_END -->

Middle prose preserved.

<!-- ACTIVE_PRS_START -->
old active
<!-- ACTIVE_PRS_END -->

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

    def test_merged_highlights_append_future_prs_and_sort_by_latest_merge(self) -> None:
        raw_items = [
            make_pr(
                "lancedb/lancedb",
                5647,
                state="closed",
                merged_at="2026-12-12T07:06:34Z",
                title="fix(python): reject null row IDs",
            ),
            make_pr(
                "lancedb/lancedb",
                5646,
                state="closed",
                merged_at="2026-12-12T07:06:15Z",
                title="fix(python): preserve null scores",
            ),
            make_pr(
                "zeroclaw-labs/zeroclaw",
                13510,
                state="closed",
                merged_at="2026-12-20T12:48:54Z",
                title="fix(memory): read Markdown notes from single agent workspace",
            ),
            make_pr(
                "zeroclaw-labs/zeroclaw",
                14001,
                state="closed",
                merged_at="2026-12-27T09:00:00Z",
                title="fix(channels): keep stable user turn",
            ),
        ]
        merged, _ = mod.filter_external_prs(raw_items, username="surferttt")
        rendered = mod.render_merged_section(merged, self.merged_highlights, self.display_names)

        lines = rendered.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(
            lines[0],
            "- **ZeroClaw** — Single-agent workspace Markdown memory note loading. "
            "([#13510](https://github.com/zeroclaw-labs/zeroclaw/pull/13510), "
            "[#14001](https://github.com/zeroclaw-labs/zeroclaw/pull/14001))",
        )
        self.assertEqual(
            lines[1],
            "- **LanceDB** — Null-score handling in hybrid search and null row ID validation in multi-vector rank fusion. "
            "([#5646](https://github.com/lancedb/lancedb/pull/5646), "
            "[#5647](https://github.com/lancedb/lancedb/pull/5647))",
        )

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

    def test_active_section_groups_compacts_and_handles_empty(self) -> None:
        self.assertEqual(
            mod.render_active_section([], self.display_names),
            "_No open pull requests at the moment._",
        )

        raw_items = [
            make_pr("NousResearch/hermes-agent", 169594, updated_at="2026-12-17T04:05:01Z"),
            make_pr("NousResearch/hermes-agent", 169577, updated_at="2026-12-14T01:55:25Z"),
            make_pr("ggml-org/llama.cpp", 35066, updated_at="2026-12-18T05:03:29Z"),
            make_pr("bytedance/deer-flow", 9234, updated_at="2026-12-13T08:58:49Z"),
        ]
        _, active = mod.filter_external_prs(raw_items, username="surferttt")
        rendered = mod.render_active_section(active, self.display_names)
        self.assertEqual(
            rendered,
            "**llama.cpp** ([#35066](https://github.com/ggml-org/llama.cpp/pull/35066)) · "
            "**Hermes Agent** ([#169577](https://github.com/NousResearch/hermes-agent/pull/169577), "
            "[#169594](https://github.com/NousResearch/hermes-agent/pull/169594)) · "
            "**DeerFlow** ([#9234](https://github.com/bytedance/deer-flow/pull/9234))",
        )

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

    def test_sync_readme_is_idempotent_and_preserves_other_content(self) -> None:
        fake_items = [
            make_pr("comet-ml/opik", 10343, state="closed", merged_at="2026-12-15T11:00:57Z"),
            make_pr("bytedance/deer-flow", 9234, state="open", updated_at="2026-12-13T08:58:49Z"),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            readme = tmp / "README.md"
            highlights = tmp / "pr_highlights.json"
            readme.write_text(SAMPLE_README, encoding="utf-8")
            highlights.write_text(json.dumps(SAMPLE_HIGHLIGHTS), encoding="utf-8")

            with mock.patch.object(mod, "fetch_author_prs", return_value=fake_items):
                changed_first = mod.sync_profile_readme("surferttt", readme, highlights)
                after_first = readme.read_text(encoding="utf-8")
                changed_second = mod.sync_profile_readme("surferttt", readme, highlights)
                after_second = readme.read_text(encoding="utf-8")

        self.assertTrue(changed_first)
        self.assertFalse(changed_second)
        self.assertEqual(after_first, after_second)
        self.assertIn("Keep everything outside markers untouched.", after_first)
        self.assertIn("Middle prose preserved.", after_first)
        self.assertIn("Footer preserved.", after_first)
        self.assertIn("**Opik**", after_first)
        self.assertIn("**DeerFlow**", after_first)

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

            with mock.patch.object(mod, "fetch_author_prs", return_value=[]):
                with self.assertRaises(ValueError):
                    mod.sync_profile_readme("surferttt", readme, highlights)

            self.assertEqual(readme.read_text(encoding="utf-8"), "# Broken README without markers\n")


if __name__ == "__main__":
    unittest.main()
