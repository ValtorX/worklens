#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""Maintainer validation CLI for worklens (manifest, skills, rules, pins, and dogfood sync)."""

from __future__ import annotations

import argparse
import os
import re
import sys
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
SKILL_FM_NAME_RE = re.compile(r"^name:\s*(.+?)\s*$", re.MULTILINE)
SKILL_FM_DESC_RE = re.compile(r"^description:\s*(.+?)\s*$", re.MULTILINE)


def _check_skill_dir(skill_dir: Path, expected_name: str, errors: list[str]) -> None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        errors.append(f"{skill_dir.as_posix()} is missing SKILL.md")
        return
    text = skill_md.read_text(encoding="utf-8-sig")
    if not text.startswith("---"):
        errors.append(f"{skill_md.as_posix()} is missing YAML frontmatter")
        return
    fm_match = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.DOTALL)
    if not fm_match:
        errors.append(f"{skill_md.as_posix()} has unclosed YAML frontmatter")
        return
    header = fm_match.group(1)
    name_m = SKILL_FM_NAME_RE.search(header)
    desc_m = SKILL_FM_DESC_RE.search(header)
    if not name_m or name_m.group(1).strip().strip("\"'") != expected_name:
        errors.append(f"{skill_md.as_posix()} frontmatter `name:` must equal '{expected_name}'")
    if not desc_m or not desc_m.group(1).strip():
        errors.append(f"{skill_md.as_posix()} frontmatter is missing non-empty `description:`")

    # Verify relative markdown file references like [foo](references/bar.md), [bar](scripts/baz.py),
    # or cross-skill references like [backlog](../work-plan/references/backlog.md).
    skills_root = skill_dir.parent.resolve()
    for rel_ref in re.findall(r"\]\(((?:\.\./[^/\s)#]+/)?(?:references|scripts)/[^)#\s]+)\)", text):
        resolved = (skill_dir / rel_ref).resolve()
        try:
            resolved.relative_to(skills_root)
        except ValueError:
            errors.append(f"{skill_md.as_posix()} references path outside skills root: {rel_ref}")
            continue
        if not resolved.is_file():
            errors.append(f"{skill_md.as_posix()} references missing file: {rel_ref}")


