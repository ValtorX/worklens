#!/usr/bin/env python3
"""Unit and integration tests for worklens installer, maintain.py, and bootstrapper (zero network calls)."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

INSTALLER_DIR = Path(__file__).resolve().parents[1]
WORKLENS_ROOT = INSTALLER_DIR.parent
if str(INSTALLER_DIR) not in sys.path:
    sys.path.insert(0, str(INSTALLER_DIR))

import install as wl_install  # noqa: E402
import maintain as wl_maintain  # noqa: E402

CURRENT_VERSION = wl_install.manifest_version(wl_install.load_manifest(WORKLENS_ROOT))


def _git_init(repo: Path, branch: str = "main") -> None:
    env = wl_install._clean_git_env()
    subprocess.run(["git", "-C", str(repo), "init", "-b", branch], env=env, check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test User"], env=env, check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], env=env, check=True, capture_output=True)


def _git_commit_all(repo: Path, msg: str) -> None:
    env = wl_install._clean_git_env()
    subprocess.run(["git", "-C", str(repo), "add", "-A"], env=env, check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", msg], env=env, check=True, capture_output=True)


class WorklensInstallerTests(unittest.TestCase):
    def _env(self, tmp: Path) -> dict[str, str]:
        return {
            "WORKLENS_CACHE_ROOT": str(tmp / ".worklens"),
            "WORKLENS_BIN_DIR": str(tmp / ".local-bin"),
            "WORKLENS_SKIP_USER_PATH": "1",
        }

    def test_committed_install_preserves_unmanaged_skills_and_zero_state_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            proj = tmp / "proj"
            proj.mkdir()
            _git_init(proj)

            # Pre-existing AGENTS.md with BOM + CRLF + user prose, unmanaged skill, and docs/work record.
            (proj / "AGENTS.md").write_bytes(b"\xef\xbb\xbf# My Project\r\n\r\nKeep this rule.\r\n")
            unmanaged = proj / ".agents" / "skills" / "my-project-skill"
            unmanaged.mkdir(parents=True)
            (unmanaged / "SKILL.md").write_text("# Custom\n", encoding="utf-8")
            work_doc = proj / "docs" / "work" / "2026-12-13-feat-x" / "01-item.md"
            work_doc.parent.mkdir(parents=True)
            work_doc.write_text("# Existing record\n", encoding="utf-8")

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(proj)]
                    )
            self.assertEqual(rc, 0)

            # All 4 managed skills installed, unmanaged skill & docs/work untouched, zero state file or .claude/.
            for skill in ("work-plan", "work-build", "work-review", "azure-devops-sync"):
                self.assertTrue((proj / ".agents" / "skills" / skill / "SKILL.md").is_file(), msg=skill)
            batch_refs = Path("work-build/references")
            installed = proj / ".agents" / "skills" / batch_refs
            self.assertIn("](parallel-slices.md)", (installed / "batch-mode.md").read_text(encoding="utf-8"))
            self.assertEqual(
                (installed / "parallel-slices.md").read_text(encoding="utf-8"),
                (WORKLENS_ROOT / "skills" / batch_refs / "parallel-slices.md").read_text(encoding="utf-8"),
            )
            self.assertFalse((proj / ".agents" / "skills" / "work-migrate-bmad").exists())
            self.assertTrue((unmanaged / "SKILL.md").is_file())
            self.assertTrue(work_doc.is_file())
            self.assertFalse((proj / ".agents" / ".worklens-state.json").exists())
            self.assertFalse((proj / ".claude").exists())

            # AGENTS.md preserves BOM, CRLF, user prose, and stamps versioned marker.
            raw_agents = (proj / "AGENTS.md").read_bytes()
            self.assertTrue(raw_agents.startswith(b"\xef\xbb\xbf"))
            text_agents = raw_agents[3:].decode("utf-8")
            self.assertIn("\r\n", text_agents)
            self.assertNotIn("\n", text_agents.replace("\r\n", ""))
            self.assertIn("Keep this rule.", text_agents)
            self.assertIn(f"<!-- worklens:start v{CURRENT_VERSION} -->", text_agents)
            self.assertIn("<!-- worklens:end -->", text_agents)

            # Machine-local registry updated outside repo.
            reg = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual(reg["projects"][str(proj.resolve())]["mode"], "committed")

    def test_local_install_rules_agents_and_none_and_tracked_agents_never_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            proj = tmp / "proj"
            proj.mkdir()
            _git_init(proj)

            # Untracked AGENTS.md in local mode gets excluded alongside managed skills (never .claude).
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(proj)]
                    )
            self.assertEqual(rc, 0)
            exclude_text = (proj / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertIn("/.agents/skills/work-build/", exclude_text)
            self.assertIn("/AGENTS.md", exclude_text)
            self.assertNotIn(".claude", exclude_text)

            # Tracked AGENTS.md in local mode with --local-rules agents is NEVER excluded.
            proj2 = tmp / "proj-tracked"
            proj2.mkdir()
            _git_init(proj2)
            (proj2 / "AGENTS.md").write_text("# Tracked Rules\n", encoding="utf-8")
            _git_commit_all(proj2, "init")
            tracked = proj2 / "AGENTS.md"
            wl_install.upsert_agents_block(tracked, "Original", CURRENT_VERSION)
            before = tracked.read_bytes()
            with mock.patch.dict(os.environ, self._env(tmp)), mock.patch("sys.stdin.isatty", return_value=True), \
                    mock.patch("builtins.input", return_value="n"), redirect_stderr(io.StringIO()):
                self.assertEqual(wl_install.main(["--mode", "local", "--no-shim", str(proj2)]), 2)
            self.assertFalse((proj2 / ".agents").exists())
            self.assertEqual(tracked.read_bytes(), before)
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc2 = wl_install.main(
                        [
                            "--template-root",
                            str(WORKLENS_ROOT),
                            "--mode",
                            "local",
                            "--local-rules",
                            "agents",
                            "--non-interactive",
                            "--no-shim",
                            str(proj2),
                        ]
                    )
            self.assertEqual(rc2, 0)
            exclude2 = (proj2 / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertNotIn("/AGENTS.md", exclude2)
            self.assertIn(f"<!-- worklens:start v{CURRENT_VERSION} -->", (proj2 / "AGENTS.md").read_text(encoding="utf-8"))

            # Switching to --local-rules none removes the managed block while preserving tracked user prose.
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc3 = wl_install.main(
                        [
                            "--template-root",
                            str(WORKLENS_ROOT),
                            "--mode",
                            "local",
                            "--local-rules",
                            "none",
                            "--non-interactive",
                            "--no-shim",
                            str(proj2),
                        ]
                    )
            self.assertEqual(rc3, 0)
            agents_after = (proj2 / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# Tracked Rules", agents_after)
            self.assertNotIn("worklens:start", agents_after)

            # Non-git directory rejects --mode local with exit 2.
            nongit = tmp / "nongit"
            nongit.mkdir()
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    rc_ng = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(nongit)]
                    )
            self.assertEqual(rc_ng, 2)

            # Switching local -> committed removes # >>> worklens from .git/info/exclude and clears local_rules.
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc_sw = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(proj)]
                    )
            self.assertEqual(rc_sw, 0)
            self.assertNotIn("worklens", (proj / ".git" / "info" / "exclude").read_text(encoding="utf-8"))
            reg_sw = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
            self.assertNotIn("local_rules", reg_sw["projects"][str(proj.resolve())])

            # Monorepo sibling subdirectories maintain independent .git/info/exclude blocks.
            mono = tmp / "mono"
            sub_a = mono / "packages" / "a"
            sub_b = mono / "packages" / "b"
            sub_a.mkdir(parents=True)
            sub_b.mkdir(parents=True)
            _git_init(mono)
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(sub_a)]),
                        0,
                    )
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(sub_b)]),
                        0,
                    )
            mono_ex = (mono / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertIn("/packages/a/.agents/skills/work-build/", mono_ex)
            self.assertIn("/packages/b/.agents/skills/work-build/", mono_ex)
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(sub_a)]),
                        0,
                    )
            mono_ex_after = (mono / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertNotIn("/packages/a/", mono_ex_after)
            self.assertIn("/packages/b/.agents/skills/work-build/", mono_ex_after)

            # Project path with gitignore metacharacters (e.g. packages/a[1]) escapes brackets so git check-ignore matches only a[1].
            sub_brk = mono / "packages" / "a[1]"
            sub_brk.mkdir(parents=True)
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(sub_brk)]),
                        0,
                    )
            mono_ex_brk = (mono / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertIn("/packages/a\\[1\\]/.agents/skills/work-build/", mono_ex_brk)
            ci_match = wl_install.run_git(mono, "check-ignore", "packages/a[1]/.agents/skills/work-build/SKILL.md")
            ci_other = wl_install.run_git(mono, "check-ignore", "packages/a1/.agents/skills/work-build/SKILL.md")
            self.assertIsNotNone(ci_match)
            self.assertEqual(ci_match.returncode, 0)
            self.assertIsNotNone(ci_other)
            self.assertNotEqual(ci_other.returncode, 0)

            # Overlapping worklens exclude blocks fail closed with exit 2 without rewriting .git/info/exclude.
            overlap_ex = (
                "# >>> worklens [packages/a] (managed; do not edit manually)\n"
                "/packages/a/.agents/skills/work-build/\n"
                "# >>> worklens [packages/b] (managed; do not edit manually)\n"
                "/packages/b/.agents/skills/work-build/\n"
                "# <<< worklens [packages/b]\n"
                "# <<< worklens [packages/a]\n"
            )
            (mono / ".git" / "info" / "exclude").write_text(overlap_ex, encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(sub_a)]),
                        2,
                    )
            self.assertEqual((mono / ".git" / "info" / "exclude").read_text(encoding="utf-8"), overlap_ex)

            # Inherited GIT_DIR / GIT_WORK_TREE pointing to repo A must NOT hijack local install on repo B.
            repo_a = tmp / "repo-a"
            repo_b = tmp / "repo-b"
            repo_a.mkdir()
            repo_b.mkdir()
            _git_init(repo_a)
            _git_init(repo_b)
            hook_env = {**self._env(tmp), "GIT_DIR": str(repo_a / ".git"), "GIT_WORK_TREE": str(repo_a)}
            with mock.patch.dict(os.environ, hook_env, clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(repo_b)]),
                        0,
                    )
            self.assertIn("/.agents/skills/work-build/", (repo_b / ".git" / "info" / "exclude").read_text(encoding="utf-8"))
            self.assertNotIn("worklens", (repo_a / ".git" / "info" / "exclude").read_text(encoding="utf-8"))

    def test_fresh_clone_mode_inference_and_retired_skills_and_downgrade_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            proj = tmp / "cloned"
            proj.mkdir()
            _git_init(proj)

            # Simulate a fresh clone with tracked committed skills and an empty local registry,
            # using a template copy whose default_mode = "local" so inference is genuinely tested.
            tpl_local_def = tmp / "tpl-local-default"
            shutil.copytree(WORKLENS_ROOT, tpl_local_def, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            (tpl_local_def / "manifest.toml").write_text(
                (tpl_local_def / "manifest.toml").read_text(encoding="utf-8").replace('default_mode = "committed"', 'default_mode = "local"'),
                encoding="utf-8",
            )
            tracked_skill = proj / ".agents" / "skills" / "work-build"
            tracked_skill.mkdir(parents=True)
            (tracked_skill / "SKILL.md").write_text("# Old\n", encoding="utf-8")
            _git_commit_all(proj, "committed worklens")

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc = wl_install.main(["--template-root", str(tpl_local_def), "--non-interactive", "--no-shim", str(proj)])
            self.assertEqual(rc, 0)
            reg = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual(reg["projects"][str(proj.resolve())]["mode"], "committed")

            # Existing local-mode repo infers "local" from .git/info/exclude even after registry.json is deleted.
            local_proj = tmp / "local-infer"
            local_proj.mkdir()
            _git_init(local_proj)
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(local_proj)]),
                        0,
                    )
                (tmp / ".worklens" / "registry.json").unlink()
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(local_proj)]),
                        0,
                    )
            reg_l = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual(reg_l["projects"][str(local_proj.resolve())]["mode"], "local")

            # Retired skill cleanup without any state file.
            tpl_copy = tmp / "tpl"
            shutil.copytree(WORKLENS_ROOT, tpl_copy, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            manifest_path = tpl_copy / "manifest.toml"
            manifest_path.write_text(
                manifest_path.read_text(encoding="utf-8").replace("retired_skills = []", 'retired_skills = ["work-legacy"]'),
                encoding="utf-8",
            )
            legacy_dir = proj / ".agents" / "skills" / "work-legacy"
            legacy_dir.mkdir(parents=True)
            (legacy_dir / "SKILL.md").write_text("# Old\n", encoding="utf-8")
            unmanaged = proj / ".agents" / "skills" / "keep-me"
            unmanaged.mkdir(parents=True)
            (unmanaged / "SKILL.md").write_text("# Keep\n", encoding="utf-8")

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc_ret = wl_install.main(["--template-root", str(tpl_copy), "--non-interactive", "--no-shim", str(proj)])
            self.assertEqual(rc_ret, 0)
            self.assertFalse(legacy_dir.exists())
            self.assertTrue((unmanaged / "SKILL.md").is_file())

            # Version downgrade refusal (including prerelease and SemVer multi-digit) & --force override.
            self.assertEqual(wl_install.compare_versions("0.10.0", "0.2.0"), 1)
            self.assertEqual(wl_install.compare_versions("0.2.0-rc.1", "0.2.0"), -1)
            agents = proj / "AGENTS.md"
            agents.write_text(
                agents.read_text(encoding="utf-8").replace(f"v{CURRENT_VERSION}", "v9.9.9"),
                encoding="utf-8",
            )
            err = io.StringIO()
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(err):
                    rc_down = wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(proj)])
            self.assertEqual(rc_down, 2)
            self.assertIn("Refusing to downgrade", err.getvalue())
            self.assertIn("v9.9.9", agents.read_text(encoding="utf-8"))

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc_force = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--force", "--non-interactive", "--no-shim", str(proj)]
                    )
            self.assertEqual(rc_force, 0)
            self.assertIn(f"v{CURRENT_VERSION}", agents.read_text(encoding="utf-8"))

            # Orphaned or duplicate worklens:start marker returns exit 2 without swallowing user prose.
            orphan = tmp / "orphan-agents"
            orphan.mkdir()
            (orphan / "AGENTS.md").write_text(
                f"# Broken\n<!-- worklens:start v{CURRENT_VERSION} -->\nNo end marker\n", encoding="utf-8"
            )
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(orphan)]),
                        2,
                    )

            dup = tmp / "dup-agents"
            dup.mkdir()
            dup_content = (
                f"<!-- worklens:start v{CURRENT_VERSION} -->\n"
                "User prose that must NOT be swallowed.\n"
                f"<!-- worklens:start v{CURRENT_VERSION} -->\nOld block\n<!-- worklens:end -->\n"
            )
            (dup / "AGENTS.md").write_text(dup_content, encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(dup)]),
                        2,
                    )
            self.assertEqual((dup / "AGENTS.md").read_text(encoding="utf-8"), dup_content)

    def test_bmad_auto_detection_verified_external_backup_and_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            proj = tmp / "legacy-bmad"
            proj.mkdir()
            _git_init(proj)

            # Populate full BMad runtime + custom overrides + nested _bmad-output/.git + unmanaged skill.
            (proj / "_bmad" / "custom" / "project").mkdir(parents=True)
            (proj / "_bmad" / "custom" / "policies").mkdir(parents=True)
            (proj / "_bmad" / "custom" / "config.toml").write_text('active_initiative = "init-1"\n', encoding="utf-8")
            (proj / "_bmad" / "custom" / "me.user.toml").write_text('user = "personal"\n', encoding="utf-8")
            (proj / "_bmad" / "custom" / "project" / "bmad-build.toml").write_text('rule = "keep-me"\n', encoding="utf-8")
            (proj / "_bmad" / "custom" / "policies" / "dotnet.md").write_text("# Dotnet Policy\n", encoding="utf-8")
            (proj / ".agents" / "skills" / "bmad-build").mkdir(parents=True)
            (proj / ".agents" / "skills" / "bmad-build" / "SKILL.md").write_text("# BMad\n", encoding="utf-8")
            (proj / ".agents" / "skills" / "bmod-method").mkdir(parents=True)
            (proj / ".agents" / "skills" / "bmod-method" / "SKILL.md").write_text("# BMod\n", encoding="utf-8")
            (proj / ".agents" / "skills" / "custom-team-skill").mkdir(parents=True)
            (proj / ".agents" / "skills" / "custom-team-skill" / "SKILL.md").write_text("# Team\n", encoding="utf-8")
            (proj / ".github" / "instructions").mkdir(parents=True)
            (proj / ".github" / "instructions" / "bmad-template.instructions.md").write_text("legacy\n", encoding="utf-8")
            (proj / ".git" / "info" / "exclude").write_text(
                "# >>> bmad-template (managed; do not edit manually)\n/_bmad/\n/.claude\n# <<< bmad-template\n",
                encoding="utf-8",
            )
            (proj / "AGENTS.md").write_text(
                "# Repo\n\n<!-- bmad:context -->\nImportant architecture facts.\n<!-- /bmad:context -->\n\n"
                "<!-- bmad-template:start -->\nOld BMad rules\n<!-- bmad-template:end -->\n",
                encoding="utf-8",
            )
            bmad_out = proj / "_bmad-output"
            bmad_out.mkdir()
            _git_init(bmad_out)
            (bmad_out / "epic-1.md").write_text("# Historical Epic\n", encoding="utf-8")
            _git_commit_all(bmad_out, "nested bmad history")

            # Non-interactive WITHOUT --from-bmad detects BMad and does NOT destroy _bmad/.
            out_safe = io.StringIO()
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(out_safe):
                    rc_safe = wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(proj)])
            self.assertEqual(rc_safe, 0)
            self.assertIn("--from-bmad", out_safe.getvalue())
            self.assertTrue((proj / "_bmad" / "custom" / "config.toml").is_file())
            self.assertTrue((proj / ".agents" / "skills" / "bmad-build").is_dir())

            # Real SHA-256 verification failure: corrupt 1 byte (same size) inside copied backup; _bmad/ must NOT be deleted.
            real_copytree = shutil.copytree

            def _corrupting_copytree(src, dst, *a, **kw):
                res = real_copytree(src, dst, *a, **kw)
                cfg = Path(dst) / "config.toml"
                if cfg.is_file():
                    data = bytearray(cfg.read_bytes())
                    data[0] ^= 0x01
                    cfg.write_bytes(bytes(data))
                return res

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with mock.patch.object(shutil, "copytree", side_effect=_corrupting_copytree):
                    err_sha = io.StringIO()
                    with redirect_stderr(err_sha):
                        rc_fail = wl_install.main(
                            ["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(proj)]
                        )
            self.assertEqual(rc_fail, 1)
            self.assertIn("SHA-256 mismatch", err_sha.getvalue())
            self.assertTrue((proj / "_bmad" / "custom" / "config.toml").is_file())

            # Reject backup directory resolving inside the target repository (e.g. WORKLENS_CACHE_ROOT inside _bmad/).
            inside_env = {**self._env(tmp), "WORKLENS_CACHE_ROOT": str(proj / "_bmad" / "cache")}
            with mock.patch.dict(os.environ, inside_env, clear=False):
                err_in = io.StringIO()
                with redirect_stderr(err_in):
                    rc_in = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(proj)]
                    )
            self.assertEqual(rc_in, 2)
            self.assertIn("inside target repository", err_in.getvalue())
            self.assertTrue((proj / "_bmad" / "custom" / "config.toml").is_file())

            # Full migration WITH --from-bmad succeeds cleanly (also test local-mode exclude of work-migrate-bmad).
            out_mig = io.StringIO()
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(out_mig):
                    rc_mig = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--from-bmad", "--non-interactive", "--no-shim", str(proj)]
                    )
            self.assertEqual(rc_mig, 0)
            self.assertEqual(out_mig.getvalue().count("Installed conditional helper"), 1)

            # Verify external backup holds ALL of _bmad/custom/ AND prefix-matched removed-skills with exact matching content.
            reg = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
            backup_path = Path(reg["projects"][str(proj.resolve())]["last_bmad_backup"])
            self.assertEqual((backup_path / "custom" / "config.toml").read_text(encoding="utf-8"), 'active_initiative = "init-1"\n')
            self.assertEqual((backup_path / "custom" / "me.user.toml").read_text(encoding="utf-8"), 'user = "personal"\n')
            self.assertEqual((backup_path / "custom" / "project" / "bmad-build.toml").read_text(encoding="utf-8"), 'rule = "keep-me"\n')
            self.assertEqual((backup_path / "custom" / "policies" / "dotnet.md").read_text(encoding="utf-8"), "# Dotnet Policy\n")
            self.assertEqual((backup_path / "removed-skills" / "bmad-build" / "SKILL.md").read_text(encoding="utf-8"), "# BMad\n")
            self.assertEqual((backup_path / "removed-skills" / "bmod-method" / "SKILL.md").read_text(encoding="utf-8"), "# BMod\n")

            # Verify BMad runtime removed, unmanaged skill preserved, _bmad-output/.git untouched.
            self.assertFalse((proj / "_bmad").exists())
            self.assertFalse((proj / ".agents" / "skills" / "bmad-build").exists())
            self.assertFalse((proj / ".agents" / "skills" / "bmod-method").exists())
            self.assertTrue((proj / ".agents" / "skills" / "custom-team-skill" / "SKILL.md").is_file())
            self.assertTrue((proj / ".agents" / "skills" / "work-migrate-bmad" / "SKILL.md").is_file())
            self.assertFalse((proj / ".github" / "instructions" / "bmad-template.instructions.md").exists())
            self.assertTrue((bmad_out / ".git").exists())
            self.assertTrue((bmad_out / "epic-1.md").is_file())

            # AGENTS.md unwrapped <!-- bmad:context --> preserving prose and replaced bmad-template block.
            agents_text = (proj / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("Important architecture facts.", agents_text)
            self.assertNotIn("bmad:context", agents_text)
            self.assertNotIn("bmad-template:start", agents_text)
            self.assertIn(f"<!-- worklens:start v{CURRENT_VERSION} -->", agents_text)

            # .git/info/exclude cleaned of bmad-template block, excludes work-migrate-bmad in local mode, and never re-adds .claude.
            ex_text = (proj / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertNotIn("bmad-template", ex_text)
            self.assertIn("/.agents/skills/work-migrate-bmad/", ex_text)
            self.assertNotIn(".claude", ex_text)

            # Repo with ONLY <!-- bmad:context --> in AGENTS.md is detected and unwrapped on --from-bmad.
            ctx_only = tmp / "ctx-only"
            ctx_only.mkdir()
            _git_init(ctx_only)
            (ctx_only / "AGENTS.md").write_text("<!-- bmad:context -->\nKeep context.\n<!-- /bmad:context -->\n", encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(ctx_only)]),
                        0,
                    )
            ctx_text = (ctx_only / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("Keep context.", ctx_text)
            self.assertNotIn("bmad:context", ctx_text)
            # Re-running --from-bmad on an already-migrated repo with neither _bmad-output/ nor custom backup does not install helper.
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(ctx_only)]),
                        0,
                    )
            self.assertFalse((ctx_only / ".agents" / "skills" / "work-migrate-bmad").exists())

            # Fresh clone with ONLY _bmad-output/ (no _bmad/, no registry last_bmad_backup) installs helper on --from-bmad.
            out_only = tmp / "bmad-output-only"
            out_only.mkdir()
            _git_init(out_only)
            (out_only / "_bmad-output").mkdir()
            (out_only / "_bmad-output" / "deferred-work.md").write_text("# Deferred\n", encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(out_only)]),
                        0,
                    )
            self.assertTrue((out_only / ".agents" / "skills" / "work-migrate-bmad" / "SKILL.md").is_file())

            # Conflicting --from-bmad and --no-migrate-bmad returns exit 2.
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--no-migrate-bmad", str(ctx_only)]),
                        2,
                    )

            # Repo with BMad skill only (no _bmad-output/ and no _bmad/custom/) does NOT install work-migrate-bmad.
            bare_bmad = tmp / "bare-bmad"
            bare_bmad.mkdir()
            _git_init(bare_bmad)
            (bare_bmad / ".agents" / "skills" / "bmad-build").mkdir(parents=True)
            (bare_bmad / ".agents" / "skills" / "bmad-build" / "SKILL.md").write_text("# Old\n", encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    rc_bare = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(bare_bmad)]
                    )
            self.assertEqual(rc_bare, 0)
            self.assertFalse((bare_bmad / ".agents" / "skills" / "work-migrate-bmad").exists())

            # State-tracked BMad migration preserves project-owned bmad-* skills across doctor and --from-bmad retries,
            # and retains the custom backup pointer in last_bmad_backup.
            stated = tmp / "stated-bmad"
            stated.mkdir()
            _git_init(stated)
            (stated / "_bmad" / "custom").mkdir(parents=True)
            (stated / "_bmad" / "custom" / "config.toml").write_text('active_initiative = "x"\n', encoding="utf-8")
            (stated / "_bmad" / ".bmad-template-state.json").write_text(
                json.dumps({"managed_skills": ["bmad-build", "legacy-build"]}), encoding="utf-8"
            )
            legacy = stated / ".agents" / "skills" / "legacy-build"
            legacy.mkdir(parents=True)
            remove = wl_install._remove_path_safe

            def locked(path):
                # The runner's TEMP may use a short Windows alias for the resolved target.
                if path.samefile(legacy):
                    raise PermissionError("locked skill")
                remove(path)

            with mock.patch.dict(os.environ, self._env(tmp)), mock.patch.object(wl_install, "_remove_path_safe", locked), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as lock_error:
                self.assertEqual(wl_install.main(["--from-bmad", "--non-interactive", "--no-shim", str(stated)]), 1)
            self.assertIn("locked skill", lock_error.getvalue())
            self.assertTrue((stated / "_bmad" / ".bmad-template-state.json").is_file())
            (stated / ".agents" / "skills" / "bmad-build").mkdir(parents=True)
            (stated / ".agents" / "skills" / "bmad-build" / "SKILL.md").write_text("# Managed\n", encoding="utf-8")
            (stated / ".agents" / "skills" / "bmad-project-helper").mkdir(parents=True)
            (stated / ".agents" / "skills" / "bmad-project-helper" / "SKILL.md").write_text("# Project Owned\n", encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(stated)]),
                        0,
                    )
                self.assertFalse(legacy.exists())
                self.assertFalse((stated / ".agents" / "skills" / "bmad-build").exists())
                self.assertTrue((stated / ".agents" / "skills" / "bmad-project-helper" / "SKILL.md").is_file())
                reg_st1 = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
                orig_custom_backup = reg_st1["projects"][str(stated.resolve())]["last_bmad_backup"]
                self.assertTrue((Path(orig_custom_backup) / "custom" / "config.toml").is_file())

                # doctor passes (exit 0) and a --from-bmad retry keeps bmad-project-helper AND orig_custom_backup.
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(stated)]), 0)
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(stated)]),
                        0,
                    )
                self.assertTrue((stated / ".agents" / "skills" / "bmad-project-helper" / "SKILL.md").is_file())
                reg_st2 = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
                self.assertEqual(reg_st2["projects"][str(stated.resolve())]["last_bmad_backup"], orig_custom_backup)

            # Corrupt/truncated or non-UTF-8 _bmad/.bmad-template-state.json stops migration with exit 2 before deleting anything.
            bad_state = tmp / "bad-state-bmad"
            bad_state.mkdir()
            _git_init(bad_state)
            (bad_state / "_bmad" / "custom").mkdir(parents=True)
            (bad_state / "_bmad" / "custom" / "config.toml").write_text('x = 1\n', encoding="utf-8")
            (bad_state / "_bmad" / ".bmad-template-state.json").write_text('{"managed_skills": [', encoding="utf-8")
            (bad_state / ".agents" / "skills" / "bmad-project-helper").mkdir(parents=True)
            (bad_state / ".agents" / "skills" / "bmad-project-helper" / "SKILL.md").write_text("# Keep\n", encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(bad_state)]),
                        2,
                    )
                (bad_state / "_bmad" / ".bmad-template-state.json").write_bytes(b"\xff\xfe\x00invalid-utf8")
                err_utf8 = io.StringIO()
                with redirect_stderr(err_utf8):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(bad_state)]),
                        2,
                    )
            self.assertIn(".bmad-template-state.json", err_utf8.getvalue())
            self.assertIn("repair or remove it", err_utf8.getvalue())
            self.assertTrue((bad_state / "_bmad" / "custom" / "config.toml").is_file())
            self.assertTrue((bad_state / ".agents" / "skills" / "bmad-project-helper" / "SKILL.md").is_file())

            # Malformed bmad-template marker in AGENTS.md fails preflight with exit 2 BEFORE deleting _bmad/ or skills.
            bad_markers = tmp / "bad-bmad-markers"
            bad_markers.mkdir()
            _git_init(bad_markers)
            (bad_markers / "_bmad" / "custom").mkdir(parents=True)
            (bad_markers / "_bmad" / "custom" / "config.toml").write_text('x = 1\n', encoding="utf-8")
            (bad_markers / ".agents" / "skills" / "bmad-build").mkdir(parents=True)
            (bad_markers / ".agents" / "skills" / "bmad-build" / "SKILL.md").write_text("# BMad\n", encoding="utf-8")
            (bad_markers / "AGENTS.md").write_text("<!-- bmad-template:start -->\nUnclosed\n", encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(bad_markers)]),
                        2,
                    )
            self.assertTrue((bad_markers / "_bmad" / "custom" / "config.toml").is_file())
            self.assertTrue((bad_markers / ".agents" / "skills" / "bmad-build" / "SKILL.md").is_file())

            # Pre-existing quarantine directory is preserved (never deleted); checkpoint write failure rolls back _bmad/.
            q_repo = tmp / "quarantine-repo"
            q_repo.mkdir()
            _git_init(q_repo)
            prior_q = q_repo / f"._bmad.migrating-{os.getpid()}"
            prior_q.mkdir()
            (prior_q / "survive.txt").write_text("keep prior quarantine", encoding="utf-8")
            (q_repo / "_bmad" / "custom").mkdir(parents=True)
            (q_repo / "_bmad" / "custom" / "config.toml").write_text('x = 1\n', encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with mock.patch.object(wl_install, "record_migration_checkpoint", side_effect=OSError("disk full")):
                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        self.assertEqual(
                            wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(q_repo)]),
                            1,
                        )
            self.assertTrue((prior_q / "survive.txt").is_file())
            self.assertTrue((q_repo / "_bmad" / "custom" / "config.toml").is_file())

            # If _bmad/ reappears before rollback runs, stderr reports the retained quarantine path.
            q_reappear = tmp / "quarantine-reappear"
            q_reappear.mkdir()
            _git_init(q_reappear)
            (q_reappear / "_bmad" / "custom").mkdir(parents=True)
            (q_reappear / "_bmad" / "custom" / "config.toml").write_text('x = 2\n', encoding="utf-8")

            def _recreate_bmad_and_fail(*_a, **_kw):
                (q_reappear / "_bmad").mkdir(exist_ok=True)
                raise OSError("checkpoint failed after _bmad reappeared")

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with mock.patch.object(wl_install, "record_migration_checkpoint", side_effect=_recreate_bmad_and_fail):
                    err_q = io.StringIO()
                    with redirect_stdout(io.StringIO()), redirect_stderr(err_q):
                        self.assertEqual(
                            wl_install.main(["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(q_reappear)]),
                            1,
                        )
            self.assertIn("original runtime remains at", err_q.getvalue())
            retained_qs = list(q_reappear.glob("._bmad.migrating-*"))
            self.assertEqual(len(retained_qs), 1)
            self.assertTrue((retained_qs[0] / "custom" / "config.toml").is_file())

            # Missing migration helper source fails initial migration before deleting _bmad/, and keeps resumed install pending.
            tpl_no_helper = tmp / "tpl-no-helper"
            shutil.copytree(WORKLENS_ROOT, tpl_no_helper, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            shutil.rmtree(tpl_no_helper / "migration")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(tpl_no_helper), "--from-bmad", "--non-interactive", "--no-shim", str(q_repo)]),
                        2,
                    )
            self.assertTrue((q_repo / "_bmad" / "custom" / "config.toml").is_file())

            # Recoverable helper checkpoint: failure after _bmad/ removal leaves pending_bmad_helper + last_bmad_backup;
            # missing helper source on resume fails & keeps pending; valid template resumes cleanly.
            resumable = tmp / "resumable-bmad"
            resumable.mkdir()
            _git_init(resumable)
            (resumable / "_bmad" / "custom").mkdir(parents=True)
            (resumable / "_bmad" / "custom" / "config.toml").write_text('active_initiative = "r"\n', encoding="utf-8")
            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                with mock.patch.object(wl_install, "_install_migration_helper", side_effect=RuntimeError("simulated helper copy failure")):
                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        rc_mid = wl_install.main(
                            ["--template-root", str(WORKLENS_ROOT), "--from-bmad", "--non-interactive", "--no-shim", str(resumable)]
                        )
                self.assertEqual(rc_mid, 1)
                self.assertFalse((resumable / "_bmad").exists())
                reg_mid = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
                entry_mid = reg_mid["projects"][str(resumable.resolve())]
                self.assertTrue(entry_mid["pending_bmad_helper"])
                self.assertTrue(Path(entry_mid["last_bmad_backup"]).is_dir())
                saved_backup = entry_mid["last_bmad_backup"]

                # Resume with missing helper source fails and keeps pending_bmad_helper=True.
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    rc_missing_res = wl_install.main(
                        ["--template-root", str(tpl_no_helper), "--non-interactive", "--no-shim", str(resumable)]
                    )
                self.assertEqual(rc_missing_res, 2)
                reg_still = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
                self.assertTrue(reg_still["projects"][str(resumable.resolve())]["pending_bmad_helper"])

                # Re-running with valid template installs the pending helper and preserves last_bmad_backup.
                with redirect_stdout(io.StringIO()):
                    rc_res = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(resumable)]
                    )
                self.assertEqual(rc_res, 0)
                self.assertTrue((resumable / ".agents" / "skills" / "work-migrate-bmad" / "SKILL.md").is_file())
                reg_after = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
                entry_after = reg_after["projects"][str(resumable.resolve())]
                self.assertNotIn("pending_bmad_helper", entry_after)
                self.assertEqual(entry_after["last_bmad_backup"], saved_backup)

                # Already-migrated project refreshes work-migrate-bmad on normal sync while its folder exists,
                # does NOT reinstall it on normal sync once deleted, and DOES reinstall on explicit --from-bmad.
                tpl_updated = tmp / "tpl-updated-helper"
                shutil.copytree(WORKLENS_ROOT, tpl_updated, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
                updated_helper_md = tpl_updated / "migration" / "work-migrate-bmad" / "SKILL.md"
                updated_helper_md.write_text(
                    updated_helper_md.read_text(encoding="utf-8") + "\n<!-- refreshed-marker -->\n",
                    encoding="utf-8",
                )
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(tpl_updated), "--non-interactive", "--no-shim", str(resumable)]),
                        0,
                    )
                self.assertIn(
                    "<!-- refreshed-marker -->",
                    (resumable / ".agents" / "skills" / "work-migrate-bmad" / "SKILL.md").read_text(encoding="utf-8"),
                )
                shutil.rmtree(resumable / ".agents" / "skills" / "work-migrate-bmad")
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(tpl_updated), "--non-interactive", "--no-shim", str(resumable)]),
                        0,
                    )
                self.assertFalse((resumable / ".agents" / "skills" / "work-migrate-bmad").exists())
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(tpl_updated), "--from-bmad", "--non-interactive", "--no-shim", str(resumable)]),
                        0,
                    )
                self.assertIn(
                    "<!-- refreshed-marker -->",
                    (resumable / ".agents" / "skills" / "work-migrate-bmad" / "SKILL.md").read_text(encoding="utf-8"),
                )
                # Residual BMad markers + live custom backup still reinstalls helper on --from-bmad after cleanup.
                shutil.rmtree(resumable / ".agents" / "skills" / "work-migrate-bmad")
                (resumable / "AGENTS.md").write_text(
                    (resumable / "AGENTS.md").read_text(encoding="utf-8") + "\n<!-- bmad:context -->\nExtra.\n<!-- /bmad:context -->\n",
                    encoding="utf-8",
                )
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(tpl_updated), "--from-bmad", "--non-interactive", "--no-shim", str(resumable)]),
                        0,
                    )
                self.assertIn(
                    "<!-- refreshed-marker -->",
                    (resumable / ".agents" / "skills" / "work-migrate-bmad" / "SKILL.md").read_text(encoding="utf-8"),
                )
                # If the external backup directory was deleted and no _bmad-output/ exists, --from-bmad does not reinstall helper.
                shutil.rmtree(resumable / ".agents" / "skills" / "work-migrate-bmad")
                shutil.rmtree(Path(saved_backup))
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(tpl_updated), "--from-bmad", "--non-interactive", "--no-shim", str(resumable)]),
                        0,
                    )
                self.assertFalse((resumable / ".agents" / "skills" / "work-migrate-bmad").exists())

    def test_post_pull_bmad_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ, self._env(Path(root))):
            source, clone = Path(root) / "source", Path(root) / "clone"
            source.mkdir()
            _git_init(source)

            def write(path, data="cache"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data, encoding="utf-8")

            def run(*args, expected=0):
                with redirect_stdout(io.StringIO()) as log:
                    rc = wl_install.main(["--template-root", str(WORKLENS_ROOT), "--no-shim", *args, str(clone)])
                self.assertEqual(rc, expected, log.getvalue())
                return log.getvalue()

            write(source / "_bmad/custom/.gitignore", "*.user.toml")
            write(source / "_bmad/render/.gitignore", "*\n!.gitignore")
            write(source / "_bmad-output/history.md")
            write(source / ".gitignore", "*.pyc\nignored.md\n")
            _git_commit_all(source, "legacy")
            subprocess.run(["git", "clone", str(source), str(clone)], check=True,
                           env=wl_install._clean_git_env(), capture_output=True)
            runtime, output = clone / "_bmad", clone / "_bmad-output"
            personal = runtime / "custom/me.user.toml"
            helper = clone / ".agents/skills/work-migrate-bmad"
            exclude = clone / ".git/info/exclude"
            block = "# keep\n# >>> bmad-template\n/legacy\n# <<< bmad-template\n"
            write(exclude, block)
            write(personal, "preferences")
            write(runtime / "render/cache")
            write(output / "ops/__pycache__/x.pyc")
            (output / "empty").mkdir()
            shutil.rmtree(source / "_bmad")
            shutil.rmtree(source / "_bmad-output")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "--no-shim",
                                                  "--non-interactive", "--mode", "committed", str(source)]), 0)
            _git_commit_all(source, "migrate")
            self.assertEqual(wl_install.run_git(clone, "pull", "--ff-only").returncode, 0)
            self.assertIn("?? _bmad/", wl_install.run_git(clone, "status", "--short").stdout)
            diagnosis = run("doctor", expected=1)
            self.assertIn("Local BMad remnants", diagnosis)
            self.assertIn("worklens-sync --from-bmad", diagnosis)
            self.assertIn("--from-bmad", run("--non-interactive"))
            run("--no-migrate-bmad")
            with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", return_value="n"):
                run()
            self.assertTrue(personal.exists())
            self.assertTrue(output.exists())
            self.assertEqual(exclude.read_text(), block)
            with mock.patch.object(wl_install, "backup_and_verify_bmad_custom", side_effect=OSError("backup failed")), redirect_stderr(io.StringIO()):
                run("--from-bmad", expected=1)
            self.assertTrue(personal.exists())
            self.assertTrue(output.exists())
            run("--from-bmad")
            self.assertFalse(runtime.exists())
            self.assertFalse(output.exists())
            self.assertEqual(exclude.read_text().strip(), "# keep")
            self.assertFalse(helper.exists())
            self.assertEqual(next(wl_install.default_backups_root().rglob("me.user.toml")).read_text(), "preferences")
            run("doctor")
            run("--from-bmad")
            self.assertFalse(helper.exists())

            output.mkdir()
            self.assertIn("Local BMad remnants", run("doctor", expected=1))
            def add_exclude(prompt):
                write(exclude, block)
                return "y"

            with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", add_exclude):
                run()
            self.assertFalse(output.exists())
            with self.subTest("new block outside consent"):
                self.assertEqual(exclude.read_text(), block)
            write(exclude, block)
            sibling = Path(root) / "sibling"
            self.assertEqual(wl_install.run_git(clone, "worktree", "add", "--detach", str(sibling), "HEAD~1").returncode, 0)
            run("--from-bmad")
            self.assertEqual(exclude.read_text(), block)
            self.assertEqual(wl_install.run_git(clone, "worktree", "remove", str(sibling)).returncode, 0)
            self.assertIn("Local BMad remnants", run("doctor", expected=1))
            self.assertEqual(wl_install.run_git(clone, "worktree", "add", "--detach", str(sibling), "HEAD").returncode, 0)
            recovery = sibling / "._bmad.migrating-42"

            def start_recovery(prompt):
                recovery.mkdir()
                return "y"

            with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", start_recovery):
                run()
            with self.subTest("recovering sibling"):
                self.assertEqual(exclude.read_text(), block)
            recovery.rmdir()
            self.assertEqual(wl_install.run_git(clone, "worktree", "lock", str(sibling)).returncode, 0)
            unplugged = Path(root) / "unplugged"
            sibling.rename(unplugged)
            run("--from-bmad")
            with self.subTest("offline locked sibling"):
                self.assertEqual(exclude.read_text(), block)
            unplugged.rename(sibling)
            self.assertEqual(wl_install.run_git(clone, "worktree", "unlock", str(sibling)).returncode, 0)
            run("--from-bmad")
            with self.subTest("sibling back online"):
                self.assertEqual(exclude.read_text().strip(), "# keep")
            write(exclude, block)
            self.assertEqual(wl_install.run_git(clone, "worktree", "remove", str(sibling)).returncode, 0)
            run("--from-bmad")
            self.assertFalse(helper.exists())
            output.mkdir()
            def add_note(prompt):
                write(output / "late.md")
                return "y"

            with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", add_note), redirect_stderr(io.StringIO()):
                run(expected=2)
            self.assertTrue((output / "late.md").exists())
            with self.subTest("retained output after interrupted cleanup"):
                self.assertIn("_bmad-output/", run("doctor", expected=1))
                self.assertIn("--from-bmad", run("--non-interactive"))
            (output / "late.md").unlink()
            (output / "nested/.git").mkdir(parents=True)
            run("--from-bmad")
            self.assertTrue((output / "nested/.git").is_dir())
            (output / "nested/.git").rmdir()
            run("--from-bmad")
            shutil.rmtree(helper)
            (runtime / "render/.git").mkdir(parents=True)
            with redirect_stderr(io.StringIO()):
                run("--from-bmad", expected=2)
            self.assertTrue((runtime / "render/.git").is_dir())
            (runtime / "render/.git").rmdir()
            write(runtime / "custom/project/config.toml", "project")
            run("--from-bmad")
            self.assertTrue(helper.exists())
            shutil.rmtree(helper)
            registry = wl_install.default_registry_path()
            prior = wl_install.get_registered_project(registry, clone)["last_bmad_backup"]
            write(personal, "new preferences")
            run("--from-bmad")
            self.assertTrue(helper.exists())
            self.assertIn("Cleanup backup", run("doctor"))
            self.assertEqual(wl_install.get_registered_project(registry, clone)["last_bmad_backup"], prior)
            self.assertEqual((Path(prior) / "custom/project/config.toml").read_text(), "project")
            write(runtime / "custom/policies/bar.md", "policy")
            run("--from-bmad")
            self.assertTrue(helper.exists())
            self.assertEqual(next(wl_install.default_backups_root().rglob("bar.md")).read_text(), "policy")

            for name in ("note.md", "__pycache__/ignored.md", "nested/.git"):
                entry = output / name
                write(entry)
                run("--from-bmad")
                self.assertTrue(entry.exists())
                entry.unlink()
            outside = Path(root) / "outside"
            write(outside / "keep.pyc")
            for link in (output / "link", output):
                if link == output:
                    shutil.rmtree(output)
                if os.name == "nt":
                    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
                else:
                    link.symlink_to(outside, target_is_directory=True)
                run("--from-bmad")
                self.assertTrue(wl_install._is_link_or_junction(link))
                self.assertTrue((outside / "keep.pyc").exists())
                wl_install._remove_path_safe(link)
            write(output / "tracked.pyc")
            self.assertEqual(wl_install.run_git(clone, "add", "-f", "_bmad-output/tracked.pyc").returncode, 0)
            run("--from-bmad")
            self.assertTrue((output / "tracked.pyc").exists())
            write(runtime / "unexpected.md")
            with redirect_stderr(io.StringIO()):
                run("--from-bmad", expected=2)
            self.assertTrue((runtime / "unexpected.md").exists())

            standalone = Path(root) / "standalone"
            write(standalone / "AGENTS.md", (clone / "AGENTS.md").read_text())
            write(standalone / "_bmad-output/x.pyc")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "--no-shim",
                    "--no-migrate-bmad", "--mode", "committed", "--non-interactive", str(standalone)]), 0)
            self.assertTrue((standalone / "_bmad-output/x.pyc").exists())

    def test_doctor_update_all_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            proj = tmp / "app"
            proj.mkdir()
            _git_init(proj)
            (proj / "AGENTS.md").write_text("# App Rules\n", encoding="utf-8")
            (proj / ".claude").mkdir()
            (proj / ".claude" / "settings.json").write_text("{}\n", encoding="utf-8")
            (proj / ".agents" / "skills" / "unmanaged-skill").mkdir(parents=True)
            (proj / ".agents" / "skills" / "unmanaged-skill" / "SKILL.md").write_text("# Keep\n", encoding="utf-8")

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                # --help renders %USERPROFILE% cleanly without argparse ValueError.
                help_out = io.StringIO()
                with redirect_stdout(help_out):
                    with self.assertRaises(SystemExit) as help_exit:
                        wl_install.main(["--help"])
                self.assertEqual(help_exit.exception.code, 0)
                help_text = help_out.getvalue()
                self.assertIn("%USERPROFILE%", help_text)
                self.assertIn(r"%USERPROFILE%\.local\bin\worklens-sync.cmd", re.sub(r"-\s+", "-", help_text))
                self.assertNotIn("%%USERPROFILE%%", help_text)

                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(proj)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(proj)]), 0)
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "update-all", "--no-shim"]), 0)

                registry = tmp / ".worklens" / "registry.json"
                saved = registry.read_bytes()
                invalid_entries = [json.dumps({"projects": {str(proj): value}}).encode()
                                   for value in ([], {"mode": []})]
                for invalid in (b'{', b'[]', b'{"projects":[]}', b'{"projects":{"":{}}}', *invalid_entries):
                    with self.subTest(invalid=invalid), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        registry.write_bytes(invalid)
                        self.assertEqual(wl_install.main(["--no-shim", "--non-interactive", str(proj)]), 2)
                        with mock.patch.object(wl_install, "install_shim") as shim:
                            self.assertEqual(wl_install.main(["update-all"]), 2)
                            shim.assert_not_called()
                        self.assertEqual(wl_install.main(["uninstall", str(proj)]), 2)
                        self.assertTrue((proj / ".agents" / "skills" / "work-plan" / "SKILL.md").is_file())
                        self.assertTrue(wl_install.has_worklens_agents_block(proj / "AGENTS.md"))
                        self.assertEqual(registry.read_bytes(), invalid)
                registry.write_bytes(saved)
                rules = proj / "AGENTS.md"
                original = rules.read_bytes()
                rules.unlink()
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["doctor", str(proj)]), 1)
                    rules.write_bytes(original * 2)
                    self.assertEqual(wl_install.main(["doctor", str(proj)]), 1)
                    registry.unlink()
                    rules.write_text("<!-- worklens:start v0.3.2 -->", encoding="utf-8")
                    self.assertEqual(wl_install.main(["doctor", str(proj)]), 1)
                    registry.write_bytes(saved)
                rules.write_bytes(original)

                # Removing a managed skill or leaving _bmad/ causes doctor to return 1.
                shutil.rmtree(proj / ".agents" / "skills" / "work-plan")
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(proj)]), 1)
                (proj / "_bmad").mkdir()
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(proj)]), 1)
                shutil.rmtree(proj / "_bmad")

                # Uninstall removes only worklens-managed files, unregisters from registry.json, and update-all does not reinstall it.
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(proj)]), 0)
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "update-all", "--no-shim"]), 0)

                # Clean repo uninstall deletes empty managed-only AGENTS.md and prunes empty .agents/.
                clean = tmp / "clean-uninstall"
                clean.mkdir()
                _git_init(clean)
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(clean)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(clean)]), 0)
                self.assertFalse((clean / "AGENTS.md").exists())
                self.assertFalse((clean / ".agents").exists())

                # update-all resilience: one missing dir + one empty folder left by an unmounted drive + one downgrade-blocked repo + one healthy repo returns 1 while updating healthy repo.
                healthy = tmp / "healthy"
                blocked = tmp / "blocked"
                healthy.mkdir()
                blocked.mkdir()
                _git_init(healthy)
                _git_init(blocked)
                with redirect_stdout(io.StringIO()):
                    wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(healthy)])
                    wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(blocked)])
                (blocked / "AGENTS.md").write_text(
                    (blocked / "AGENTS.md").read_text(encoding="utf-8").replace(f"v{CURRENT_VERSION}", "v9.9.9"),
                    encoding="utf-8",
                )
                reg_path = tmp / ".worklens" / "registry.json"
                reg_data = json.loads(reg_path.read_text(encoding="utf-8"))
                unmounted = tmp / "unmounted"
                unmounted.mkdir()
                for absent in (tmp / "deleted-repo", unmounted):
                    reg_data["projects"][str(absent)] = {"mode": "committed"}
                reg_path.write_text(json.dumps(reg_data), encoding="utf-8")
                shutil.rmtree(healthy / ".agents" / "skills" / "work-plan")
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    rc_ua = wl_install.main(["--template-root", str(WORKLENS_ROOT), "update-all", "--no-shim"])
                self.assertEqual(rc_ua, 1)
                self.assertEqual(list(unmounted.iterdir()), [])
                self.assertTrue((healthy / ".agents" / "skills" / "work-plan" / "SKILL.md").is_file())

            self.assertFalse((proj / ".agents" / "skills" / "work-build").exists())
            self.assertTrue((proj / ".agents" / "skills" / "unmanaged-skill" / "SKILL.md").is_file())
            self.assertTrue((proj / ".claude" / "settings.json").is_file())
            self.assertEqual((proj / "AGENTS.md").read_text(encoding="utf-8").strip(), "# App Rules")
            self.assertNotIn("worklens", (proj / ".git" / "info" / "exclude").read_text(encoding="utf-8"))

    def test_linked_worktrees_exclude_guard_and_missing_worklens_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            wt_main = tmp / "wt-main"
            wt_main.mkdir()
            _git_init(wt_main, branch="main")
            (wt_main / "README.md").write_text("# Demo\n", encoding="utf-8")
            (wt_main / "packages" / "app").mkdir(parents=True)
            (wt_main / "packages" / "app" / "index.txt").write_text("app\n", encoding="utf-8")
            _git_commit_all(wt_main, "init")

            env_git = wl_install._clean_git_env()
            wt_a = tmp / "wt&a"  # includes shell metacharacter (&) to verify quoting in suggested command
            wt_b = tmp / "wt-b"
            wt_stale = tmp / "wt-stale"
            wt_docs_work = wt_main / "docs" / "work"
            subprocess.run(
                ["git", "-C", str(wt_main), "worktree", "add", "-b", "feat/a", str(wt_a)],
                env=env_git,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(wt_main), "worktree", "add", "-b", "feat/b", str(wt_b)],
                env=env_git,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(wt_main), "worktree", "add", "-b", "feat/stale", str(wt_stale)],
                env=env_git,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(wt_main), "worktree", "add", "-b", "records", str(wt_docs_work)],
                env=env_git,
                check=True,
                capture_output=True,
            )
            # Delete wt_stale on disk without pruning so git marks it prunable; live checks must ignore it.
            shutil.rmtree(wt_stale)

            exclude_path = wt_main / ".git" / "info" / "exclude"
            exclude_path.write_text("/docs/work\n", encoding="utf-8")

            with mock.patch.dict(os.environ, self._env(tmp), clear=False):
                # 1. Installing in wt_main reports unsynced live siblings wt_a & wt_b (not prunable wt_stale or nested docs/work).
                out_main = io.StringIO()
                with redirect_stdout(out_main):
                    rc_main = wl_install.main(
                        ["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(wt_main)]
                    )
                self.assertEqual(rc_main, 0)
                main_txt = out_main.getvalue()
                self.assertIn(wl_install._format_sync_cmd(wt_a.resolve()), main_txt)
                self.assertIn(wl_install._format_sync_cmd(wt_b.resolve()), main_txt)
                self.assertNotIn("wt-stale", main_txt)
                self.assertNotIn(str(wt_docs_work.resolve()), main_txt)
                # list_live_sibling_worktrees stays unfiltered so exclude protection still sees an already-synced docs/work.
                self.assertTrue(
                    any(wl_install._same_path(p, wt_docs_work) for p in wl_install.list_live_sibling_worktrees(wt_main))
                )
                if os.name == "nt":
                    self.assertEqual(
                        wl_install._format_sync_cmd(Path(r"C:\src\cost$cache's")),
                        "worklens-sync 'C:\\src\\cost$cache''s'",
                    )

                # 2. doctor warns about unsynced siblings (not nested docs/work) and exits 0.
                out_doc = io.StringIO()
                with redirect_stdout(out_doc):
                    rc_doc = wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(wt_main)])
                self.assertEqual(rc_doc, 0)
                doc_txt = out_doc.getvalue()
                self.assertIn("warning", doc_txt.lower())
                self.assertIn(wl_install._format_sync_cmd(wt_a.resolve()), doc_txt)
                self.assertIn(wl_install._format_sync_cmd(wt_b.resolve()), doc_txt)
                self.assertNotIn("wt-stale", doc_txt)
                self.assertNotIn(str(wt_docs_work.resolve()), doc_txt)

                # 3. Sync wt_a (local-rules=agents) -> reports unsynced wt_b but never nested docs/work (same for doctor from wt_a);
                #    then sync wt_b (local-rules=none); shared exclude retains /AGENTS.md.
                out_a = io.StringIO()
                with redirect_stdout(out_a):
                    self.assertEqual(
                        wl_install.main(
                            ["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "agents", "--non-interactive", "--no-shim", str(wt_a)]
                        ),
                        0,
                    )
                self.assertIn(wl_install._format_sync_cmd(wt_b.resolve()), out_a.getvalue())
                self.assertNotIn(str(wt_docs_work.resolve()), out_a.getvalue())
                out_doc_a = io.StringIO()
                with redirect_stdout(out_doc_a):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(wt_a)]), 0)
                self.assertIn(wl_install._format_sync_cmd(wt_b.resolve()), out_doc_a.getvalue())
                self.assertNotIn(str(wt_docs_work.resolve()), out_doc_a.getvalue())
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(
                            ["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "none", "--non-interactive", "--no-shim", str(wt_b)]
                        ),
                        0,
                    )
                ex_after_b = exclude_path.read_text(encoding="utf-8")
                self.assertIn("/.agents/skills/work-build/", ex_after_b)
                self.assertIn("/AGENTS.md", ex_after_b)

                # All live code siblings synced (wt_b opted out of AGENTS.md via local-rules=none; nested docs/work skipped)
                # -> doctor from wt_main and wt_a both have zero warnings.
                out_doc_clean = io.StringIO()
                with redirect_stdout(out_doc_clean):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(wt_main)]), 0)
                self.assertNotIn("warning", out_doc_clean.getvalue().lower())
                self.assertNotIn("missing worklens", out_doc_clean.getvalue().lower())
                out_doc_clean_a = io.StringIO()
                with redirect_stdout(out_doc_clean_a):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(wt_a)]), 0)
                self.assertNotIn("warning", out_doc_clean_a.getvalue().lower())
                self.assertNotIn("missing worklens", out_doc_clean_a.getvalue().lower())

                # 4. Missing AGENTS.md worklens block on wt_a triggers doctor warning (still exit 0).
                (wt_a / "AGENTS.md").write_text("# User only\n", encoding="utf-8")
                out_doc_agents = io.StringIO()
                with redirect_stdout(out_doc_agents):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(wt_main)]), 0)
                self.assertIn(wl_install._format_sync_cmd(wt_a.resolve()), out_doc_agents.getvalue())
                self.assertIn("AGENTS.md", out_doc_agents.getvalue())
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "agents", "--non-interactive", "--no-shim", str(wt_a)]),
                        0,
                    )

                # 5. Switching wt_main to committed mode preserves shared exclude needed by wt_a & wt_b.
                out_comm = io.StringIO()
                with redirect_stdout(out_comm):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(wt_main)]),
                        0,
                    )
                ex_after_comm = exclude_path.read_text(encoding="utf-8")
                self.assertIn("/.agents/skills/work-build/", ex_after_comm)
                self.assertIn("/AGENTS.md", ex_after_comm)
                self.assertIn(f"git -C {wl_install._quote_shell_path(wt_main.resolve())} add -f -- ", out_comm.getvalue())
                self.assertIn(".agents/skills/work-build", out_comm.getvalue())
                self.assertIn("AGENTS.md", out_comm.getvalue())

                # 5b. Partly-tracked skill (SKILL.md tracked, references/batch-mode.md still untracked & ignored)
                #     still appears in the git -C <target> add -f staging hint.
                subprocess.run(
                    ["git", "-C", str(wt_main), "add", "-f", ".agents/skills/work-build/SKILL.md"],
                    env=env_git,
                    check=True,
                    capture_output=True,
                )
                out_part = io.StringIO()
                with redirect_stdout(out_part):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(wt_main)]),
                        0,
                    )
                self.assertIn(f"git -C {wl_install._quote_shell_path(wt_main.resolve())} add -f -- ", out_part.getvalue())
                self.assertIn(".agents/skills/work-build", out_part.getvalue())

                # 6. Switching wt_a to committed narrows /AGENTS.md out while retaining skills for wt_b (local-rules=none),
                #    and switching the last local sibling (wt_b) to committed removes the exclude block completely.
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(wt_a)]),
                        0,
                    )
                ex_after_ca = exclude_path.read_text(encoding="utf-8")
                self.assertIn("/.agents/skills/work-build/", ex_after_ca)
                self.assertNotIn("/AGENTS.md", ex_after_ca)
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(wt_b)]),
                        0,
                    )
                self.assertNotIn("worklens", exclude_path.read_text(encoding="utf-8"))

                # 7. Restore wt_a (local, agents) and wt_b (local, none); uninstalling wt_a narrows /AGENTS.md out while
                #    keeping skills for wt_b. Then commit wt_main's committed-mode files, switch wt_b to local-rules=agents,
                #    and wipe registry.json:
                #    - wt_main (with tracked skills) still infers committed mode even though shared exclude exists.
                #    - Re-installing & uninstalling wt_a retains both skills and /AGENTS.md via unregistered disk fallback on wt_b.
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "agents", "--non-interactive", "--no-shim", str(wt_a)]),
                        0,
                    )
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "none", "--non-interactive", "--no-shim", str(wt_b)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(wt_a)]), 0)
                ex_after_ua = exclude_path.read_text(encoding="utf-8")
                self.assertIn("/.agents/skills/work-build/", ex_after_ua)
                self.assertNotIn("/AGENTS.md", ex_after_ua)

                subprocess.run(
                    ["git", "-C", str(wt_main), "add", "-f", ".agents", "AGENTS.md"],
                    env=env_git,
                    check=True,
                    capture_output=True,
                )
                subprocess.run(
                    ["git", "-C", str(wt_main), "commit", "-m", "commit worklens"],
                    env=env_git,
                    check=True,
                    capture_output=True,
                )
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "agents", "--non-interactive", "--no-shim", str(wt_b)]),
                        0,
                    )
                (tmp / ".worklens" / "registry.json").unlink()
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--non-interactive", "--no-shim", str(wt_main)]),
                        0,
                    )
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "none", "--non-interactive", "--no-shim", str(wt_a)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(wt_a)]), 0)
                reg_after_infer = json.loads((tmp / ".worklens" / "registry.json").read_text(encoding="utf-8"))
                self.assertEqual(reg_after_infer["projects"][str(wt_main.resolve())]["mode"], "committed")
                ex_after_disk = exclude_path.read_text(encoding="utf-8")
                self.assertIn("/.agents/skills/work-build/", ex_after_disk)
                self.assertIn("/AGENTS.md", ex_after_disk)

                # 8. Uninstalling the last local-mode sibling (wt_b) removes the root worklens exclude block completely
                #    (ignoring wt_main's tracked skills and tracked AGENTS.md).
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(wt_b)]), 0)
                self.assertNotIn("worklens", exclude_path.read_text(encoding="utf-8"))

                # 8b. If a nested docs/work worktree was already synced in local mode, uninstalling another sibling
                #     still protects docs/work's shared exclude entries until docs/work itself is uninstalled.
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "agents", "--non-interactive", "--no-shim", str(wt_docs_work)]),
                        0,
                    )
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--local-rules", "none", "--non-interactive", "--no-shim", str(wt_a)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(wt_a)]), 0)
                ex_after_docs_guard = exclude_path.read_text(encoding="utf-8")
                self.assertIn("/.agents/skills/work-build/", ex_after_docs_guard)
                self.assertIn("/AGENTS.md", ex_after_docs_guard)
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(wt_docs_work)]), 0)
                self.assertNotIn("worklens", exclude_path.read_text(encoding="utf-8"))

                # 9. Monorepo subdir prefix mapping across linked worktrees preserves [packages/app] exclude until last sibling uninstalls.
                sub_main = wt_main / "packages" / "app"
                sub_b = wt_b / "packages" / "app"
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(sub_main)]),
                        0,
                    )
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "local", "--non-interactive", "--no-shim", str(sub_b)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(sub_main)]), 0)
                self.assertIn("/packages/app/.agents/skills/work-build/", exclude_path.read_text(encoding="utf-8"))
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(sub_b)]), 0)
                self.assertNotIn("/packages/app/", exclude_path.read_text(encoding="utf-8"))

                # 9b. A locked worktree whose files are offline (e.g. an unplugged drive) keeps the shared entries that
                #     exist while siblings change, and is never reported as needing a sync it cannot run.
                def quiet(*args: str) -> str:
                    with redirect_stdout(io.StringIO()) as log:
                        rc = wl_install.main(["--template-root", str(WORKLENS_ROOT), *args])
                    self.assertEqual(rc, 0, log.getvalue())
                    return log.getvalue()

                def excluded() -> str:
                    return exclude_path.read_text(encoding="utf-8")

                local = ["--mode", "local", "--non-interactive", "--no-shim", "--local-rules"]
                skill_entry, helper_entry = "/.agents/skills/work-build/", "/.agents/skills/work-migrate-bmad/"
                registry = tmp / ".worklens" / "registry.json"
                offline_b = tmp / "wt-b-unplugged"
                helper_b = wt_b / ".agents" / "skills" / "work-migrate-bmad"
                helper_b.mkdir(parents=True)
                (helper_b / "SKILL.md").write_text("# Helper\n", encoding="utf-8")
                quiet(*local, "none", str(wt_a))
                quiet(*local, "agents", str(wt_b))
                self.assertEqual(wl_install.run_git(wt_main, "worktree", "lock", "--reason", "usb", str(wt_b)).returncode, 0)
                wt_b.rename(offline_b)
                self.assertNotIn("wt-b", quiet(*local, "none", str(wt_a)))
                self.assertNotIn("wt-b", quiet("doctor", str(wt_a)))
                # Even without a registry entry, what the offline worktree needs is unknown, so nothing is dropped.
                registry.unlink()
                self.assertIn(str(wt_b.resolve()), quiet("uninstall", str(wt_a)))
                for entry in (skill_entry, helper_entry, "/AGENTS.md"):
                    self.assertIn(entry, excluded())

                # Back online, siblings are inspected again: a removed helper and a tracked AGENTS.md need no entry.
                offline_b.rename(wt_b)
                shutil.rmtree(helper_b)
                self.assertEqual(wl_install.run_git(wt_b, "add", "-f", "AGENTS.md").returncode, 0)
                quiet(*local, "agents", str(wt_b))
                quiet(*local, "none", str(wt_a))
                self.assertIn(skill_entry, excluded())
                self.assertNotIn(helper_entry, excluded())
                self.assertNotIn("/AGENTS.md", excluded())
                # Offline again, entries that were not there are not added.
                wt_b.rename(offline_b)
                quiet(*local, "none", str(wt_a))
                self.assertNotIn(helper_entry, excluded())
                self.assertNotIn("/AGENTS.md", excluded())

                # An unmounted drive can leave an empty folder. local-rules=none never holds on to a sibling's AGENTS.md.
                offline_b.rename(wt_b)
                quiet(*local, "none", str(wt_b))
                quiet(*local, "agents", str(wt_a))
                self.assertIn("/AGENTS.md", excluded())
                wt_b.rename(offline_b)
                wt_b.mkdir()
                self.assertNotIn("wt-b", quiet("doctor", str(wt_a)))
                quiet("uninstall", str(wt_a))
                self.assertIn(skill_entry, excluded())
                self.assertNotIn("/AGENTS.md", excluded())
                wt_b.rmdir()

                # Committed mode needs no shared entries, online or offline.
                offline_b.rename(wt_b)
                quiet(*local, "none", str(wt_a))
                quiet("--mode", "committed", "--non-interactive", "--no-shim", str(wt_b))
                wt_b.rename(offline_b)
                quiet("uninstall", str(wt_a))
                self.assertNotIn("worklens", excluded())

                # Unlocked and missing means deleted: Git calls it prunable and nothing is kept for it.
                quiet(*local, "none", str(wt_a))
                self.assertEqual(wl_install.run_git(wt_main, "worktree", "unlock", str(wt_b)).returncode, 0)
                registry.unlink()
                quiet("uninstall", str(wt_a))
                self.assertNotIn("worklens", excluded())

                # 10. Committed-only repo with no existing exclude block never creates a worklens exclude block
                #     on committed install or uninstall, and tolerates non-UTF-8 AGENTS.md in a sibling worktree.
                comm_main = tmp / "comm-main"
                comm_main.mkdir()
                _git_init(comm_main, branch="main")
                (comm_main / "README.md").write_text("# Comm\n", encoding="utf-8")
                _git_commit_all(comm_main, "init")
                comm_sib = tmp / "comm-sib"
                subprocess.run(
                    ["git", "-C", str(comm_main), "worktree", "add", "-b", "feat/sib", str(comm_sib)],
                    env=env_git,
                    check=True,
                    capture_output=True,
                )
                # Place uncommitted skills + non-UTF-8 AGENTS.md in unregistered comm_sib.
                (comm_sib / ".agents" / "skills" / "work-build").mkdir(parents=True)
                (comm_sib / ".agents" / "skills" / "work-build" / "SKILL.md").write_text("# Uncommitted\n", encoding="utf-8")
                (comm_sib / "AGENTS.md").write_bytes(b"\xff\xfeinvalid-utf8")
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        wl_install.main(["--template-root", str(WORKLENS_ROOT), "--mode", "committed", "--non-interactive", "--no-shim", str(comm_main)]),
                        0,
                    )
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "doctor", str(comm_main)]), 0)
                    self.assertEqual(wl_install.main(["--template-root", str(WORKLENS_ROOT), "uninstall", str(comm_main)]), 0)
                comm_ex = comm_main / ".git" / "info" / "exclude"
                self.assertNotIn("worklens", comm_ex.read_text(encoding="utf-8") if comm_ex.is_file() else "")

    @unittest.skipUnless(sys.platform == "win32", "Windows cmd.exe bootstrapper tests")
    def test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard(self) -> None:
        cmd_script = WORKLENS_ROOT / "bootstrap" / "worklens-sync.cmd"
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            env = {
                **os.environ,
                "WORKLENS_CACHE_ROOT": str(tmp / "cache"),
                "WORKLENS_BIN_DIR": str(tmp / "bin"),
                "WORKLENS_SKIP_USER_PATH": "1",
            }
            # 1. --help fast-path exits 0 without creating cache.
            proc_help = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script), "--help"],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
                check=False,
            )
            self.assertEqual(proc_help.returncode, 0, msg=proc_help.stderr)
            self.assertIn("worklens-sync", proc_help.stdout)
            self.assertFalse((tmp / "cache").exists())

            # 2. Relative WORKLENS_BIN_DIR rejected with exit 2.
            proc_rel = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script), "--help"],
                capture_output=True,
                text=True,
                env={**env, "WORKLENS_BIN_DIR": r"relative\bin"},
                timeout=30,
                check=False,
            )
            self.assertEqual(proc_rel.returncode, 2)

            # 3. Default stable tag skips prereleases (picks v0.1.0 when only v0.2.0-rc.1 is newer),
            # explicit --ref accepts prereleases and SemVer '+' build metadata, and first-run bootstrap-only works.
            remote_src = tmp / "remote-worklens"
            shutil.copytree(WORKLENS_ROOT, remote_src, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            _git_init(remote_src, branch="main")
            m_path = remote_src / "manifest.toml"

            def _set_fixture_ver(ver: str) -> None:
                m_path.write_text(
                    re.sub(r'(?m)^version\s*=\s*"[^"]+"', f'version = "{ver}"', m_path.read_text(encoding="utf-8"), count=1),
                    encoding="utf-8",
                )

            _set_fixture_ver("0.1.0")
            _git_commit_all(remote_src, "release 0.1.0")
            subprocess.run(["git", "-C", str(remote_src), "tag", "v0.1.0"], env=wl_install._clean_git_env(), check=True, capture_output=True)

            _set_fixture_ver("0.2.0-rc.1")
            _git_commit_all(remote_src, "rc 0.2.0-rc.1")
            subprocess.run(["git", "-C", str(remote_src), "tag", "v0.2.0-rc.1"], env=wl_install._clean_git_env(), check=True, capture_output=True)

            _set_fixture_ver("0.2.0+build.5")
            _git_commit_all(remote_src, "build metadata 0.2.0+build.5")
            subprocess.run(["git", "-C", str(remote_src), "tag", "v0.2.0+build.5"], env=wl_install._clean_git_env(), check=True, capture_output=True)

            _set_fixture_ver("0.3.0")
            _git_commit_all(remote_src, "untagged main 0.3.0")

            env_repo = {**env, "WORKLENS_REPO_URL": str(remote_src)}

            # First-run downloaded script with zero args runs bootstrap only (CRLF shim created, CWD untouched).
            dl_cwd = tmp / "downloads"
            dl_cwd.mkdir()
            proc_boot = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script)],
                cwd=dl_cwd,
                capture_output=True,
                text=True,
                env=env_repo,
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_boot.returncode, 0, msg=proc_boot.stdout + "\n" + proc_boot.stderr)
            shim_path = tmp / "bin" / "worklens-sync.cmd"
            self.assertTrue(shim_path.is_file())
            shim_bytes = shim_path.read_bytes()
            self.assertIn(b"\r\n", shim_bytes)
            self.assertNotIn(b"\n", shim_bytes.replace(b"\r\n", b""))
            self.assertFalse((dl_cwd / "AGENTS.md").exists())
            self.assertFalse((dl_cwd / ".agents").exists())

            # Warm-cache --help fast-path delegates to install.py --help and renders %USERPROFILE% without ValueError.
            proc_warm_help = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "--help"],
                capture_output=True,
                text=True,
                env={**env, "WORKLENS_LOCAL_REPO": str(WORKLENS_ROOT)},
                timeout=30,
                check=False,
            )
            self.assertEqual(proc_warm_help.returncode, 0, msg=proc_warm_help.stdout + "\n" + proc_warm_help.stderr)
            self.assertIn("%USERPROFILE%", proc_warm_help.stdout)
            self.assertNotIn("%%USERPROFILE%%", proc_warm_help.stdout)

            # Installed shim with zero args skips v0.2.0-rc.1 and picks latest stable tag (v0.2.0+build.5 > v0.1.0),
            # even when CWD path contains an ampersand (&). Let's first test a prerelease-only-newer remote picks v0.1.0!
            rc_only_remote = tmp / "rc-only-remote"
            shutil.copytree(WORKLENS_ROOT, rc_only_remote, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            _git_init(rc_only_remote, branch="main")
            rc_m = rc_only_remote / "manifest.toml"
            rc_m.write_text(
                re.sub(r'(?m)^version\s*=\s*"[^"]+"', 'version = "0.1.0"', rc_m.read_text(encoding="utf-8"), count=1),
                encoding="utf-8",
            )
            _git_commit_all(rc_only_remote, "stable 0.1.0")
            subprocess.run(["git", "-C", str(rc_only_remote), "tag", "v0.1.0"], env=wl_install._clean_git_env(), check=True, capture_output=True)
            rc_m.write_text(
                re.sub(r'(?m)^version\s*=\s*"[^"]+"', 'version = "0.2.0-rc.1"', rc_m.read_text(encoding="utf-8"), count=1),
                encoding="utf-8",
            )
            _git_commit_all(rc_only_remote, "rc 0.2.0-rc.1")
            subprocess.run(["git", "-C", str(rc_only_remote), "tag", "v0.2.0-rc.1"], env=wl_install._clean_git_env(), check=True, capture_output=True)
            # Also publish a tag containing cmd metacharacters (&) to prove tag filtering rejects it before cmd.exe parsing.
            subprocess.run(["git", "-C", str(rc_only_remote), "tag", "v9.0.0&echo_injected"], env=wl_install._clean_git_env(), check=True, capture_output=True)

            target = tmp / "R&D target"
            target.mkdir()
            _git_init(target)
            proc_stable = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "--non-interactive"],
                cwd=target,
                capture_output=True,
                text=True,
                env={**env, "WORKLENS_CACHE_ROOT": str(tmp / "rc-cache"), "WORKLENS_REPO_URL": str(rc_only_remote)},
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_stable.returncode, 0, msg=proc_stable.stdout + "\n" + proc_stable.stderr)
            self.assertIn("<!-- worklens:start v0.1.0 -->", (target / "AGENTS.md").read_text(encoding="utf-8"))

            # Explicit --ref v0.2.0-rc.1 installs the prerelease tag, and --ref v0.2.0+build.5 accepts SemVer '+' metadata.
            proc_rc = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "install", str(target), "--ref", "v0.2.0-rc.1", "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env=env_repo,
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_rc.returncode, 0, msg=proc_rc.stdout + "\n" + proc_rc.stderr)
            self.assertIn("<!-- worklens:start v0.2.0-rc.1 -->", (target / "AGENTS.md").read_text(encoding="utf-8"))

            proc_build = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "install", str(target), "--ref", "v0.2.0+build.5", "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env=env_repo,
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_build.returncode, 0, msg=proc_build.stdout + "\n" + proc_build.stderr)
            self.assertIn("<!-- worklens:start v0.2.0+build.5 -->", (target / "AGENTS.md").read_text(encoding="utf-8"))

            # Explicit --ref main picks up untagged v0.3.0 with quoted '&' path argument (quote-inversion safe).
            proc_main = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "install", str(target), "--ref", "main", "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env=env_repo,
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_main.returncode, 0, msg=proc_main.stdout + "\n" + proc_main.stderr)
            self.assertIn("<!-- worklens:start v0.3.0 -->", (target / "AGENTS.md").read_text(encoding="utf-8"))

            # Rewriting upstream history (non-ff amend) and force-moving an already-cached tag succeeds via fetch --force
            # and transitions both the cached repo checkout and target/AGENTS.md to the rewritten payload (v0.3.1).
            _set_fixture_ver("0.3.1")
            subprocess.run(
                ["git", "-C", str(remote_src), "add", "manifest.toml"],
                env=wl_install._clean_git_env(),
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(remote_src), "commit", "--amend", "-m", "rewritten 0.3.1"],
                env=wl_install._clean_git_env(),
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(remote_src), "tag", "-f", "v0.2.0+build.5", "HEAD"],
                env=wl_install._clean_git_env(),
                check=True,
                capture_output=True,
            )
            proc_retag = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "install", str(target), "--ref", "v0.2.0+build.5", "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env=env_repo,
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_retag.returncode, 0, msg=proc_retag.stdout + "\n" + proc_retag.stderr)
            remote_head = subprocess.run(
                ["git", "-C", str(remote_src), "rev-parse", "HEAD"],
                env=wl_install._clean_git_env(),
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            cache_repo = Path(env["WORKLENS_CACHE_ROOT"]) / "repo"
            cached_tag = subprocess.run(
                ["git", "-C", str(cache_repo), "rev-parse", "v0.2.0+build.5"],
                env=wl_install._clean_git_env(),
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            cached_head = subprocess.run(
                ["git", "-C", str(cache_repo), "rev-parse", "HEAD"],
                env=wl_install._clean_git_env(),
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            self.assertEqual(cached_tag, remote_head)
            self.assertEqual(cached_head, remote_head)
            self.assertIn("<!-- worklens:start v0.3.1 -->", (target / "AGENTS.md").read_text(encoding="utf-8"))

            # --offline with warm cache succeeds even with bogus remote URL; --offline with empty cache fails.
            proc_off = subprocess.run(
                ["cmd.exe", "/c", str(shim_path), "install", str(target), "--offline", "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env={**env, "WORKLENS_REPO_URL": "https://invalid.local/none.git"},
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_off.returncode, 0, msg=proc_off.stdout + "\n" + proc_off.stderr)
            proc_cold = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script), "install", str(target), "--offline", "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env={**env, "WORKLENS_CACHE_ROOT": str(tmp / "cold-cache")},
                timeout=30,
                check=False,
            )
            self.assertEqual(proc_cold.returncode, 1)

            # Tagless remote falls back gracefully to origin/main.
            tagless = tmp / "tagless-remote"
            shutil.copytree(WORKLENS_ROOT, tagless, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            _git_init(tagless, branch="main")
            _git_commit_all(tagless, "tagless init")
            tagless_target = tmp / "tagless-target"
            tagless_target.mkdir()
            _git_init(tagless_target)
            proc_tl = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script), "install", str(tagless_target), "--non-interactive", "--no-shim"],
                capture_output=True,
                text=True,
                env={**env, "WORKLENS_CACHE_ROOT": str(tmp / "tl-cache"), "WORKLENS_REPO_URL": str(tagless)},
                timeout=60,
                check=False,
            )
            self.assertEqual(proc_tl.returncode, 0, msg=proc_tl.stdout + "\n" + proc_tl.stderr)
            self.assertIn(f"<!-- worklens:start v{CURRENT_VERSION} -->", (tagless_target / "AGENTS.md").read_text(encoding="utf-8"))

            # Occupied unmanaged WORKLENS_PORTABLE_GIT_DIR guard rejects cleanly without deleting user files.
            unmanaged_pgit = tmp / "occupied-git"
            unmanaged_pgit.mkdir()
            sentinel = unmanaged_pgit / "important.txt"
            sentinel.write_text("do not delete", encoding="utf-8")
            uv_dir = str(Path(shutil.which("uv") or "").parent)
            sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
            ps_dir = os.path.join(sys32, "WindowsPowerShell", "v1.0")
            no_git_path = os.pathsep.join([uv_dir, sys32, ps_dir])
            proc_pgit = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script), "bootstrap", "--no-shim"],
                capture_output=True,
                text=True,
                env={**env, "PATH": no_git_path, "WORKLENS_PORTABLE_GIT_DIR": str(unmanaged_pgit)},
                timeout=30,
                check=False,
            )
            self.assertEqual(proc_pgit.returncode, 1)
            self.assertIn("unmanaged files", proc_pgit.stderr)
            self.assertTrue(sentinel.is_file())

            # SHA-256 verification fails closed against a tampered local zip and deletes the temp archive.
            fake_zip = tmp / "fake-uv.zip"
            fake_zip.write_bytes(b"not a valid archive")
            no_uv_path = os.pathsep.join([sys32, ps_dir])
            sha_cache = tmp / "sha-cache"
            proc_sha = subprocess.run(
                ["cmd.exe", "/c", str(cmd_script), "bootstrap", "--no-shim"],
                capture_output=True,
                text=True,
                env={
                    **env,
                    "PATH": no_uv_path,
                    "WORKLENS_CACHE_ROOT": str(sha_cache),
                    "WORKLENS_BIN_DIR": str(tmp / "sha-bin"),
                    "WORKLENS_UV_URL": fake_zip.as_uri(),
                    "WORKLENS_UV_SHA256": "0" * 64,
                },
                timeout=30,
                check=False,
            )
            self.assertEqual(proc_sha.returncode, 1)
            self.assertIn("SHA-256 verification failed", proc_sha.stdout + proc_sha.stderr)
            self.assertFalse((tmp / "sha-bin" / "uv.exe").exists())
            self.assertEqual(list(sha_cache.glob("uv-*.zip")), [])

    def test_maintain_check_passes_and_detects_pin_drift(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(wl_maintain.cmd_check(WORKLENS_ROOT), 0)

        def _mutated_copy(tmp_base: Path, name: str) -> Path:
            dst = tmp_base / name
            shutil.copytree(WORKLENS_ROOT, dst, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))
            return dst

        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)

            # 1. Pin drift in manifest.toml (dynamically mutate active uv_version so pin bumps don't silently weaken test)
            t1 = _mutated_copy(tmp, "pin")
            m = t1 / "manifest.toml"
            active_uv = wl_install.load_manifest(WORKLENS_ROOT)["toolchain"]["uv_version"]
            mutated_uv = "0.99.9" if active_uv != "0.99.9" else "0.99.8"
            orig_m = m.read_text(encoding="utf-8")
            updated_m = orig_m.replace(f'uv_version = "{active_uv}"', f'uv_version = "{mutated_uv}"', 1)
            self.assertNotEqual(orig_m, updated_m, msg="Failed to mutate uv_version in manifest.toml fixture")
            m.write_text(updated_m, encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(wl_maintain.cmd_check(t1), 1)
            self.assertIn("WORKLENS_UV_VERSION", err.getvalue())

            # 2. Banned Git-reserved env var in bootstrap/worklens-sync.cmd
            t2 = _mutated_copy(tmp, "gitvar")
            c2 = t2 / "bootstrap" / "worklens-sync.cmd"
            c2.write_text(c2.read_text(encoding="utf-8") + '\nset "GIT_DIR=bad"\n', encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(wl_maintain.cmd_check(t2), 1)

            # 3. Broken skill reference link (same-skill and cross-skill)
            t3 = _mutated_copy(tmp, "badlink")
            s3 = t3 / "skills" / "work-build" / "SKILL.md"
            s3.write_text(s3.read_text(encoding="utf-8") + "\nSee [missing](references/nope.md)\n", encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(wl_maintain.cmd_check(t3), 1)

            t3b = _mutated_copy(tmp, "badcrosslink")
            s3b = t3b / "skills" / "work-build" / "SKILL.md"
            s3b.write_text(s3b.read_text(encoding="utf-8") + "\nSee [missing](../work-plan/references/nope.md)\n", encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(wl_maintain.cmd_check(t3b), 1)

            t3c = _mutated_copy(tmp, "escapelink")
            s3c = t3c / "skills" / "work-build" / "SKILL.md"
            s3c.write_text(s3c.read_text(encoding="utf-8") + "\nSee [escape](../work-plan/references/../../../README.md)\n", encoding="utf-8")
            err3c = io.StringIO()
            with redirect_stderr(err3c):
                self.assertEqual(wl_maintain.cmd_check(t3c), 1)
            self.assertIn("outside skills root", err3c.getvalue())

            # 4. Dogfood drift in references/ (not only SKILL.md)
            t4 = _mutated_copy(tmp, "drift")
            shutil.copytree(t4 / "skills", t4 / ".agents" / "skills")
            ref_file = t4 / ".agents" / "skills" / "work-build" / "references" / "dotnet.md"
            ref_file.write_text("# drifted\n", encoding="utf-8")
            err4 = io.StringIO()
            with redirect_stderr(err4):
                self.assertEqual(wl_maintain.cmd_check(t4), 1)
            self.assertIn("Dogfood drift", err4.getvalue())


if __name__ == "__main__":
    unittest.main()
