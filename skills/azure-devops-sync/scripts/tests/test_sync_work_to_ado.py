#!/usr/bin/env python3
"""Unit tests for sync_work_to_ado.py (zero network calls)."""

from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import sync_work_to_ado as ado  # noqa: E402


class FakeAdoClient:
    """In-memory Azure DevOps client for testing sync() and backfill flows."""

    def __init__(
        self,
        project: str = "DemoProj",
        parents: dict[int, list[int]] | None = None,
        parent_fields: dict[int, dict] | None = None,
    ) -> None:
        self.project = project
        self._project = project
        self.next_id = 5000
        self.items: dict[int, dict] = {}
        self.parents: dict[int, list[int]] = {k: list(v) for k, v in (parents or {4000: []}).items()}
        self.calls: list[tuple[str, object]] = []
        extra_parent_fields = parent_fields or {}
        for pid in self.parents:
            fields = {
                "System.Title": f"Parent {pid}",
                "System.TeamProject": project,
                "System.WorkItemType": "Feature",
                **extra_parent_fields.get(pid, {}),
            }
            self.items.setdefault(pid, {"id": pid, "fields": fields, "relations": []})

    def add_existing_child(
        self,
        parent_id: int,
        item_id: int,
        fields: dict,
        work_item_type: str = "User Story",
    ) -> None:
        full_fields = {
            "System.TeamProject": self.project,
            "System.WorkItemType": work_item_type,
            **fields,
        }
        self.items[item_id] = {"id": item_id, "fields": full_fields, "relations": []}
        self.parents.setdefault(parent_id, []).append(item_id)

    def get_work_item(self, work_item_id: int, expand: str | None = None) -> dict:
        if work_item_id not in self.items:
            raise ado.AdoError(f"Work item {work_item_id} not found")
        item = dict(self.items[work_item_id])
        if expand == "relations" and work_item_id in self.parents:
            item["relations"] = [
                {
                    "rel": "System.LinkTypes.Hierarchy-Forward",
                    "url": f"https://dev.azure.com/Org/_apis/wit/workItems/{cid}",
                }
                for cid in self.parents[work_item_id]
            ]
        return item

    def get_work_items_batch(self, ids: list[int], fields: list[str]) -> list[dict]:
        out = []
        for wid in ids:
            if wid in self.items:
                raw = self.items[wid]
                filtered = {k: v for k, v in raw["fields"].items() if k in fields}
                out.append({"id": wid, "fields": filtered})
        return out

    def create_work_item(
        self,
        work_item_type: str,
        operations: list[dict],
        bypass_rules: bool = False,
    ) -> dict:
        self.calls.append(("create", (work_item_type, list(operations))))
        new_id = self.next_id
        self.next_id += 1
        fields: dict = {
            "System.WorkItemType": work_item_type,
            "System.TeamProject": self.project,
            "System.State": "New",
        }
        for op in operations:
            if op["path"].startswith("/fields/"):
                fields[op["path"].removeprefix("/fields/")] = op["value"]
            elif op["path"] == "/relations/-":
                url = str(op["value"].get("url") or "")
                match = re.search(r"/workItems/(\d+)$", url)
                if match:
                    self.parents.setdefault(int(match.group(1)), []).append(new_id)
        item = {"id": new_id, "fields": fields, "relations": []}
        self.items[new_id] = item
        return item

    def update_work_item(
        self,
        work_item_id: int,
        operations: list[dict],
        bypass_rules: bool = False,
    ) -> dict:
        self.calls.append(("update", (work_item_id, list(operations))))
        item = self.items[work_item_id]
        for op in operations:
            if op["path"].startswith("/fields/"):
                item["fields"][op["path"].removeprefix("/fields/")] = op["value"]
        return item


def _make_args(**overrides) -> argparse.Namespace:
    base = {
        "org_url": "https://dev.azure.com/Org",
        "project": "DemoProj",
        "parent_id": 4000,
        "work_item_type": "auto",
        "no_tags": False,
        "extra_tag": [],
        "area_path": "",
        "iteration_path": "",
        "assigned_to": "",
        "points_field": ado.DEFAULT_POINTS_FIELD,
        "points": "",
        "points_file": None,
        "points_default": "",
        "points_only": False,
        "no_context": False,
        "no_state": False,
        "no_write_metadata": False,
        "link_existing": False,
        "bypass_rules": False,
        "force": False,
        "dry_run": False,
        "offline": False,
        "json": False,
        "file": [],
        "bmad_store": None,
        "store": Path("docs/work"),
    }
    base.update(overrides)
    return argparse.Namespace(**base)