def _collect_skill_files(skill_dir: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not skill_dir.is_dir():
        return files
    for p in sorted(skill_dir.rglob("*")):
        if not p.is_file():
            continue
        if "__pycache__" in p.parts or p.suffix == ".pyc":
            continue
        files[p.relative_to(skill_dir).as_posix()] = p
    return files


def _check_dogfood_sync(root: Path, managed_skills: list[str], errors: list[str]) -> None:
    dogfood_skills = root / ".agents" / "skills"
    if not dogfood_skills.is_dir():
        return
    for skill in managed_skills:
        src_files = _collect_skill_files(root / "skills" / skill)
        dst_files = _collect_skill_files(dogfood_skills / skill)
        for rel, src_path in src_files.items():
            dst_path = dst_files.get(rel)
            if dst_path is None:
                errors.append(
                    f"Dogfood drift: missing .agents/skills/{skill}/{rel} (re-run self-sync)"
                )
            elif dst_path.read_bytes() != src_path.read_bytes():
                errors.append(
                    f"Dogfood drift: .agents/skills/{skill}/{rel} differs from skills/{skill}/{rel} "
                    "(re-run self-sync)"
                )
        for rel in sorted(set(dst_files) - set(src_files)):
            errors.append(
                f"Dogfood drift: extra file .agents/skills/{skill}/{rel} not in skills/{skill}/ (re-run self-sync)"
            )


def cmd_check(repo_root: Path | None = None) -> int:
    root = (repo_root or REPO_ROOT).resolve()
    errors: list[str] = []

    manifest_path = root / "manifest.toml"
    manifest: dict = {}
    if not manifest_path.is_file():
        errors.append("Missing manifest.toml")
    else:
        try:
            manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except tomllib.TOMLDecodeError as exc:
            errors.append(f"Invalid manifest.toml: {exc}")

    repo_cfg = manifest.get("repo") if isinstance(manifest.get("repo"), dict) else {}
    version = str(repo_cfg.get("version") or "").strip()
    if not version or not SEMVER_RE.match(version):
        errors.append(f"manifest.toml [repo].version must be valid semver (got {version!r})")
    schema_ver = repo_cfg.get("schema_version")
    if schema_ver != 1:
        errors.append(f"manifest.toml [repo].schema_version must be 1 (got {schema_ver!r})")

    payload = manifest.get("payload") if isinstance(manifest.get("payload"), dict) else {}
    managed_skills = [str(s).strip() for s in (payload.get("skills") or []) if str(s).strip()]
    retired_skills = [str(s).strip() for s in (payload.get("retired_skills") or []) if str(s).strip()]
    migration_skill = str(payload.get("migration_skill") or "").strip()

    if not managed_skills:
        errors.append("manifest.toml [payload].skills must list at least one skill")
    overlap = set(managed_skills) & set(retired_skills)
    if overlap:
        errors.append(f"manifest.toml skill(s) listed in both skills and retired_skills: {sorted(overlap)}")

    # Check bootstrap/worklens-sync.cmd pins, reserved Git vars, and PortableGit SFX switches
    cmd_path = root / "bootstrap" / "worklens-sync.cmd"
    if not cmd_path.is_file():
        errors.append("Missing bootstrap/worklens-sync.cmd")
    else:
        cmd_text = cmd_path.read_text(encoding="utf-8-sig")
        banned_git_var = re.search(
            r'(?im)^\s*set\s+"?(GIT_DIR|GIT_WORK_TREE|GIT_INDEX_FILE|GIT_OBJECT_DIRECTORY|GIT_ALTERNATE_OBJECT_DIRECTORIES|GIT_COMMON_DIR)=',
            cmd_text,
        )
        if banned_git_var:
            errors.append(
                f"bootstrap/worklens-sync.cmd must not set Git-reserved env var {banned_git_var.group(1)}"
            )
        cmd_unwrapped = re.sub(r"\^\r*\n", "", cmd_text)
        sfx_invocations = re.findall(
            r'(?im)^\s*@?(?:call\s+)?("[^"\r\n]*(?:PORTABLE_GIT_SFX|\.7z\.exe)[^"\r\n]*"|\S*(?:PORTABLE_GIT_SFX|\.7z\.exe)\S*)([^\r\n]*)$',
            cmd_unwrapped,
        )
        allowed_sfx_re = re.compile(
            r'^(?:-y\s+(?:"-o%PORTABLE_GIT_DIR%"|-o"%PORTABLE_GIT_DIR%")|(?:"-o%PORTABLE_GIT_DIR%"|-o"%PORTABLE_GIT_DIR%")\s+-y)$',
            re.IGNORECASE,
        )
        if not sfx_invocations:
            errors.append("bootstrap/worklens-sync.cmd is missing a PortableGit SFX extraction invocation")
        else:
            for _exe, raw_args in sfx_invocations:
                if not allowed_sfx_re.match(raw_args.strip()):
                    errors.append(
                        "bootstrap/worklens-sync.cmd PortableGit SFX invocation must use only literal "
                        f'-y and "-o%PORTABLE_GIT_DIR%" (got {raw_args.strip()!r})'
                    )
        if manifest:
            tc = manifest.get("toolchain") if isinstance(manifest.get("toolchain"), dict) else {}
            raw_git_ver = str(tc.get("portable_git_version", "")).strip()
            checks = {
                "WORKLENS_UV_VERSION": str(tc.get("uv_version", "")).strip(),
                "WORKLENS_UV_SHA256": str(tc.get("uv_sha256", "")).strip(),
                "WORKLENS_PYTHON_VERSION": str(tc.get("python_version", "")).strip(),
                "WORKLENS_GIT_TAG": f"v{raw_git_ver}" if raw_git_ver else "",
                "WORKLENS_GIT_FILE_VER": str(tc.get("portable_git_file_version", "")).strip(),
                "WORKLENS_GIT_SHA256": str(tc.get("portable_git_sha256", "")).strip(),
                "WORKLENS_REPO_URL": str(repo_cfg.get("default_url", "")).strip(),
            }
            for var, expected in checks.items():
                if not expected:
                    errors.append(f"manifest.toml is missing required value for {var}")
                elif f'{var}={expected}"' not in cmd_text:
                    errors.append(f"bootstrap/worklens-sync.cmd {var} does not match manifest.toml ({expected})")

    # Check rules/agents-rules.md and LICENSE (exact case)
    rules_path = root / "rules" / "agents-rules.md"
    if not rules_path.is_file() or not rules_path.read_text(encoding="utf-8-sig").strip():
        errors.append("Missing or empty rules/agents-rules.md")

    lic_path = root / "LICENSE"
    if not lic_path.is_file() or "LICENSE" not in os.listdir(root) or not lic_path.read_text(encoding="utf-8-sig").strip():
        errors.append("Missing or empty LICENSE")

    # Check skills/ matches manifest.toml [payload].skills exactly
    skills_root = root / "skills"
    if not skills_root.is_dir():
        errors.append("Missing skills/ directory")
    else:
        actual_skills = sorted(p.name for p in skills_root.iterdir() if p.is_dir())
        if sorted(managed_skills) != actual_skills:
            errors.append(
                f"manifest.toml [payload].skills {sorted(managed_skills)} does not match skills/ {actual_skills}"
            )
        for skill in managed_skills:
            _check_skill_dir(skills_root / skill, skill, errors)

    # Check conditional migration skill under migration/
    if migration_skill:
        mig_dir = root / "migration" / migration_skill
        if not mig_dir.is_dir():
            errors.append(f"Missing conditional migration skill directory: migration/{migration_skill}")
        else:
            _check_skill_dir(mig_dir, migration_skill, errors)

    # Check no __pycache__ directories lingering in shipped skill payloads
    for check_dir in (root / "skills", root / "migration"):
        if check_dir.is_dir():
            for pyc in check_dir.rglob("__pycache__"):
                if pyc.is_dir():
                    errors.append(f"Lingering __pycache__ directory: {pyc.relative_to(root).as_posix()}")

    _check_dogfood_sync(root, managed_skills, errors)

    if errors:
        print("worklens check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"worklens check PASSED: v{version}, {len(managed_skills)} managed skills, "
        f"migration helper '{migration_skill}'."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass
    parser = argparse.ArgumentParser(description="Maintainer utilities for worklens.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="Validate manifest, skills, rules, bootstrap pins, and dogfood sync.")
    args = parser.parse_args(argv)
    if args.command == "check":
        return cmd_check()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