def _write_work_file(
    folder: Path,
    filename: str,
    *,
    item_id: str = "01",
    item_type: str = "feature",
    status: str = "planned",
    title: str = "Implement checkout rounding",
    request: str = "- **Asked:** Round split line items cleanly.",
    dod: str = "- [ ] Boundary test covers split-cent rounding.",
    done_why: str = "",
    verification: str = "",
    extra_fm: str = "",
    eol: str = "\n",
    bom: bool = False,
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    fm_lines = [
        "---",
        f'id: "{item_id}"',
        f"type: {item_type}",
        f"status: {status}",
        "created: 2026-12-13",
    ]
    if extra_fm:
        fm_lines.extend(extra_fm.splitlines())
    fm_lines.append("---")
    lines = fm_lines + [
        "",
        f"# {title}",
        "",
        "## Request",
        request,
        "",
        "## Definition of Done",
        dod,
        "",
        "## What Was Done & Why",
        done_why,
        "",
        "## Verification & Review",
        verification,
        "",
    ]
    text = eol.join(lines)
    raw = (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
    path = folder / filename
    path.write_bytes(raw)
    return path


class SyncWorkToAdoTests(unittest.TestCase):
    def test_url_parsing_git_detection_and_branch_flattening(self) -> None:
        cases = [
            ("https://dev.azure.com/MyOrg/MyProj/_git/MyRepo", ("https://dev.azure.com/MyOrg", "MyProj")),
            ("https://dev.azure.com/MyOrg/_git/SameNameProj", ("https://dev.azure.com/MyOrg", "SameNameProj")),
            ("https://MyOrg.visualstudio.com/_git/LegacyShort", ("https://dev.azure.com/MyOrg", "LegacyShort")),
            ("https://MyOrg.visualstudio.com/DefaultCollection/LegacyProj/_git/Repo", ("https://dev.azure.com/MyOrg", "LegacyProj")),
            ("git@ssh.dev.azure.com:v3/MyOrg/SshProj/Repo", ("https://dev.azure.com/MyOrg", "SshProj")),
        ]
        for url, expected in cases:
            self.assertEqual(ado.parse_ado_remote_url(url), expected, msg=url)

        self.assertEqual(ado.flatten_branch_name("feat/billing-v2"), "feat-billing-v2")
        # Caps at 48 chars on '-' boundaries (never cutting mid-word like '...-li').
        long_branch = "users/dev/12345-fix-invoice-rounding-on-split-line-items-with-extra-tax"
        slug = ado.flatten_branch_name(long_branch)
        self.assertEqual(slug, "users-dev-12345-fix-invoice-rounding-on-split")
        self.assertLessEqual(len(slug), ado.MAX_SLUG_LEN)

        # org_url validation rejects http:// and embedded userinfo.
        self.assertEqual(ado.validate_org_url("https://dev.azure.com/MyOrg/"), "https://dev.azure.com/MyOrg")
        with self.assertRaises(ValueError):
            ado.validate_org_url("http://dev.azure.com/MyOrg")
        with self.assertRaises(ValueError):
            ado.validate_org_url("https://user:secret@dev.azure.com/MyOrg")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "-C", str(root), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(root), "remote", "add", "origin", "https://dev.azure.com/ExampleOrg/_git/AutoProj"],
                check=True,
                capture_output=True,
            )
            self.assertEqual(ado.detect_ado_from_git(root), ("https://dev.azure.com/ExampleOrg", "AutoProj"))
            self.assertEqual(ado.detect_current_branch(root), "main")

    def test_discover_and_json_with_overview_and_bug_inference(self) -> None:
        for flags in (["--discover", "--backfill-bmad-tags", "--parent-id", "1"],
                      ["--offline", "--dry-run", "--list-paths"],
                      ["--offline", "--dry-run", "--backfill-bmad-tags", "--parent-id", "1"],
                      ["--discover", "--list-paths"], ["--list-paths", "--backfill-bmad-tags"]):
            with self.subTest(flags=flags), mock.patch.object(ado, "_init_ado_client", return_value=None) as client, \
                    redirect_stderr(io.StringIO()):
                self.assertEqual(ado.main(flags), 2)
                client.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            folder = store / "2026-12-13-feat-billing"
            folder.mkdir(parents=True)
            (folder / "00-overview.md").write_text("# Billing\nShared billing context.\n", encoding="utf-8")
            backlog = store / "_backlog"
            backlog.mkdir(parents=True)
            (backlog / "future-export.md").write_text(
                "---\ntype: feature\nstatus: open\ncreated: 2026-12-13\n---\n\n# Future Export\n",
                encoding="utf-8",
            )
            # Also include a digit-prefixed slug matching WORK_ITEM_FILE_RE to prove _dated_folders() skips _backlog/.
            (backlog / "404-error-page.md").write_text(
                "---\ntype: bug\nstatus: open\ncreated: 2026-12-13\n---\n\n# 404 Error Page\n",
                encoding="utf-8",
            )
            _write_work_file(folder, "01-invoice-api.md", item_id="01", item_type="feature", title="Invoice API")
            _write_work_file(folder, "02-fix-tax.md", item_id="02", item_type="bug", status="done", title="Fix tax rounding")
            _write_work_file(
                folder,
                "03-already-synced.md",
                item_id="03",
                title="Synced item",
                extra_fm="ado_work_item_id: 9001",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ado.main(["--project-root", str(root), "--discover", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["total"], 2)
            group_items = payload["groups"]["2026-12-13-feat-billing"]
            self.assertEqual([i["number"] for i in group_items], ["01", "02"])
            self.assertEqual(group_items[0]["work_item_type"], "User Story")
            self.assertEqual(group_items[0]["ado_state"], "New")
            self.assertEqual(group_items[1]["work_item_type"], "Bug")
            self.assertEqual(group_items[1]["ado_state"], "Resolved")

            # Verify 00-overview.md is loaded into description_markdown and excluded from children.
            parsed = ado.discover_work_items(store)
            self.assertEqual(len(parsed), 3)
            self.assertIn("Shared billing context.", parsed[0].description_markdown(include_context=True))
            self.assertNotIn("Shared billing context.", parsed[0].description_markdown(include_context=False))

            # --include-synced returns all 3 items.
            buf_all = io.StringIO()
            with redirect_stdout(buf_all):
                rc_all = ado.main(["--project-root", str(root), "--discover", "--include-synced", "--json"])
            self.assertEqual(rc_all, 0)
            self.assertEqual(json.loads(buf_all.getvalue())["total"], 3)

    def test_branch_disambiguation_and_current_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            subprocess.run(["git", "-C", str(root), "init", "-b", "fix/rounding"], check=True, capture_output=True)
            _write_work_file(store / "2026-09-01-fix-rounding", "01-old.md", title="Old rounding fix")
            _write_work_file(store / "2026-12-13-fix-rounding", "01-new.md", title="New rounding fix")

            # Bare --branch fails loudly when two dated folders match.
            err = io.StringIO()
            with redirect_stderr(err):
                rc = ado.main(["--project-root", str(root), "--branch", "fix/rounding", "--discover"])
            self.assertEqual(rc, 2)
            self.assertIn("Ambiguous branch", err.getvalue())

            # Full dated folder name succeeds.
            out = io.StringIO()
            with redirect_stdout(out):
                rc = ado.main(["--project-root", str(root), "--branch", "2026-09-01-fix-rounding", "--discover", "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue())["groups"]["2026-09-01-fix-rounding"][0]["title"], "Old rounding fix")

            # --current-branch picks newest matching dated folder.
            out_cur = io.StringIO()
            with redirect_stdout(out_cur):
                rc = ado.main(["--project-root", str(root), "--current-branch", "--discover", "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(out_cur.getvalue())
            self.assertIn("2026-12-13-fix-rounding", data["groups"])
            self.assertEqual(data["groups"]["2026-12-13-fix-rounding"][0]["title"], "New rounding fix")

            # Detached HEAD errors clearly.
            with mock.patch.object(ado, "subprocess") as fake_sub:
                fake_sub.run.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="\n", stderr="")
                with self.assertRaises(ValueError) as ctx:
                    ado.detect_current_branch(root)
                self.assertIn("Detached HEAD", str(ctx.exception))

            # Ambiguous --group fails with exit 2.
            err_grp = io.StringIO()
            with redirect_stderr(err_grp):
                rc_grp = ado.main(["--project-root", str(root), "--group", "fix/rounding", "--discover"])
            self.assertEqual(rc_grp, 2)
            self.assertIn("Ambiguous branch", err_grp.getvalue())

            # Non-discover --branch / --current-branch includes already-synced items for reconciliation.
            _write_work_file(
                store / "2026-12-13-fix-rounding",
                "02-synced.md",
                item_id="02",
                title="Synced item",
                extra_fm="ado_work_item_id: 9500",
            )
            out_sync = io.StringIO()
            with redirect_stdout(out_sync):
                rc_sync = ado.main(
                    [
                        "--project-root",
                        str(root),
                        "--current-branch",
                        "--parent-id",
                        "4000",
                        "--dry-run",
                        "--offline",
                    ]
                )
            self.assertEqual(rc_sync, 0)
            self.assertIn("2026-12-13-fix-rounding/02", out_sync.getvalue())

            # Explicit --file on 00-overview.md renders fallback body without duplicating overview context.
            ov = store / "2026-12-13-fix-rounding" / "00-overview.md"
            ov.write_text("# Rounding Overview\nHigh-level rationale for rounding.\n", encoding="utf-8")
            ov_item = ado.collect_file_items([str(ov)], store)[0]
            self.assertEqual(ov_item.overview_md, "")
            self.assertIn("High-level rationale for rounding.", ov_item.description_markdown())

    def test_monotonic_state_mapping_and_terminal_protection(self) -> None:
        self.assertEqual(ado.map_state("planned"), "New")
        self.assertEqual(ado.map_state("blocked"), "Active")
        self.assertEqual(ado.map_state("done"), "Resolved")

        self.assertEqual(ado.resolve_target_state("New", "Active"), "Active")
        self.assertEqual(ado.resolve_target_state("New", "Resolved"), "Resolved")
        self.assertEqual(ado.resolve_target_state("Active", "Resolved"), "Resolved")
        # Never regress or alter terminal / Scrum-active states.
        self.assertIsNone(ado.resolve_target_state("Resolved", "Active"))
        self.assertIsNone(ado.resolve_target_state("Active", "New"))
        self.assertIsNone(ado.resolve_target_state("Committed", "New"))
        self.assertIsNone(ado.resolve_target_state("CustomReview", "New"))
        self.assertIsNone(ado.resolve_target_state("Closed", "Resolved"))
        self.assertIsNone(ado.resolve_target_state("Removed", "Resolved"))
        self.assertIsNone(ado.resolve_target_state("Done", "Resolved"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            f = _write_work_file(
                store / "2026-12-13-feat-state",
                "01-state.md",
                status="done",
                title="Closed already",
                extra_fm="ado_work_item_id: 6001",
            )
            f_new_done = _write_work_file(
                store / "2026-12-13-feat-state",
                "02-create-done.md",
                item_id="02",
                status="done",
                title="Created already done",
            )
            ado.REPO_ROOT = root
            client = FakeAdoClient()
            client.add_existing_child(
                4000,
                6001,
                {"System.Title": "Closed already", "System.State": "Closed", "System.Tags": "feat-state"},
            )
            args = _make_args(force=True, store=store)
            with redirect_stdout(io.StringIO()):
                rc = ado.sync(
                    client,
                    [ado.parse_work_file(f, store=store), ado.parse_work_file(f_new_done, store=store)],
                    args,
                )
            self.assertEqual(rc, 0)
            # Existing Closed item's state is untouched.
            self.assertEqual(client.items[6001]["fields"]["System.State"], "Closed")
            for kind, payload in client.calls:
                if kind == "update" and payload[0] == 6001:
                    self.assertFalse(any(op["path"] == "/fields/System.State" for op in payload[1]))
            # Newly created done item omits System.State in POST and transitions New -> Resolved in follow-up PATCH.
            create_ops = [ops for kind, (_, ops) in client.calls if kind == "create"][0]
            self.assertFalse(any(op["path"] == "/fields/System.State" for op in create_ops))
            self.assertEqual(client.items[5000]["fields"]["System.State"], "Resolved")

    def test_zero_tag_pollution_and_no_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            f1 = _write_work_file(store / "2026-12-13-feat-clean", "01-one.md", title="Item One")
            f2 = _write_work_file(store / "2026-12-13-feat-clean", "02-two.md", title="Item Two")
            ado.REPO_ROOT = root

            client = FakeAdoClient()
            args_default = _make_args(store=store)
            with redirect_stdout(io.StringIO()):
                ado.sync(client, [ado.parse_work_file(f1, store=store)], args_default)
            created_tags = ado.parse_tags(client.items[5000]["fields"].get("System.Tags"))
            self.assertEqual(created_tags, ["feat-clean"])

            # Manually added tag in ADO is preserved on update.
            client.items[5000]["fields"]["System.Tags"] = "feat-clean; manual-ops"
            item1_again = ado.parse_work_file(f1, store=store)
            with redirect_stdout(io.StringIO()):
                ado.sync(client, [item1_again], _make_args(store=store, extra_tag=["release-1"]))
            updated_tags = ado.parse_tags(client.items[5000]["fields"].get("System.Tags"))
            self.assertEqual(updated_tags, ["feat-clean", "manual-ops", "release-1"])

            # --no-tags emits zero tags on create.
            with redirect_stdout(io.StringIO()):
                ado.sync(client, [ado.parse_work_file(f2, store=store)], _make_args(store=store, no_tags=True))
            self.assertNotIn("System.Tags", client.items[5001]["fields"])

    def test_local_sync_hash_idempotency_and_bom_crlf_writeback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            f = _write_work_file(
                store / "2026-12-13-feat-bom",
                "01-bom.md",
                status="planned",
                title="BOM Preserved Item",
                eol="\r\n",
                bom=True,
            )
            ado.REPO_ROOT = root
            client = FakeAdoClient()
            args = _make_args(store=store, points_default="0.5")

            # Live --dry-run before create makes zero ADO calls and leaves file bytes untouched.
            orig_bytes = f.read_bytes()
            dry_items = [ado.parse_work_file(f, store=store)]
            ado.assign_points(dry_items, args)
            with redirect_stdout(io.StringIO()):
                rc_dry = ado.sync(client, dry_items, _make_args(store=store, points_default="0.5", dry_run=True))
            self.assertEqual(rc_dry, 0)
            self.assertEqual(client.calls, [])
            self.assertEqual(f.read_bytes(), orig_bytes)

            # First sync creates and writes all 4 ado_* frontmatter fields preserving BOM + CRLF.
            items = [ado.parse_work_file(f, store=store)]
            ado.assign_points(items, args)
            out1 = io.StringIO()
            with redirect_stdout(out1):
                rc1 = ado.sync(client, items, args)
            self.assertEqual(rc1, 0)
            self.assertIn("Commit these docs/work/ changes", out1.getvalue())

            raw_after = f.read_bytes()
            self.assertTrue(raw_after.startswith(b"\xef\xbb\xbf"))
            text_after = raw_after[3:].decode("utf-8")
            self.assertIn("\r\n", text_after)
            self.assertNotIn("\n", text_after.replace("\r\n", ""))
            wid, url, pid, sync_hash = ado._read_ado_frontmatter(text_after)
            self.assertEqual(wid, 5000)
            self.assertEqual(pid, 4000)
            self.assertIn("/_workitems/edit/5000", url)
            self.assertEqual(len(sync_hash), 12)

            # Second sync WITHOUT repeating --points-default is still a pure no-op (zero HTML clobber).
            client.calls.clear()
            items2 = [ado.parse_work_file(f, store=store)]
            with redirect_stdout(io.StringIO()):
                rc2 = ado.sync(client, items2, _make_args(store=store))
            self.assertEqual(rc2, 0)
            self.assertEqual(client.calls, [])

            # --no-write-metadata updates ADO on live run without touching local file.
            f_nometa = _write_work_file(store / "2026-12-13-feat-bom", "02-nometa.md", item_id="02", title="No Meta")
            nometa_before = f_nometa.read_bytes()
            with redirect_stdout(io.StringIO()):
                rc_nm = ado.sync(
                    client,
                    [ado.parse_work_file(f_nometa, store=store)],
                    _make_args(store=store, no_write_metadata=True),
                )
            self.assertEqual(rc_nm, 0)
            self.assertEqual(f_nometa.read_bytes(), nometa_before)
            client.calls.clear()

            # Status change planned -> done with unchanged body patches ONLY System.State.
            f.write_bytes(raw_after.replace(b"status: planned", b"status: done"))
            items3 = [ado.parse_work_file(f, store=store)]
            ado.assign_points(items3, args)
            with redirect_stdout(io.StringIO()):
                rc3 = ado.sync(client, items3, args)
            self.assertEqual(rc3, 0)
            self.assertEqual(len(client.calls), 1)
            _, (_, ops) = client.calls[0]
            self.assertEqual(ops, [{"op": "add", "path": "/fields/System.State", "value": "Resolved"}])

            # Body edit changes ado_sync_hash and updates Description + frontmatter hash.
            client.calls.clear()
            f.write_bytes(f.read_bytes().replace(b"Round split line items cleanly.", b"Updated request body."))
            items4 = [ado.parse_work_file(f, store=store)]
            ado.assign_points(items4, args)
            with redirect_stdout(io.StringIO()):
                rc4 = ado.sync(client, items4, args)
            self.assertEqual(rc4, 0)
            self.assertEqual(len(client.calls), 1)
            _, (_, ops4) = client.calls[0]
            self.assertTrue(any(op["path"] == "/fields/System.Description" for op in ops4))
            _, _, _, new_hash = ado._read_ado_frontmatter(f.read_text(encoding="utf-8-sig"))
            self.assertNotEqual(new_hash, sync_hash)

    def test_normalized_title_duplicate_guard_and_link_existing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            f = _write_work_file(
                store / "2026-12-13-feat-dup",
                "01-dup.md",
                title="Fix Billing — Split Rounding",
            )
            ado.REPO_ROOT = root
            client = FakeAdoClient()
            client.add_existing_child(
                4000,
                7001,
                {"System.Title": "fix billing -  split rounding", "System.State": "New", "System.Tags": ""},
            )

            # Without --link-existing: halts loudly instead of creating a duplicate.
            with self.assertRaises(ado.AdoError) as ctx:
                ado.sync(client, [ado.parse_work_file(f, store=store)], _make_args(store=store))
            self.assertIn("--link-existing", str(ctx.exception))
            self.assertIn("#7001", str(ctx.exception))
            self.assertEqual(client.calls, [])

            # With --link-existing: binds to #7001 and backfills frontmatter.
            with redirect_stdout(io.StringIO()):
                rc = ado.sync(client, [ado.parse_work_file(f, store=store)], _make_args(store=store, link_existing=True))
            self.assertEqual(rc, 0)
            wid, _, pid, sync_hash = ado._read_ado_frontmatter(f.read_text(encoding="utf-8-sig"))
            self.assertEqual((wid, pid), (7001, 4000))
            self.assertEqual(len(sync_hash), 12)

            # Ambiguous duplicate (two existing children with same normalized title) halts even with --link-existing.
            f2 = _write_work_file(store / "2026-12-13-feat-dup", "02-ambig.md", title="Shared Title")
            client.add_existing_child(4000, 7002, {"System.Title": "Shared Title", "System.State": "New"})
            client.add_existing_child(4000, 7003, {"System.Title": "shared title", "System.State": "New"})
            with self.assertRaises(ado.AdoError) as ctx2:
                ado.sync(client, [ado.parse_work_file(f2, store=store)], _make_args(store=store, link_existing=True))
            self.assertIn("Ambiguous duplicate", str(ctx2.exception))

            # Double-claim guard: even when only the unlinked item is passed (e.g. --unsynced-only / --only),
            # claimed_ids seeded from docs/work/ prevents double-linking to #7001 already owned by 01-dup.md.
            f3 = _write_work_file(store / "2026-12-13-feat-dup", "03-double.md", item_id="03", title="Fix Billing - Split Rounding")
            with self.assertRaises(ado.AdoError) as ctx3:
                ado.sync(
                    client,
                    [ado.parse_work_file(f3, store=store)],
                    _make_args(store=store, link_existing=True),
                )
            self.assertIn("already claimed", str(ctx3.exception))

    def test_parent_field_inheritance_and_cross_project_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            f1 = _write_work_file(store / "2026-12-13-feat-inh", "01-same.md", title="Same project child")
            f2 = _write_work_file(store / "2026-12-13-feat-inh", "02-cross.md", title="Cross project child")
            ado.REPO_ROOT = root

            client = FakeAdoClient(
                project="DemoProj",
                parents={4000: [], 4001: []},
                parent_fields={
                    4000: {
                        "System.TeamProject": "DemoProj",
                        "System.AreaPath": r"DemoProj\Platform",
                        "System.IterationPath": r"DemoProj\Sprint 12",
                        "System.AssignedTo": {"uniqueName": "dev@example.com"},
                    },
                    4001: {
                        "System.TeamProject": "OtherProj",
                        "System.AreaPath": r"OtherProj\Core",
                        "System.IterationPath": r"OtherProj\Sprint 9",
                        "System.AssignedTo": {"uniqueName": "lead@example.com"},
                    },
                },
            )
            items = [ado.parse_work_file(f1, store=store), ado.parse_work_file(f2, store=store)]
            with redirect_stdout(io.StringIO()):
                rc = ado.sync(client, items, _make_args(store=store), parent_ids=[4000, 4001])
            self.assertEqual(rc, 0)

            same_fields = client.items[5000]["fields"]
            self.assertEqual(same_fields["System.AreaPath"], r"DemoProj\Platform")
            self.assertEqual(same_fields["System.IterationPath"], r"DemoProj\Sprint 12")
            self.assertEqual(same_fields["System.AssignedTo"], "dev@example.com")

            cross_fields = client.items[5001]["fields"]
            self.assertNotIn("System.AreaPath", cross_fields)
            self.assertNotIn("System.IterationPath", cross_fields)
            self.assertEqual(cross_fields["System.AssignedTo"], "lead@example.com")

            # Inactive parent assignee skipped; CLI override wins on create; omitted flags never overwrite on update.
            client.items[4002] = {
                "id": 4002,
                "fields": {
                    "System.TeamProject": "DemoProj",
                    "System.WorkItemType": "Feature",
                    "System.AreaPath": r"DemoProj\Legacy",
                    "System.AssignedTo": {"uniqueName": "old@example.com", "inactive": True},
                },
                "relations": [],
            }
            client.parents[4002] = []
            f3 = _write_work_file(store / "2026-12-13-feat-inh", "03-inactive.md", item_id="03", title="Inactive parent")
            with redirect_stdout(io.StringIO()):
                ado.sync(
                    client,
                    [ado.parse_work_file(f3, store=store)],
                    _make_args(store=store, area_path=r"DemoProj\Override"),
                    parent_ids=[4002],
                )
            self.assertNotIn("System.AssignedTo", client.items[5002]["fields"])
            self.assertEqual(client.items[5002]["fields"]["System.AreaPath"], r"DemoProj\Override")

            # Update with omitted flags leaves manually changed ADO AreaPath untouched.
            client.items[5002]["fields"]["System.AreaPath"] = r"DemoProj\ManualArea"
            f3.write_text(f3.read_text(encoding="utf-8").replace("Inactive parent", "Inactive parent v2"), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                ado.sync(client, [ado.parse_work_file(f3, store=store)], _make_args(store=store), parent_ids=[4002])
            self.assertEqual(client.items[5002]["fields"]["System.AreaPath"], r"DemoProj\ManualArea")

            # Direct non-child ado_work_item_id: cross-project and wrong-type (Feature) refused; valid non-child preserves ado_parent_id.
            client.items[9801] = {
                "id": 9801,
                "fields": {"System.Title": "Other", "System.TeamProject": "OtherProj", "System.WorkItemType": "User Story", "System.State": "New"},
                "relations": [],
            }
            client.items[9802] = {
                "id": 9802,
                "fields": {"System.Title": "Big Feature", "System.TeamProject": "DemoProj", "System.WorkItemType": "Feature", "System.State": "New"},
                "relations": [],
            }
            client.items[9803] = {
                "id": 9803,
                "fields": {"System.Title": "Detached Story", "System.TeamProject": "DemoProj", "System.WorkItemType": "User Story", "System.State": "New"},
                "relations": [],
            }
            f_xp = _write_work_file(store / "2026-12-13-feat-inh", "04-xp.md", item_id="04", title="Other", extra_fm="ado_work_item_id: 9801")
            with self.assertRaises(ado.AdoError):
                ado.sync(client, [ado.parse_work_file(f_xp, store=store)], _make_args(store=store), parent_ids=[4000])
            f_wt = _write_work_file(store / "2026-12-13-feat-inh", "05-wt.md", item_id="05", title="Big Feature", extra_fm="ado_work_item_id: 9802")
            with self.assertRaises(ado.AdoError):
                ado.sync(client, [ado.parse_work_file(f_wt, store=store)], _make_args(store=store), parent_ids=[4000])
            f_nc = _write_work_file(
                store / "2026-12-13-feat-inh",
                "06-nc.md",
                item_id="06",
                title="Detached Story",
                extra_fm="ado_work_item_id: 9803\nado_parent_id: 3333",
            )
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                ado.sync(client, [ado.parse_work_file(f_nc, store=store)], _make_args(store=store), parent_ids=[4000])
            _, _, preserved_parent, _ = ado._read_ado_frontmatter(f_nc.read_text(encoding="utf-8"))
            self.assertEqual(preserved_parent, 3333)

    def test_points_only_human_touch_hours_and_only_leading_zero(self) -> None:
        self.assertEqual(ado.points_from_hours(6.0, "test"), 1)
        self.assertEqual(ado.points_from_hours(12.0, "test"), 2)
        self.assertEqual(ado.points_from_hours(18.0, "test"), 3)
        self.assertEqual(ado.points_from_hours(30.0, "test"), 5)
        with self.assertRaises(ado.EstimateError):
            ado.points_from_hours(31.0, "test")
        with self.assertRaises(ado.EstimateError):
            ado.parse_points_value(8, "test")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            f1 = _write_work_file(
                store / "2026-12-13-feat-pts",
                "01-first.md",
                item_id="01",
                status="done",
                title="Changed Local Title",
                extra_fm="ado_work_item_id: 8001",
            )
            _write_work_file(
                store / "2026-12-13-feat-pts",
                "02-second.md",
                item_id="02",
                title="Second",
                extra_fm="ado_work_item_id: 8002",
            )
            ado.REPO_ROOT = root

            # UTF-8 BOM points file loads cleanly and --points overrides it.
            pts_file = root / "estimates.json"
            pts_file.write_bytes(b'\xef\xbb\xbf{"01": "18h", "02": 1}')

            # --only 1 matches 01-first.md.
            out = io.StringIO()
            with redirect_stdout(out):
                rc = ado.main(
                    [
                        "--project-root",
                        str(root),
                        "--branch",
                        "feat-pts",
                        "--only",
                        "1",
                        "--include-synced",
                        "--discover",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue())["total"], 1)

            client = FakeAdoClient()
            client.add_existing_child(4000, 8001, {"System.Title": "First", "System.State": "Active"})
            item1 = ado.parse_work_file(f1, store=store)
            args = _make_args(store=store, points="1=10h", points_file=pts_file, points_only=True)
            ado.assign_points([item1], args)
            self.assertEqual(item1.points, 2)
            with redirect_stdout(io.StringIO()):
                rc_pts = ado.sync(client, [item1], args)
            self.assertEqual(rc_pts, 0)
            # Points-only emits a single PATCH touching ONLY StoryPoints (leaving Title/State untouched).
            self.assertEqual(len(client.calls), 1)
            self.assertEqual(
                client.calls[0][1][1],
                [{"op": "add", "path": "/fields/" + ado.DEFAULT_POINTS_FIELD, "value": 2}],
            )
            self.assertEqual(client.items[8001]["fields"]["System.Title"], "First")
            self.assertEqual(client.items[8001]["fields"]["System.State"], "Active")

            # --points-only --link-existing binds unlinked child by title, but refuses to re-link an already-linked item from another parent.
            client.add_existing_child(4000, 8010, {"System.Title": "Linkable Child", "System.State": "Active"})
            f_link = _write_work_file(store / "2026-12-13-feat-pts", "04-link.md", item_id="04", title="Linkable Child")
            item_link = ado.parse_work_file(f_link, store=store)
            item_link.points = 3
            with redirect_stdout(io.StringIO()):
                ado.sync(client, [item_link], _make_args(store=store, points_only=True, link_existing=True))
            self.assertEqual(client.items[8010]["fields"][ado.DEFAULT_POINTS_FIELD], 3)

            f_other = _write_work_file(
                store / "2026-12-13-feat-pts",
                "05-other.md",
                item_id="05",
                title="Linkable Child",
                extra_fm="ado_work_item_id: 9999\nado_parent_id: 3000",
            )
            item_other = ado.parse_work_file(f_other, store=store)
            item_other.points = 5
            with self.assertRaises(ado.AdoError), redirect_stderr(io.StringIO()):
                ado.sync(client, [item_other], _make_args(store=store, points_only=True, link_existing=True))

            # Points-only refuses to create missing child.
            f3 = _write_work_file(store / "2026-12-13-feat-pts", "03-missing.md", item_id="03", title="Missing")
            item3 = ado.parse_work_file(f3, store=store)
            item3.points = 1
            with self.assertRaises(ado.AdoError):
                ado.sync(client, [item3], _make_args(store=store, points_only=True))

    def test_backfill_bmad_tags_json_dry_run_and_writeback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bmad_dir = root / "_bmad-output"
            bmad_dir.mkdir()
            story_md = bmad_dir / "story-10-p1-checkout.md"
            story_md.write_text("---\nid: 10.p1\nstatus: ready\n---\n\n# Story 10.p1: Checkout\n", encoding="utf-8")
            plan_md = bmad_dir / "plan-cache-fix.md"
            plan_md.write_text("# Cache Fix\n", encoding="utf-8")
            backlog_plan = bmad_dir / "rate-limit-plan.md"
            backlog_plan.write_text("# Rate Limit\n", encoding="utf-8")
            ado.REPO_ROOT = root

            client = FakeAdoClient()
            client.add_existing_child(
                4000,
                9101,
                {"System.Title": "Story 10.p1 — Checkout", "System.State": "New", "System.Tags": "bmad; epic-10; story-10.p1"},
            )
            # Legacy BMad strips leading plan- and trailing -plan before emitting bmad-item-<slug>.
            client.add_existing_child(
                4000,
                9102,
                {"System.Title": "Cache Fix", "System.State": "Active", "System.Tags": "bmad; bmad-item-cache-fix"},
            )
            client.add_existing_child(
                4000,
                9103,
                {"System.Title": "Rate Limit", "System.State": "New", "System.Tags": "bmad; bmad-item-rate-limit"},
            )

            # Dry-run JSON does not touch files.
            buf_dry = io.StringIO()
            with redirect_stdout(buf_dry):
                rc_dry = ado.backfill_bmad_tags(
                    client,
                    [4000],
                    _make_args(bmad_store=bmad_dir, dry_run=True, json=True),
                )
            self.assertEqual(rc_dry, 0)
            report = json.loads(buf_dry.getvalue())
            self.assertEqual(len(report["matches"]), 3)
            self.assertEqual({b["status"] for b in report["backfilled"]}, {"dry-run"})
            self.assertNotIn("ado_work_item_id", story_md.read_text(encoding="utf-8"))

            # Live backfill writes ado_work_item_id, ado_url, ado_parent_id cleanly.
            with redirect_stdout(io.StringIO()):
                rc_live = ado.backfill_bmad_tags(
                    client,
                    [4000],
                    _make_args(bmad_store=bmad_dir, dry_run=False, json=False),
                )
            self.assertEqual(rc_live, 0)
            self.assertEqual(ado._read_ado_frontmatter(story_md.read_text(encoding="utf-8"))[:3], (9101, "https://dev.azure.com/Org/DemoProj/_workitems/edit/9101", 4000))
            self.assertEqual(ado._read_ado_frontmatter(plan_md.read_text(encoding="utf-8"))[:3], (9102, "https://dev.azure.com/Org/DemoProj/_workitems/edit/9102", 4000))
            self.assertEqual(ado._read_ado_frontmatter(backlog_plan.read_text(encoding="utf-8"))[:3], (9103, "https://dev.azure.com/Org/DemoProj/_workitems/edit/9103", 4000))

            # Second run reports unchanged.
            buf_re = io.StringIO()
            with redirect_stdout(buf_re):
                rc_re = ado.backfill_bmad_tags(client, [4000], _make_args(bmad_store=bmad_dir, json=True))
            self.assertEqual(rc_re, 0)
            self.assertEqual({b["status"] for b in json.loads(buf_re.getvalue())["backfilled"]}, {"unchanged"})

            # Ambiguous multi-ID match skips write and returns 1.
            ambig_md = bmad_dir / "plan-collide.md"
            ambig_md.write_text("# Collide\n", encoding="utf-8")
            client.add_existing_child(4000, 9104, {"System.Title": "C1", "System.Tags": "bmad-item-collide"})
            client.add_existing_child(4000, 9105, {"System.Title": "C2", "System.Tags": "bmad-item-collide"})
            buf_amb = io.StringIO()
            with redirect_stdout(buf_amb):
                rc_amb = ado.backfill_bmad_tags(client, [4000], _make_args(bmad_store=bmad_dir, json=True))
            self.assertEqual(rc_amb, 1)
            self.assertEqual(len(json.loads(buf_amb.getvalue())["ambiguous"]), 1)
            self.assertNotIn("ado_work_item_id", ambig_md.read_text(encoding="utf-8"))

            # CLI --backfill-bmad-tags without --parent-id exits 2.
            with redirect_stderr(io.StringIO()):
                rc_nop = ado.main(["--project-root", str(root), "--backfill-bmad-tags"])
            self.assertEqual(rc_nop, 2)

    def test_auth_resolution_and_ado_client_rest_boundary(self) -> None:
        # --auth entra fails closed when az is unavailable (never falls back to PAT).
        with mock.patch.dict(os.environ, {"AZDO_PAT": "secret-pat"}, clear=False):
            with mock.patch.object(ado, "read_az_token", return_value=(None, "not signed in")):
                with redirect_stderr(io.StringIO()):
                    self.assertIsNone(ado.resolve_auth(argparse.Namespace(auth="entra", pat_env="AZDO_PAT", credential_target="T")))
                # --auth auto falls back to AZDO_PAT with Basic :pat header.
                with redirect_stderr(io.StringIO()):
                    header, method = ado.resolve_auth(argparse.Namespace(auth="auto", pat_env="AZDO_PAT", credential_target="T"))
                self.assertEqual(method, "PAT")
                self.assertEqual(header, ado.basic_authorization("secret-pat"))

        # Credential Manager fallback when env var is unset.
        with mock.patch.dict(os.environ, {"AZDO_PAT": ""}, clear=False):
            with mock.patch.object(ado, "read_windows_credential", return_value="credman-pat"):
                header, method = ado.resolve_auth(argparse.Namespace(auth="pat", pat_env="AZDO_PAT", credential_target="Demo-AzureDevOps"))
                self.assertEqual((header, method), (ado.basic_authorization("credman-pat"), "PAT"))

        # AdoClient: HTTP 203 raises AdoError; HTTP 429 retries honoring Retry-After; PATCH sends json-patch+json & bypassRules.
        client = ado.AdoClient("https://dev.azure.com/Org", "Demo Proj", "Bearer tok", "Entra")

        class _FakeResp:
            def __init__(self, status: int, body: str) -> None:
                self.status = status
                self._body = body.encode("utf-8")

            def read(self) -> bytes:
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(203, "<html>Sign In</html>")):
            with self.assertRaises(ado.AdoError) as ctx203:
                client.get_work_item(123)
            self.assertIn("401/203", str(ctx203.exception))

        for error in (urllib.error.HTTPError("https://example.org", 504, "timeout", {}, io.BytesIO()),
                      urllib.error.URLError("connection lost")):
            with self.subTest(error=error), mock.patch("urllib.request.urlopen", side_effect=error) as send, \
                    mock.patch("time.sleep"), self.assertRaises(ado.AdoError):
                client.create_work_item("Task", [])
            self.assertEqual(send.call_count, 1)

        broken_body = mock.Mock()
        broken_body.read.side_effect = http.client.IncompleteRead(b"{")
        gateway = urllib.error.HTTPError("https://example.org", 504, "timeout", {}, broken_body)
        with mock.patch("urllib.request.urlopen", side_effect=gateway) as send:
            with self.assertRaisesRegex(ado.AdoError, "Check the parent"):
                client.create_work_item("Task", [])
            self.assertEqual(send.call_count, 1)

        truncated = _FakeResp(200, "")
        truncated.read = mock.Mock(side_effect=http.client.IncompleteRead(b"{"))
        for response in (truncated, _FakeResp(200, ""), _FakeResp(200, "{}"), _FakeResp(200, "{")):
            with self.subTest(response=response), mock.patch("urllib.request.urlopen", return_value=response) as send:
                with self.assertRaisesRegex(ado.AdoError, "Check the parent"):
                    client.create_work_item("Task", [])
                self.assertEqual(send.call_count, 1)

        seen_requests = []
        responses = [
            urllib.error.HTTPError("https://dev.azure.com/Org", 429, "Too Many", {"Retry-After": "0"}, io.BytesIO(b"rate")),
            _FakeResp(200, '{"id": 42, "fields": {}}'),
        ]

        def _fake_urlopen(req, timeout=60):
            seen_requests.append(req)
            nxt = responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen), mock.patch("time.sleep") as fake_sleep:
            res = client.create_work_item("User Story", [{"op": "add", "path": "/fields/System.Title", "value": "Hi"}], bypass_rules=True)
        self.assertEqual(res["id"], 42)
        fake_sleep.assert_called_once_with(0.0)
        self.assertEqual(seen_requests[-1].headers["Content-type"], "application/json-patch+json")
        self.assertIn("bypassRules=true", seen_requests[-1].full_url)
        self.assertIn("Demo%20Proj", seen_requests[-1].full_url)

    def test_bug_payload_markdown_safety_and_cli_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "docs" / "work"
            folder = store / "2026-12-13-fix-billing"
            # Explicit type: feature on a fix-* branch stays User Story; explicit type: bug uses ReproSteps.
            f_feat = _write_work_file(folder, "01-fix-helper.md", item_id="01", item_type="feature", title="Refactor helper")
            f_bug = _write_work_file(
                folder,
                "02-crash.md",
                item_id="02",
                item_type="bug",
                title="Fix null crash",
                request="Steps:\n```md\n## Fake Heading Inside Fence\n```\nAfter fence.\n**Estimate:** 4h\nEffort: low risk",
                dod="- [ ] Null input returns 400.",
                done_why="Added guard in parser.",
                verification="- Tests: 10/10 passed.",
            )
            ado.REPO_ROOT = root

            item_feat = ado.parse_work_file(f_feat, store=store)
            item_bug = ado.parse_work_file(f_bug, store=store)
            self.assertFalse(item_feat.is_bug)
            self.assertTrue(item_bug.is_bug)
            self.assertIn("After fence.", item_bug.request_md)
            self.assertEqual(item_bug.points_hint, "4h")

            client = FakeAdoClient()
            with redirect_stdout(io.StringIO()):
                ado.sync(client, [item_feat, item_bug], _make_args(store=store))
            self.assertEqual(client.items[5000]["fields"]["System.WorkItemType"], "User Story")
            self.assertIn("System.Description", client.items[5000]["fields"])
            bug_fields = client.items[5001]["fields"]
            self.assertEqual(bug_fields["System.WorkItemType"], "Bug")
            self.assertIn("Microsoft.VSTS.TCM.ReproSteps", bug_fields)
            self.assertNotIn("System.Description", bug_fields)
            self.assertIn("Verification &amp; Review", bug_fields["Microsoft.VSTS.Common.AcceptanceCriteria"])

            # Markdown link with backtick payload cannot break out of href attribute quotes.
            rendered = ado._render_inline('[x](https://example.com/`" onclick="alert(1)`)')
            self.assertNotIn('onclick="alert', rendered)
            self.assertIn("&quot;", rendered)

            # CLI guards: --offline without --dry-run -> 2; missing parent -> 2; duplicate ado_work_item_id -> 2.
            with redirect_stderr(io.StringIO()):
                self.assertEqual(ado.main(["--project-root", str(root), "--offline"]), 2)
                self.assertEqual(ado.main(["--project-root", str(root), "--branch", "fix-billing", "--dry-run", "--offline"]), 2)
            _write_work_file(folder, "03-dup1.md", item_id="03", title="D1", extra_fm="ado_work_item_id: 7777")
            _write_work_file(folder, "04-dup2.md", item_id="04", title="D2", extra_fm="ado_work_item_id: 7777")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(ado.main(["--project-root", str(root), "--branch", "fix-billing", "--parent-id", "4000", "--dry-run", "--offline"]), 2)


if __name__ == "__main__":
    unittest.main()
