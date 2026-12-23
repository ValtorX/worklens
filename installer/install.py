#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""Install, update, diagnose, migrate, or remove worklens in a target project.

Python 3.12+ standard library only — zero PyPI dependencies required at install time.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SUBCOMMANDS = frozenset({"bootstrap", "install", "update-all", "doctor", "uninstall"})
LOCAL_RULES_TARGETS = ("agents", "none")
SAFE_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

WORKLENS_START_RE = re.compile(
    r"^[ \t]*<!--\s*worklens:start(?:\s+v(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?))?\s*-->[ \t]*$",
    re.MULTILINE,
)
WORKLENS_END_MARKER = "<!-- worklens:end -->"
WORKLENS_END_RE = re.compile(r"^[ \t]*<!--\s*worklens:end\s*-->[ \t]*$", re.MULTILINE)

BMAD_AGENTS_START_RE = re.compile(r"^[ \t]*<!--\s*bmad-template:start\s*-->[ \t]*$", re.MULTILINE)
BMAD_AGENTS_END_RE = re.compile(r"^[ \t]*<!--\s*bmad-template:end\s*-->[ \t]*$", re.MULTILINE)
BMAD_CONTEXT_START_RE = re.compile(r"^[ \t]*<!--\s*bmad:context\s*-->[ \t]*\r?\n?", re.MULTILINE)
BMAD_CONTEXT_END_RE = re.compile(r"^[ \t]*<!--\s*/bmad:context\s*-->[ \t]*\r?\n?", re.MULTILINE)
BMAD_LEGACY_INSTRUCTIONS = Path(".github") / "instructions" / "bmad-template.instructions.md"

EXCLUDE_START_PREFIX = "# >>> worklens"
EXCLUDE_START_MARKER = "# >>> worklens (managed; do not edit manually)"
EXCLUDE_END_MARKER = "# <<< worklens"
BMAD_EXCLUDE_START_PREFIX = "# >>> bmad-template"
BMAD_EXCLUDE_END_MARKER = "# <<< bmad-template"


# --------------------------------------------------------------------------------------
# Semver & manifest helpers
# --------------------------------------------------------------------------------------


def parse_semver(version: str) -> tuple[int, int, int, tuple[str, ...]]:
    """Parse X.Y.Z[-prerelease] into a comparable tuple (stable > prerelease)."""
    cleaned = version.strip().lstrip("vV")
    base_and_pre = cleaned.split("+", 1)[0]
    if "-" in base_and_pre:
        core, pre = base_and_pre.split("-", 1)
        pre_parts = tuple(pre.split("."))
    else:
        core, pre_parts = base_and_pre, ()
    nums = core.split(".")
    if len(nums) != 3 or not all(part.isdigit() for part in nums):
        raise ValueError(f"Invalid semantic version: {version!r}")
    return (int(nums[0]), int(nums[1]), int(nums[2]), pre_parts)


def compare_versions(a: str, b: str) -> int:
    """Return -1 if a < b, 0 if equal, 1 if a > b (SemVer 2.0.0 precedence)."""
    ma, mia, pa, prea = parse_semver(a)
    mb, mib, pb, preb = parse_semver(b)
    if (ma, mia, pa) != (mb, mib, pb):
        return -1 if (ma, mia, pa) < (mb, mib, pb) else 1
    if not prea and not preb:
        return 0
    if not prea:
        return 1
    if not preb:
        return -1
    for xa, xb in zip(prea, preb):
        if xa == xb:
            continue
        if xa.isdigit() and xb.isdigit():
            return -1 if int(xa) < int(xb) else 1
        if xa.isdigit() != xb.isdigit():
            return -1 if xa.isdigit() else 1
        return -1 if xa < xb else 1
    if len(prea) == len(preb):
        return 0
    return -1 if len(prea) < len(preb) else 1


def load_manifest(template_root: Path) -> dict[str, Any]:
    manifest_path = template_root / "manifest.toml"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.toml not found at {manifest_path}")
    return tomllib.loads(manifest_path.read_text(encoding="utf-8-sig"))


def _validate_skill_name(name: str, field_label: str) -> str:
    cleaned = name.strip()
    if not cleaned or cleaned in {".", ".."} or not SAFE_SKILL_NAME_RE.fullmatch(cleaned):
        raise ValueError(f"manifest.toml {field_label} contains unsafe skill name: {name!r}")
    return cleaned


def manifest_version(manifest: dict[str, Any]) -> str:
    repo = manifest.get("repo") or {}
    schema_ver = repo.get("schema_version")
    if schema_ver is not None and schema_ver != 1:
        raise ValueError(f"Unsupported manifest.toml [repo].schema_version: {schema_ver!r}")
    ver = str(repo.get("version") or "").strip()
    if not ver:
        raise ValueError("manifest.toml [repo].version is required.")
    parse_semver(ver)
    return ver


def manifest_skills(manifest: dict[str, Any]) -> tuple[list[str], list[str], str]:
    payload = manifest.get("payload") or {}
    skills = [_validate_skill_name(str(s), "[payload].skills") for s in (payload.get("skills") or []) if str(s).strip()]
    retired = [
        _validate_skill_name(str(s), "[payload].retired_skills")
        for s in (payload.get("retired_skills") or [])
        if str(s).strip()
    ]
    raw_mig = str(payload.get("migration_skill") or "").strip() or "work-migrate-bmad"
    migration_skill = _validate_skill_name(raw_mig, "[payload].migration_skill")
    return skills, retired, migration_skill


# --------------------------------------------------------------------------------------
# Git & path helpers
# --------------------------------------------------------------------------------------


_GIT_REPO_ENV_VARS = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    }
)


def _clean_git_env() -> dict[str, str]:
    """Strip inherited Git repo-location overrides so `git -C <target>` always targets `<target>`."""
    return {k: v for k, v in os.environ.items() if k.upper() not in _GIT_REPO_ENV_VARS}


def run_git(target: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        return subprocess.run(
            [git, "-C", str(target), *args],
            env=_clean_git_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def is_git_repo(target: Path) -> bool:
    result = run_git(target, "rev-parse", "--is-inside-work-tree")
    return bool(result and result.returncode == 0 and result.stdout.strip() == "true")


def is_git_tracked(target: Path, rel_path: str) -> bool:
    pathspec = f":(icase){rel_path}" if sys.platform == "win32" else rel_path
    result = run_git(target, "ls-files", "--error-unmatch", pathspec)
    return bool(result and result.returncode == 0)


def has_any_tracked_files(target: Path, rel_paths: list[str]) -> bool:
    if not rel_paths or not is_git_repo(target):
        return False
    args = ["ls-files", "--", *rel_paths]
    result = run_git(target, *args)
    return bool(result and result.returncode == 0 and result.stdout.strip())


def has_ignored_untracked_files(target: Path, rel_paths: list[str]) -> bool:
    if not rel_paths or not is_git_repo(target):
        return False
    result = run_git(target, "ls-files", "--others", "--ignored", "--exclude-standard", "--", *rel_paths)
    return bool(result and result.returncode == 0 and result.stdout.strip())


def resolve_git_exclude_path(target: Path) -> Path | None:
    result = run_git(target, "rev-parse", "--git-path", "info/exclude")
    if not result or result.returncode != 0:
        return None
    raw = result.stdout.strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else (target / path).resolve()


def resolve_git_rel_prefix(target: Path) -> str:
    """Return target's POSIX path relative to the git repository toplevel, or '' if at root."""
    result = run_git(target, "rev-parse", "--show-toplevel")
    if not result or result.returncode != 0:
        return ""
    raw = result.stdout.strip()
    if not raw:
        return ""
    try:
        rel = target.resolve().relative_to(Path(raw).resolve()).as_posix()
        return "" if rel == "." else rel.strip("/")
    except ValueError:
        return ""


def default_cache_root() -> Path:
    env_override = os.environ.get("WORKLENS_CACHE_ROOT", "").strip()
    if env_override:
        return Path(env_override)
    return Path.home() / ".worklens"


def default_registry_path() -> Path:
    return default_cache_root() / "registry.json"


def default_backups_root() -> Path:
    return default_cache_root() / "backups"


def default_bin_dir() -> Path:
    env_override = os.environ.get("WORKLENS_BIN_DIR", "").strip()
    if env_override:
        path = Path(env_override)
        if not path.is_absolute():
            raise ValueError(f"WORKLENS_BIN_DIR must be an absolute path: {env_override!r}")
        return path
    return Path.home() / ".local" / "bin"


def _same_path(a: Path, b: Path) -> bool:
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def _quote_shell_path(path: Path) -> str:
    rendered = str(path)
    if os.name == "nt":
        if "$" in rendered or "`" in rendered:
            # PowerShell single-quoted literal avoids $var / backtick expansion inside double quotes.
            escaped = rendered.replace("'", "''")
            return f"'{escaped}'"
        if any(ch.isspace() or ch in "&|<>()^%;=,'\"" for ch in rendered):
            return f'"{rendered}"'
        return rendered
    return shlex.quote(rendered)


def _format_sync_cmd(path: Path) -> str:
    return f"worklens-sync {_quote_shell_path(path)}"


def _parse_worktree_porcelain(output: str, *, nul_delimited: bool) -> tuple[list[Path], list[Path]]:
    """Return `(live, offline)` non-bare, non-prunable worktree roots from `git worktree list --porcelain`.

    Offline means locked with unavailable files, e.g. on an unplugged drive. An unmounted drive can leave
    an empty folder behind, so a missing `.git` decides it.
    """
    tokens = output.split("\0") if nul_delimited else output.split("\n")
    live: list[Path] = []
    offline: list[Path] = []
    cur_path: str | None = None
    is_bare = False
    is_prunable = False
    is_locked = False

    def _flush() -> None:
        nonlocal cur_path, is_bare, is_prunable, is_locked
        if cur_path and not is_bare and not is_prunable:
            wt = Path(cur_path)
            if is_locked and not os.path.exists(wt / ".git"):
                offline.append(wt.resolve())
            elif wt.is_dir():
                live.append(wt.resolve())
        cur_path = None
        is_bare = False
        is_prunable = False
        is_locked = False

    for token in tokens:
        line = token if nul_delimited else token.rstrip("\r")
        if not line:
            _flush()
            continue
        if line.startswith("worktree "):
            if cur_path is not None:
                _flush()
            cur_path = line[len("worktree ") :]
        elif line == "bare":
            is_bare = True
        elif line == "prunable" or line.startswith("prunable "):
            is_prunable = True
        elif line == "locked" or line.startswith("locked "):
            is_locked = True
    _flush()
    return live, offline


def _list_worktree_roots(target: Path) -> tuple[list[Path], list[Path]]:
    """Return resolved `(live, offline)` worktree roots for `target`'s repo."""
    if not is_git_repo(target):
        return [], []
    result = run_git(target, "worktree", "list", "--porcelain", "-z")
    nul_delimited = True
    if not result or result.returncode != 0:
        result = run_git(target, "worktree", "list", "--porcelain")
        nul_delimited = False
    if not result or result.returncode != 0:
        return [], []
    live, offline = _parse_worktree_porcelain(result.stdout, nul_delimited=nul_delimited)
    roots: list[Path] = []
    for wt_root in live:
        if not any(_same_path(existing, wt_root) for existing in roots):
            roots.append(wt_root)
    return roots, offline


def _map_roots_to_siblings(roots: list[Path], target: Path, prefix: str) -> list[Path]:
    """Map worktree roots through `prefix`, excluding missing dirs, `target`, and duplicate paths."""
    siblings: list[Path] = []
    for wt_root in roots:
        sib_target = (wt_root / prefix) if prefix else wt_root
        if not sib_target.is_dir():
            continue
        if _same_path(sib_target, target):
            continue
        resolved = sib_target.resolve()
        if not any(_same_path(existing, resolved) for existing in siblings):
            siblings.append(resolved)
    return siblings


def list_sibling_worktrees(target: Path) -> tuple[list[Path], list[Path]]:
    """Return `(live, offline)` sibling worktree paths mapped to `target`'s repo-relative prefix."""
    live, offline = _list_worktree_roots(target)
    if not live and not offline:
        return [], []
    prefix = resolve_git_rel_prefix(target)
    return _map_roots_to_siblings(live, target, prefix), [root / prefix if prefix else root for root in offline]


def list_live_sibling_worktrees(target: Path) -> list[Path]:
    """Return resolved live sibling worktree paths mapped to `target`'s repo-relative prefix."""
    return list_sibling_worktrees(target)[0]


def _canonical_exclude_entries(skills: list[str], migration_skill: str) -> list[str]:
    return [*[f".agents/skills/{s}/" for s in skills], f".agents/skills/{migration_skill}/", "AGENTS.md"]


def _merge_exclude_entries(
    own: list[str], sibling: list[str], skills: list[str], migration_skill: str
) -> list[str]:
    """Combine exclude entries in deterministic canonical order."""
    combined = set(own) | set(sibling)
    ordered: list[str] = []
    for candidate in _canonical_exclude_entries(skills, migration_skill):
        if candidate in combined:
            ordered.append(candidate)
            combined.remove(candidate)
    ordered.extend(sorted(combined))
    return ordered


def _sibling_needed_exclude_entries(
    target: Path,
    skills: list[str],
    migration_skill: str,
    registry_path: Path,
    *,
    include_unregistered_disk: bool = True,
) -> tuple[list[str], list[Path]]:
    """Return `(exclude_entries, siblings_needing_excludes)` for sibling worktrees.

    Offline locked siblings cannot be inspected, so they keep the entries already present and never add any.
    """
    needed: set[str] = set()
    needing_siblings: list[Path] = []
    live, offline = list_sibling_worktrees(target)
    for sib in live:
        sib_reg = get_registered_project(registry_path, sib)
        sib_mode = str(sib_reg.get("mode")) if (sib_reg and sib_reg.get("mode") in {"committed", "local"}) else None
        if sib_mode == "committed":
            continue
        if sib_mode is None and not include_unregistered_disk:
            continue

        sib_entries: set[str] = set()
        sib_agents_dir = sib / ".agents"
        sib_skills_dir = sib_agents_dir / "skills"
        safe_skills_dir = (
            sib_skills_dir.is_dir()
            and not _is_link_or_junction(sib_agents_dir)
            and not _is_link_or_junction(sib_skills_dir)
        )
        if sib_mode == "local":
            sib_entries.update(f".agents/skills/{s}/" for s in skills)
        elif safe_skills_dir:
            for s in skills:
                s_dir = sib_skills_dir / s
                if s_dir.is_dir() and not _is_link_or_junction(s_dir) and not has_any_tracked_files(sib, [f".agents/skills/{s}"]):
                    sib_entries.add(f".agents/skills/{s}/")

        mig_dir = sib_skills_dir / migration_skill
        if (
            safe_skills_dir
            and mig_dir.is_dir()
            and not _is_link_or_junction(mig_dir)
            and not has_any_tracked_files(sib, [f".agents/skills/{migration_skill}"])
        ):
            sib_entries.add(f".agents/skills/{migration_skill}/")

        sib_local_rules = sib_reg.get("local_rules") if (sib_mode == "local" and sib_reg is not None) else None
        wants_agents_exclude = (
            sib_local_rules == "agents"
            or (sib_local_rules is None and has_worklens_agents_block(sib / "AGENTS.md"))
        )
        if wants_agents_exclude and not is_git_tracked(sib, "AGENTS.md"):
            sib_entries.add("AGENTS.md")

        if sib_entries:
            needed.update(sib_entries)
            needing_siblings.append(sib)

    present = _present_exclude_entries(target, _canonical_exclude_entries(skills, migration_skill)) if offline else set()
    for sib in offline:
        sib_reg = get_registered_project(registry_path, sib) or {}
        if sib_reg.get("mode") == "committed":
            continue
        kept = set(present)
        if sib_reg.get("mode") == "local" and sib_reg.get("local_rules") == "none":
            kept.discard("AGENTS.md")
        if kept:
            needed.update(kept)
            needing_siblings.append(sib)

    return _merge_exclude_entries([], list(needed), skills, migration_skill), needing_siblings


def find_unsynced_sibling_worktrees(
    target: Path,
    skills: list[str],
    registry_path: Path,
    *,
    expect_agents_block: bool,
) -> list[tuple[Path, str]]:
    """Return `(sibling_path, reason)` for live sibling worktrees missing managed skills or expected AGENTS.md block.

    Skips linked worktrees mounted at `<root>/docs/work` of any live worktree (records-only checkouts).
    """
    roots, _ = _list_worktree_roots(target)
    if not roots:
        return []
    prefix = resolve_git_rel_prefix(target)
    nested_docs_work = [root / "docs" / "work" for root in roots]
    if prefix:
        nested_docs_work.extend(root / prefix / "docs" / "work" for root in roots)

    filtered_roots = [
        wt_root
        for wt_root in roots
        if not any(_same_path(wt_root, docs_work) for docs_work in nested_docs_work)
    ]
    siblings = _map_roots_to_siblings(filtered_roots, target, prefix)

    unsynced: list[tuple[Path, str]] = []
    for sib in siblings:
        sib_agents_dir = sib / ".agents"
        sib_skills_dir = sib_agents_dir / "skills"
        safe_skills_dir = (
            sib_skills_dir.is_dir()
            and not _is_link_or_junction(sib_agents_dir)
            and not _is_link_or_junction(sib_skills_dir)
        )
        missing_skills = [
            s
            for s in skills
            if not (safe_skills_dir and not _is_link_or_junction(sib_skills_dir / s) and (sib_skills_dir / s / "SKILL.md").is_file())
        ]
        sib_reg = get_registered_project(registry_path, sib)
        sib_mode = str(sib_reg.get("mode")) if (sib_reg and sib_reg.get("mode") in {"committed", "local"}) else None
        if sib_mode == "committed":
            sib_expects_agents = True
        elif sib_mode == "local":
            sib_expects_agents = sib_reg.get("local_rules") != "none" if sib_reg is not None else True
        else:
            sib_expects_agents = expect_agents_block
        missing_agents = sib_expects_agents and not has_worklens_agents_block(sib / "AGENTS.md")

        reasons: list[str] = []
        if missing_skills:
            reasons.append(f"missing skill(s): {', '.join(missing_skills)}")
        if missing_agents:
            reasons.append("missing AGENTS.md worklens block")
        if reasons:
            unsynced.append((sib, "; ".join(reasons)))
    return unsynced


def is_installed_invocation(invoked_script: Path | None) -> bool:
    if invoked_script is None:
        return True
    installed_path = default_bin_dir() / "worklens-sync.cmd"
    return _same_path(invoked_script, installed_path)


# --------------------------------------------------------------------------------------
# Machine-local registry (zero tracked state files in target repos)
# --------------------------------------------------------------------------------------


def load_json_file(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid registry {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict):
        raise ValueError(f"Invalid registry structure in {path}")
    for key, entry in data.get("projects", {}).items():
        if not Path(key).is_absolute() or not isinstance(entry, dict):
            raise ValueError(f"Invalid project entry in {path}")
        # Migration checkpoints can precede the first completed installation.
        if "mode" in entry and entry["mode"] not in ("committed", "local"):
            raise ValueError(f"Invalid project mode in {path}")
    return data


def write_json_file(path: Path, data: dict[str, Any]) -> None:
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    _atomic_write_bytes(path, text.encode("utf-8"))


def get_registered_project(registry_path: Path, target: Path) -> dict[str, Any] | None:
    registry = load_json_file(registry_path)
    projects = registry.get("projects")
    if not isinstance(projects, dict):
        return None
    resolved = str(target.resolve())
    for key, meta in projects.items():
        if key.lower() == resolved.lower() and isinstance(meta, dict):
            return meta
    return None


def record_migration_checkpoint(
    registry_path: Path,
    target: Path,
    *,
    backup_dir: str | None = None,
    backup_has_custom: bool = True,
    cleanup_backup: str | None = None,
    pending_helper: bool | None = None,
    preserved_bmad_skills: list[str] | None = None,
) -> None:
    """Persist BMad migration backup path, ownership memory, and helper state atomically before destructive steps."""
    registry = load_json_file(registry_path)
    projects = registry.get("projects")
    if not isinstance(projects, dict):
        projects = {}
    key = str(target.resolve())
    prev: dict[str, Any] = {}
    for existing_key in [k for k in projects if k.lower() == key.lower()]:
        if isinstance(projects[existing_key], dict):
            prev = dict(projects[existing_key])
        if existing_key != key:
            projects.pop(existing_key, None)
    if backup_dir is not None:
        existing_backup = prev.get("last_bmad_backup")
        if backup_has_custom or not existing_backup:
            prev["last_bmad_backup"] = backup_dir
        else:
            prev["last_bmad_skills_backup"] = backup_dir
    if cleanup_backup:
        prev["last_bmad_cleanup_backup"] = cleanup_backup
    if pending_helper is True:
        prev["pending_bmad_helper"] = True
    elif pending_helper is False:
        prev.pop("pending_bmad_helper", None)
    if preserved_bmad_skills:
        existing_preserved = prev.get("preserved_bmad_skills")
        merged = {s.lower() for s in existing_preserved if isinstance(s, str)} if isinstance(existing_preserved, list) else set()
        merged.update(s.lower() for s in preserved_bmad_skills if s)
        prev["preserved_bmad_skills"] = sorted(merged)
    projects[key] = prev
    registry["projects"] = projects
    write_json_file(registry_path, registry)


def register_project(
    registry_path: Path,
    target: Path,
    mode: str,
    version: str,
    *,
    local_rules: str | None = None,
    last_bmad_backup: str | None = None,
    backup_has_custom: bool = True,
    clear_pending_helper: bool = False,
) -> None:
    registry = load_json_file(registry_path)
    projects = registry.get("projects")
    if not isinstance(projects, dict):
        projects = {}
    key = str(target.resolve())
    prev: dict[str, Any] = {}
    for existing_key in [k for k in projects if k.lower() == key.lower()]:
        if isinstance(projects[existing_key], dict):
            prev = dict(projects[existing_key])
        if existing_key != key:
            projects.pop(existing_key, None)
    entry: dict[str, Any] = {
        **prev,
        "mode": mode,
        "version": version,
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    if local_rules is not None:
        entry["local_rules"] = local_rules
    elif mode == "committed":
        entry.pop("local_rules", None)
    if last_bmad_backup is not None:
        if backup_has_custom or not prev.get("last_bmad_backup"):
            entry["last_bmad_backup"] = last_bmad_backup
        else:
            entry["last_bmad_skills_backup"] = last_bmad_backup
    if clear_pending_helper:
        entry.pop("pending_bmad_helper", None)
    projects[key] = entry
    registry["projects"] = projects
    write_json_file(registry_path, registry)


def unregister_project(registry_path: Path, target: Path) -> None:
    registry = load_json_file(registry_path)
    projects = registry.get("projects")
    if not isinstance(projects, dict):
        return
    resolved = str(target.resolve())
    to_remove = [k for k in projects if k.lower() == resolved.lower()]
    if not to_remove:
        return
    for k in to_remove:
        projects.pop(k, None)
    registry["projects"] = projects
    write_json_file(registry_path, registry)


# --------------------------------------------------------------------------------------
# File & marker helpers
# --------------------------------------------------------------------------------------


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _read_text_preserve_format(path: Path) -> tuple[str, bool, str]:
    raw = path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3:].decode("utf-8") if has_bom else raw.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), has_bom, eol


def _write_text_preserve_format(path: Path, text_lf: str, has_bom: bool, eol: str) -> None:
    rendered = text_lf.replace("\r\n", "\n").replace("\n", eol)
    data = (b"\xef\xbb\xbf" if has_bom else b"") + rendered.encode("utf-8")
    _atomic_write_bytes(path, data)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _is_link_or_junction(path: Path) -> bool:
    return path.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(path))


def _remove_path_safe(path: Path) -> None:
    """Remove a file, symlink, NTFS junction, or directory cleanly on Windows and POSIX."""
    if not path.exists() and not _is_link_or_junction(path):
        return
    if _is_link_or_junction(path):
        try:
            path.unlink()
        except OSError:
            path.rmdir()
        return
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def _assert_no_escaping_links(root: Path) -> None:
    """Reject symlinks/junctions inside `root` so copytree never dereferences files outside `root`."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in [*dirnames, *filenames]:
            entry = base / name
            if _is_link_or_junction(entry):
                raise RuntimeError(f"Refusing to follow symlink or junction inside {root}: {entry}")


def _assert_confined_path(target: Path, *rel_parts: str) -> Path:
    """Verify every component along `target / rel_parts` is non-symlink/junction and stays inside `target`."""
    target_resolved = target.resolve()
    cur = target
    for part in rel_parts:
        if not part or part in {".", ".."} or Path(part).is_absolute() or Path(part).parts != (part,):
            raise ValueError(f"Unsafe relative path component: {part!r}")
        cur = cur / part
        if _is_link_or_junction(cur):
            raise ValueError(f"Refusing to traverse symlink or junction at {cur}")
        if cur.exists():
            try:
                cur.resolve().relative_to(target_resolved)
            except ValueError:
                raise ValueError(f"Path escape rejected: {cur} resolves outside {target}") from None
    return cur


def _assert_child_within(target: Path, parent: Path, child_name: str) -> Path:
    """Validate `child_name` lexically inside a confined `parent` without dereferencing a leaf symlink/junction."""
    if not child_name or child_name in {".", ".."} or Path(child_name).is_absolute() or Path(child_name).parts != (child_name,):
        raise ValueError(f"Unsafe child name: {child_name!r}")
    rel_parent = parent.relative_to(target)
    _assert_confined_path(target, *rel_parent.parts)
    parent_norm = Path(os.path.normpath(str(parent)))
    candidate = Path(os.path.normpath(str(parent_norm / child_name)))
    if candidate.parent != parent_norm:
        raise ValueError(f"Path escape rejected for '{child_name}' under {parent}")
    return parent / child_name


def sync_directory(src: Path, dst: Path) -> None:
    """Replace `dst` cleanly with the contents of `src` (excluding __pycache__ / *.pyc)."""
    if not src.is_dir() or _is_link_or_junction(src):
        raise FileNotFoundError(f"Source directory not found: {src}")
    _assert_no_escaping_links(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    stage = dst.parent / f".{dst.name}.new-{os.getpid()}"
    backup = dst.parent / f".{dst.name}.old-{os.getpid()}"
    _remove_path_safe(stage)
    _remove_path_safe(backup)
    shutil.copytree(src, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    try:
        if dst.exists() or _is_link_or_junction(dst):
            dst.rename(backup)
        stage.rename(dst)
    except BaseException:
        if not (dst.exists() or _is_link_or_junction(dst)) and (backup.exists() or _is_link_or_junction(backup)):
            backup.rename(dst)
        try:
            _remove_path_safe(stage)
        except OSError:
            pass
        raise
    else:
        try:
            _remove_path_safe(backup)
        except OSError:
            pass


def install_shim(template_root: Path) -> Path:
    """Install/update CRLF-normalized worklens-sync.cmd into default_bin_dir()."""
    src = template_root / "bootstrap" / "worklens-sync.cmd"
    if not src.is_file():
        raise FileNotFoundError(f"Bootstrapper script not found: {src}")
    dest_dir = default_bin_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "worklens-sync.cmd"
    raw = src.read_text(encoding="utf-8-sig")
    crlf = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    _atomic_write_bytes(dest, crlf.encode("utf-8"))
    return dest


# --------------------------------------------------------------------------------------
# AGENTS.md managed block + versioned downgrade protection
# --------------------------------------------------------------------------------------


def read_installed_agents_version(agents_path: Path) -> str | None:
    """Return the version string inside `<!-- worklens:start vX.Y.Z -->`, or None if absent."""
    if not agents_path.is_file():
        return None
    text = agents_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    match = WORKLENS_START_RE.search(text)
    if not match:
        return None
    return match.group(1) or None


def has_worklens_agents_block(agents_path: Path) -> bool:
    if _is_link_or_junction(agents_path) or not agents_path.is_file():
        return False
    try:
        text = agents_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, UnicodeError):
        return False
    start_m = WORKLENS_START_RE.search(text)
    return bool(start_m and WORKLENS_END_RE.search(text, start_m.end()))


def check_version_downgrade(target: Path, new_version: str, *, force: bool = False) -> tuple[bool, str | None]:
    """Check AGENTS.md marker version; returns (ok, error_message)."""
    installed = read_installed_agents_version(target / "AGENTS.md")
    if installed is None:
        return True, None
    try:
        cmp_val = compare_versions(new_version, installed)
    except ValueError:
        return True, None
    if cmp_val < 0 and not force:
        return (
            False,
            f"Refusing to downgrade {target / 'AGENTS.md'} from v{installed} to v{new_version}. "
            "Update your worklens cache or pass --force to override.",
        )
    return True, None


def _find_unique_marker_pair(
    text_lf: str,
    start_re: re.Pattern[str],
    end_re: re.Pattern[str],
    label: str,
) -> tuple[re.Match[str] | None, re.Match[str] | None]:
    """Return (start, end) for a single valid marker pair, (None, None) if absent, or raise ValueError."""
    starts = list(start_re.finditer(text_lf))
    ends = list(end_re.finditer(text_lf))
    if not starts and not ends:
        return None, None
    if len(starts) == 1 and len(ends) == 1 and starts[0].end() <= ends[0].start():
        return starts[0], ends[0]
    raise ValueError(
        f"Malformed {label} marker block: found {len(starts)} start marker(s) and {len(ends)} end marker(s)."
    )


def upsert_agents_block(agents_path: Path, rules_content: str, version: str) -> None:
    """Insert or replace the standalone `<!-- worklens:start vX.Y.Z -->` ... `<!-- worklens:end -->` block."""
    if _is_link_or_junction(agents_path):
        raise ValueError(f"Refusing to read or overwrite symlink/junction at {agents_path}")
    block = f"<!-- worklens:start v{version} -->\n{rules_content.strip()}\n{WORKLENS_END_MARKER}"
    if agents_path.is_file():
        text_lf, has_bom, eol = _read_text_preserve_format(agents_path)
        start_match, end_match = _find_unique_marker_pair(
            text_lf, WORKLENS_START_RE, WORKLENS_END_RE, f"worklens ({agents_path})"
        )
        if start_match and end_match:
            new_text = text_lf[: start_match.start()] + block + text_lf[end_match.end() :]
        else:
            new_text = (text_lf.rstrip("\n") + "\n\n" + block + "\n") if text_lf.strip() else (block + "\n")
        if not new_text.endswith("\n"):
            new_text += "\n"
        _write_text_preserve_format(agents_path, new_text, has_bom, eol)
    else:
        _write_text_preserve_format(agents_path, block + "\n", False, "\n")


def _strip_marker_block(
    text_lf: str, start_re: re.Pattern[str], end_re: re.Pattern[str], label: str = "managed"
) -> tuple[str, bool]:
    start_match, end_match = _find_unique_marker_pair(text_lf, start_re, end_re, label)
    if not start_match or not end_match:
        return text_lf, False
    before = text_lf[: start_match.start()].rstrip("\n")
    after = text_lf[end_match.end() :].lstrip("\n")
    if before and after:
        remaining = before + "\n\n" + after
    elif before:
        remaining = before + "\n"
    elif after:
        remaining = after
    else:
        remaining = ""
    return remaining, True


def remove_agents_block(agents_path: Path) -> bool:
    """Remove worklens managed block from AGENTS.md (deletes file if empty). Returns True if changed."""
    if _is_link_or_junction(agents_path):
        raise ValueError(f"Refusing to modify symlink/junction at {agents_path}")
    if not agents_path.is_file():
        return False
    text_lf, has_bom, eol = _read_text_preserve_format(agents_path)
    remaining, changed = _strip_marker_block(
        text_lf, WORKLENS_START_RE, WORKLENS_END_RE, f"worklens ({agents_path})"
    )
    if not changed:
        return False
    if not remaining.strip():
        agents_path.unlink()
    else:
        if not remaining.endswith("\n"):
            remaining += "\n"
        _write_text_preserve_format(agents_path, remaining, has_bom, eol)
    return True


# --------------------------------------------------------------------------------------
# .git/info/exclude management (local mode; NEVER touches .claude)
# --------------------------------------------------------------------------------------


def _exclude_markers_for_target(target: Path) -> tuple[str, str]:
    """Return project-scoped start/end exclude markers so monorepo siblings do not clobber each other."""
    prefix = resolve_git_rel_prefix(target)
    if not prefix:
        return EXCLUDE_START_MARKER, EXCLUDE_END_MARKER
    return (
        f"# >>> worklens [{prefix}] (managed; do not edit manually)",
        f"# <<< worklens [{prefix}]",
    )


def _escape_gitignore_path(rel_path: str) -> str:
    """Escape Git ignore glob metacharacters in literal project path components."""
    escaped = re.sub(r"([\\*?\[\]])", r"\\\1", rel_path)
    if escaped.startswith(("#", "!")):
        escaped = "\\" + escaped
    return escaped


def _remove_exclude_block(
    text_lf: str, start_match_str: str, end_marker: str, *, exact_start: bool = False
) -> tuple[str, bool]:
    lines = text_lf.splitlines()
    out: list[str] = []
    in_block = False
    removed = False
    for line in lines:
        stripped = line.strip()
        is_start = (stripped == start_match_str) if exact_start else stripped.startswith(start_match_str)
        if not in_block and is_start:
            in_block = True
            removed = True
            continue
        if in_block:
            if stripped == end_marker:
                in_block = False
            elif exact_start and (
                stripped.startswith(EXCLUDE_START_PREFIX) or stripped.startswith("# <<< worklens")
            ):
                raise ValueError(
                    f"Malformed .git/info/exclude block: overlapping worklens marker '{stripped}' "
                    f"found before closing '{end_marker}'."
                )
            continue
        out.append(line)
    if in_block:
        raise ValueError(
            f"Malformed .git/info/exclude block: found '{start_match_str}' without closing '{end_marker}'."
        )
    if not removed:
        return text_lf, False
    cleaned = "\n".join(out).rstrip("\n")
    return (cleaned + "\n") if cleaned else "", True


def has_worklens_exclude_block(target: Path) -> bool:
    exclude_path = resolve_git_exclude_path(target)
    if exclude_path is None or not exclude_path.is_file():
        return False
    start_marker, end_marker = _exclude_markers_for_target(target)
    lines = [line.strip() for line in exclude_path.read_text(encoding="utf-8-sig").splitlines()]
    return start_marker in lines and end_marker in lines


def _scope_exclude_entries(target: Path, entries: list[str]) -> list[str]:
    """Return `entries` as anchored, escaped exclude lines below `target`'s repo-relative prefix."""
    prefix = resolve_git_rel_prefix(target)
    base = f"/{_escape_gitignore_path(prefix)}/" if prefix else "/"
    return [base + _escape_gitignore_path(e.lstrip("/")) for e in entries]


def _present_exclude_entries(target: Path, entries: list[str]) -> set[str]:
    """Return those of `entries` that this project's worklens exclude block(s) currently hold."""
    exclude_path = resolve_git_exclude_path(target)
    if exclude_path is None or not exclude_path.is_file():
        return set()
    start_marker, end_marker = _exclude_markers_for_target(target)
    held: set[str] = set()
    in_block = False
    for line in exclude_path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if stripped in (start_marker, end_marker):
            in_block = stripped == start_marker
        elif in_block:
            held.add(stripped)
    return {e for e, scoped in zip(entries, _scope_exclude_entries(target, entries)) if scoped in held}


def update_git_exclude(target: Path, entries: list[str]) -> bool:
    """Write or remove this project's worklens block in `.git/info/exclude`. Never touches `.claude`."""
    exclude_path = resolve_git_exclude_path(target)
    if exclude_path is None:
        return False
    if exclude_path.is_file():
        text_lf, has_bom, eol = _read_text_preserve_format(exclude_path)
    else:
        if not entries:
            return False
        text_lf, has_bom, eol = "", False, "\n"

    start_marker, end_marker = _exclude_markers_for_target(target)
    base, _ = _remove_exclude_block(text_lf, start_marker, end_marker, exact_start=True)
    if not entries:
        if base == text_lf:
            return False
        _write_text_preserve_format(exclude_path, base, has_bom, eol)
        return True

    block = "\n".join([start_marker, *_scope_exclude_entries(target, entries), end_marker]) + "\n"
    new_text = (base.rstrip("\n") + "\n\n" + block) if base.strip() else block
    if new_text == text_lf:
        return False
    _write_text_preserve_format(exclude_path, new_text, has_bom, eol)
    return True


# --------------------------------------------------------------------------------------
# Automatic BMad Detection & Verified External-Backup Migration
# --------------------------------------------------------------------------------------


def _read_bmad_managed_skills(target: Path) -> set[str] | None:
    """Return authoritative managed skill names from `_bmad/.bmad-template-state.json`.

    Returns `None` only when the state file is absent. Raises `ValueError` when the file exists
    but is unreadable, invalid JSON, or missing a valid `managed_skills`/`skills` list so
    migration stops instead of falling back to prefix deletion.
    """
    state_path = target / "_bmad" / ".bmad-template-state.json"
    if not state_path.exists() and not _is_link_or_junction(state_path):
        return None
    if _is_link_or_junction(state_path) or not state_path.is_file():
        raise ValueError(
            f"Invalid BMad skill inventory at {state_path}; repair or remove it before migrating."
        )
    try:
        data = json.loads(state_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Invalid BMad skill inventory at {state_path} ({exc}); repair or remove it before migrating."
        ) from exc
    if not isinstance(data, dict):
        raise ValueError(
            f"Invalid BMad skill inventory at {state_path}; expected a JSON object. Repair or remove it before migrating."
        )
    for key in ("managed_skills", "skills"):
        raw = data.get(key)
        if isinstance(raw, list) and all(isinstance(x, str) for x in raw):
            return {x.strip().lower() for x in raw if x.strip()}
    raise ValueError(
        f"Invalid BMad skill inventory at {state_path}; missing valid 'managed_skills' list. Repair or remove it before migrating."
    )


def _preserved_bmad_skills_from_reg(reg: dict[str, Any] | None) -> set[str]:
    if not reg:
        return set()
    raw = reg.get("preserved_bmad_skills")
    if not isinstance(raw, list):
        return set()
    return {x.strip().lower() for x in raw if isinstance(x, str) and x.strip()}


def _untracked_bmad_trees(target: Path, *, runtime_only: bool = False) -> bool:
    paths = ["_bmad"] if runtime_only else ["_bmad", "_bmad-output"]
    if sys.platform == "win32":
        paths = [f":(icase){path}" for path in paths]
    result = run_git(target, "ls-files", "-z", "--", *paths)
    if result is None or result.returncode:
        raise ValueError("Cannot verify Git tracking for BMad remnants. Check repository access and retry.")
    return not result.stdout


def _entry_signature(path: Path) -> tuple[int, ...]:
    # Reading directories can change their access time.
    info = path.lstat()
    return info.st_mode, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _custom_needs_helper(custom: Path, cleanup: bool) -> bool:
    for path in custom.rglob("*"):
        if not path.is_file():
            continue
        if not cleanup:
            return True
        if path.name == ".gitignore" or path.name.endswith(".pyc"):
            continue
        if path.parent == custom and (path.name == "config.toml" or path.name.endswith(".user.toml")):
            continue
        return True
    return False


def _check_local_runtime(root: Path) -> None:
    """Only custom preferences and rendered caches are expected after a pull."""
    pending = [root]
    while pending:
        for entry in pending.pop().iterdir():
            if (entry.name.lower() == ".git" or _is_link_or_junction(entry)
                    or (entry.parent == root and entry.name not in {"custom", "render"})):
                raise ValueError(f"Unexpected local BMad content. Preserve it outside _bmad/ first: {entry}")
            if entry.is_dir():
                pending.append(entry)
            elif not entry.is_file() or entry.parent == root:
                raise ValueError(f"Unexpected local BMad entry: {entry}")


def _disposable_output(target: Path) -> dict[Path, tuple[int, ...]] | None:
    """Inventory real directories and bytecode only. Never follow a link or skip scan errors."""
    root = target / "_bmad-output"
    inventory = {}
    pending = [root]
    try:
        while pending:
            path = pending.pop()
            info = _entry_signature(path)
            if path.name.lower() == ".git" or _is_link_or_junction(path):
                return None
            if stat.S_ISDIR(info[0]):
                pending.extend(path.iterdir())
            elif path == root or not stat.S_ISREG(info[0]) or not path.name.endswith(".pyc"):
                return None
            inventory[path] = info
    except OSError:
        return None
    return inventory


def _remove_disposable_output(target: Path, original: dict[Path, tuple[int, ...]]) -> None:
    # Recheck after consent and backup. Never recursively remove an uninspected new entry.
    if not _untracked_bmad_trees(target) or _disposable_output(target) != original:
        raise ValueError("Left _bmad-output/ intact. Contents or Git status changed. Re-run worklens-sync.")
    for path, info in reversed(original.items()):
        _assert_confined_path(target, *path.relative_to(target).parts)
        if stat.S_ISDIR(info[0]):
            path.rmdir()
        elif _entry_signature(path) == info:
            path.unlink()
        else:
            raise ValueError(f"Refusing to remove changed file: {path}")
    print("  [cleanup] Removed disposable _bmad-output/")


def _sibling_needs_bmad_exclude(target: Path) -> bool:
    # An offline locked sibling cannot be inspected, so assume it still has a runtime.
    # A runtime can be temporarily renamed during backup or left quarantined for recovery.
    live, offline = list_sibling_worktrees(target)
    return bool(offline) or any(
        (sibling / "_bmad").is_dir() or any(sibling.glob("._bmad.migrating-*")) for sibling in live
    )


RETAINED_OUTPUT_GUIDANCE = (
    "Untracked _bmad-output/ needs review. Run worklens-sync --from-bmad to install the migration helper. "
    "The installer will leave this content intact."
)


def detect_bmad_presence(target: Path, *, preserved_skills: set[str] | None = None) -> dict[str, Any]:
    """Scan target repository for BMad runtime artifacts without modifying anything."""
    bmad_dir = target / "_bmad"
    bmad_custom_dir = bmad_dir / "custom"
    bmad_output_dir = target / "_bmad-output"
    has_output = _is_link_or_junction(bmad_output_dir) or bmad_output_dir.exists()
    bmad_output_nested_git = not _is_link_or_junction(bmad_output_dir) and (bmad_output_dir / ".git").exists()

    preserved_lower = {s.lower() for s in (preserved_skills or set())}
    bmad_state_error: str | None = None
    state_managed: set[str] | None = None
    try:
        state_managed = _read_bmad_managed_skills(target)
    except ValueError as exc:
        bmad_state_error = str(exc)

    skills_dir = target / ".agents" / "skills"
    bmad_skills: list[str] = []
    preserved_bmad_skills: list[str] = []
    if (
        bmad_state_error is None
        and skills_dir.is_dir()
        and not _is_link_or_junction(target / ".agents")
        and not _is_link_or_junction(skills_dir)
    ):
        for entry in sorted(skills_dir.iterdir()):
            if not (entry.is_dir() or _is_link_or_junction(entry)):
                continue
            low = entry.name.lower()
            is_bmad_prefix = low.startswith("bmad") or low.startswith("bmod-")
            if state_managed is not None:
                if low in state_managed:
                    bmad_skills.append(entry.name)
                elif is_bmad_prefix:
                    preserved_bmad_skills.append(entry.name)
            elif is_bmad_prefix and low not in preserved_lower:
                bmad_skills.append(entry.name)

    agents_path = target / "AGENTS.md"
    has_bmad_agents = False
    has_bmad_context = False
    if agents_path.is_file():
        text = agents_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        has_bmad_agents = bool(BMAD_AGENTS_START_RE.search(text))
        has_bmad_context = bool(BMAD_CONTEXT_START_RE.search(text))

    exclude_path = resolve_git_exclude_path(target)
    exclude_snapshot = None
    if exclude_path and exclude_path.is_file():
        exclude_snapshot = _read_text_preserve_format(exclude_path)
    has_bmad_exclude = exclude_snapshot is not None and BMAD_EXCLUDE_START_PREFIX in exclude_snapshot[0]

    has_legacy_instructions = (target / BMAD_LEGACY_INSTRUCTIONS).is_file()

    # Linked worktrees share info/exclude. Leave the block to the last runtime owner.
    shared_exclude = has_bmad_exclude and _sibling_needs_bmad_exclude(target)
    if shared_exclude:
        has_bmad_exclude = False

    disposable = None
    local_cleanup = False
    local_runtime = False
    retained_output = False
    if (
        (bmad_dir.is_dir() or has_output or has_bmad_exclude)
        and not (bmad_state_error or state_managed is not None or bmad_skills or has_bmad_agents
                 or has_bmad_context or has_legacy_instructions)
        and has_worklens_agents_block(agents_path)
        and is_git_repo(target)
    ):
        if _untracked_bmad_trees(target):
            disposable = _disposable_output(target) if has_output else None
            local_cleanup = bool(disposable) or bmad_dir.is_dir() or has_bmad_exclude
            retained_output = has_output and not local_cleanup
        elif bmad_dir.is_dir():
            # Tracked output requires migration handling, but the runtime can still be local.
            local_runtime = _untracked_bmad_trees(target, runtime_only=True)

    detected = local_cleanup or any(
        (
            bmad_dir.is_dir(),
            bmad_state_error is not None,
            bool(bmad_skills),
            has_bmad_agents,
            has_bmad_context,
            has_bmad_exclude,
            has_legacy_instructions,
        )
    )
    return {
        "detected": detected,
        "has_bmad_dir": bmad_dir.is_dir(),
        "has_bmad_custom": bmad_custom_dir.is_dir(),
        "has_bmad_output": has_output,
        "local_cleanup": local_cleanup,
        "local_runtime": local_runtime,
        "shared_exclude": shared_exclude,
        "exclude_snapshot": exclude_snapshot,
        "retained_output": retained_output,
        "disposable_output": disposable,
        "output_needs_helper": has_output and disposable is None,
        "bmad_output_nested_git": bmad_output_nested_git,
        "bmad_skills": bmad_skills,
        "preserved_bmad_skills": preserved_bmad_skills,
        "bmad_skills_from_state": state_managed is not None,
        "bmad_state_error": bmad_state_error,
        "has_bmad_agents": has_bmad_agents,
        "has_bmad_context": has_bmad_context,
        "has_bmad_exclude": has_bmad_exclude,
        "has_legacy_instructions": has_legacy_instructions,
    }


def _allocate_external_backup_dir(target: Path) -> Path:
    """Create a unique external backup directory strictly outside `target`."""
    root = default_backups_root()
    target_resolved = target.resolve()
    root_resolved = root.resolve()
    try:
        root_resolved.relative_to(target_resolved)
    except ValueError:
        pass
    else:
        raise ValueError(
            f"Refusing to place BMad backup inside target repository ({root_resolved} is inside {target_resolved}). "
            "Point WORKLENS_CACHE_ROOT outside the repository."
        )
    root.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^0-9A-Za-z._-]+", "-", target_resolved.name).strip("-") or "repo"
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_dir = root / f"{safe_name}-{stamp}"
    counter = 1
    while backup_dir.exists():
        backup_dir = root / f"{safe_name}-{stamp}-{counter}"
        counter += 1
    return backup_dir


def _copy_and_verify_tree(src_dir: Path, dst_dir: Path) -> int:
    """Copy `src_dir` to `dst_dir` and verify 100% file-set, size, and SHA-256 parity. Returns file count."""
    _assert_no_escaping_links(src_dir)
    shutil.copytree(src_dir, dst_dir)
    src_files = sorted(p for p in src_dir.rglob("*") if p.is_file())
    dst_files = sorted(p for p in dst_dir.rglob("*") if p.is_file())
    src_rels = [p.relative_to(src_dir) for p in src_files]
    dst_rels = [p.relative_to(dst_dir) for p in dst_files]
    if src_rels != dst_rels:
        raise RuntimeError(f"Backup verification failed: file set mismatch for {src_dir}")
    for rel in src_rels:
        s_file = src_dir / rel
        d_file = dst_dir / rel
        if s_file.stat().st_size != d_file.stat().st_size:
            raise RuntimeError(f"Backup verification failed: size mismatch for {rel}")
        if _file_sha256(s_file) != _file_sha256(d_file):
            raise RuntimeError(f"Backup verification failed: SHA-256 mismatch for {rel}")
    return len(src_files)


def backup_and_verify_bmad_custom(target: Path, *, src_custom: Path | None = None) -> Path | None:
    """Mandatorily copy all of `_bmad/custom/` to an external backup dir and verify every file's SHA-256."""
    source = src_custom if src_custom is not None else _assert_confined_path(target, "_bmad", "custom")
    if not source.is_dir():
        return None
    backup_dir = _allocate_external_backup_dir(target)
    _copy_and_verify_tree(source, backup_dir / "custom")
    return backup_dir


def _allocate_quarantine_dir(target: Path) -> Path:
    """Allocate a fresh non-existing quarantine path in `target` without deleting prior quarantines."""
    base = f"._bmad.migrating-{os.getpid()}"
    candidate = target / base
    counter = 1
    while candidate.exists() or _is_link_or_junction(candidate):
        candidate = target / f"{base}-{counter}"
        counter += 1
    return candidate


def migrate_from_bmad(
    target: Path,
    template_root: Path,
    migration_skill: str,
    bmad_info: dict[str, Any],
    registry_path: Path,
) -> tuple[str | None, bool, bool]:
    """Execute safe BMad -> worklens runtime migration and consented local cleanup.

    Returns `(backup_dir_or_None, backup_has_custom, helper_installed)`.
    Validates inventory, markers, confinement, and required helper source before any destructive step;
    atomically quarantines `_bmad/` and keeps rollback active through checkpoint publication.
    """
    # Preflight validations BEFORE any quarantine or destructive step
    if bmad_info.get("bmad_state_error"):
        raise ValueError(str(bmad_info["bmad_state_error"]))

    agents_path = _assert_confined_path(target, "AGENTS.md")
    agents_lf = ""
    if agents_path.is_file():
        agents_lf, _, _ = _read_text_preserve_format(agents_path)
        _find_unique_marker_pair(
            agents_lf, BMAD_AGENTS_START_RE, BMAD_AGENTS_END_RE, f"bmad-template ({agents_path})"
        )

    exclude_path = resolve_git_exclude_path(target)
    if bmad_info["has_bmad_exclude"] and exclude_path and exclude_path.is_file():
        ex_lf_pre, _, _ = _read_text_preserve_format(exclude_path)
        _remove_exclude_block(ex_lf_pre, BMAD_EXCLUDE_START_PREFIX, BMAD_EXCLUDE_END_MARKER)

    bmad_dir = _assert_confined_path(target, "_bmad")
    skills_dir = _assert_confined_path(target, ".agents", "skills")

    backup_dir: Path | None = None
    backup_has_custom = False
    cleanup = bmad_info["local_cleanup"]
    if cleanup:
        if not _find_unique_marker_pair(
            agents_lf, WORKLENS_START_RE, WORKLENS_END_RE, str(agents_path)
        )[0]:
            raise ValueError("Missing Worklens block. Re-run worklens-sync.")
        if not _untracked_bmad_trees(target) or bmad_dir.is_dir() != bmad_info["has_bmad_dir"]:
            raise ValueError("Cannot confirm untracked BMad remnants. Re-run worklens-sync.")
    if (cleanup or bmad_info["local_runtime"]) and bmad_dir.is_dir():
        _check_local_runtime(bmad_dir)
    cleanup_backup = None
    has_custom_files = False
    quarantine_dir: Path | None = None
    helper_src = template_root / "migration" / migration_skill

    # 1-2. Atomically quarantine _bmad/ and keep rollback active through verified backups,
    #      helper-source preflight, and checkpoint publication.
    if bmad_dir.is_dir():
        quarantine_dir = _allocate_quarantine_dir(target)
        bmad_dir.rename(quarantine_dir)

    try:
        if quarantine_dir is not None:
            q_custom = quarantine_dir / "custom"
            if q_custom.is_dir():
                if _is_link_or_junction(q_custom):
                    raise ValueError(f"Refusing to traverse symlink or junction at {bmad_dir / 'custom'}")
                backup_dir = backup_and_verify_bmad_custom(target, src_custom=q_custom)
                if backup_dir is None:
                    raise ValueError("Missing verified custom backup")
                has_custom_files = _custom_needs_helper(backup_dir / "custom", cleanup)
                backup_has_custom = True
                print(f"  [migrate] Backed up and verified _bmad/custom/ -> {backup_dir}")

        if cleanup and not has_custom_files and backup_dir:
            # Keep personal preferences discoverable without displacing a prior migration checkpoint.
            cleanup_backup = str(backup_dir)
            backup_dir = None
            backup_has_custom = False
        needs_helper = has_custom_files or bmad_info["output_needs_helper"]
        if needs_helper and not helper_src.is_dir():
            raise FileNotFoundError(
                f"Required migration helper directory is missing: {helper_src}"
            )

        # If BMad skills were matched by prefix (no state file), back up non-symlink skill dirs before removal
        if bmad_info["bmad_skills"] and not bmad_info.get("bmad_skills_from_state", False):
            skills_to_backup = [
                name
                for name in bmad_info["bmad_skills"]
                if (skills_dir / name).is_dir() and not _is_link_or_junction(skills_dir / name)
            ]
            if skills_to_backup:
                if backup_dir is None:
                    backup_dir = _allocate_external_backup_dir(target)
                for name in skills_to_backup:
                    skill_path = _assert_child_within(target, skills_dir, name)
                    _copy_and_verify_tree(skill_path, backup_dir / "removed-skills" / name)
                print(
                    f"  [migrate] Backed up {len(skills_to_backup)} prefix-matched BMad skill(s) -> "
                    f"{backup_dir / 'removed-skills'}"
                )

        # Persist verified backup, ownership memory, & pending helper state BEFORE deleting quarantine
        preserved_skills = list(bmad_info.get("preserved_bmad_skills") or [])
        if cleanup_backup or backup_dir is not None or needs_helper or preserved_skills:
            record_migration_checkpoint(
                registry_path,
                target,
                backup_dir=str(backup_dir) if backup_dir is not None else None,
                backup_has_custom=backup_has_custom,
                cleanup_backup=cleanup_backup,
                pending_helper=True if needs_helper else None,
                preserved_bmad_skills=preserved_skills,
            )

        # Keep the inventory recoverable if a locked skill interrupts cleanup.
        removed_skills: list[str] = []
        for name in bmad_info["bmad_skills"]:
            skill_path = _assert_child_within(target, skills_dir, name)
            if skill_path.exists() or _is_link_or_junction(skill_path):
                _remove_path_safe(skill_path)
                removed_skills.append(name)
        if removed_skills:
            print(f"  [migrate] Removed {len(removed_skills)} BMad skill(s) (preserved unmanaged skills)")
    except BaseException:
        if quarantine_dir is not None and quarantine_dir.exists():
            if not bmad_dir.exists() and not _is_link_or_junction(bmad_dir):
                try:
                    quarantine_dir.rename(bmad_dir)
                except OSError as rb_exc:
                    print(
                        f"WARNING: Failed to restore _bmad/ from quarantine ({rb_exc}); "
                        f"original runtime remains at {quarantine_dir}",
                        file=sys.stderr,
                    )
            else:
                print(
                    f"WARNING: Could not restore _bmad/ because {bmad_dir} already exists; "
                    f"original runtime remains at {quarantine_dir}",
                    file=sys.stderr,
                )
        raise

    # 4. Delete quarantined _bmad/ only after verified backup and checkpoint persisted
    if quarantine_dir is not None and quarantine_dir.exists():
        _remove_path_safe(quarantine_dir)
        print("  [migrate] Removed _bmad/")

    # 5. In AGENTS.md: strip bmad-template managed block and unwrap <!-- bmad:context --> markers
    if agents_path.is_file():
        text_lf, has_bom, eol = _read_text_preserve_format(agents_path)
        text_lf, stripped_bmad = _strip_marker_block(
            text_lf, BMAD_AGENTS_START_RE, BMAD_AGENTS_END_RE, f"bmad-template ({agents_path})"
        )
        if stripped_bmad:
            print("  [migrate] Removed legacy <!-- bmad-template:start/end --> block from AGENTS.md")
        unwrapped = BMAD_CONTEXT_START_RE.sub("", text_lf)
        unwrapped = BMAD_CONTEXT_END_RE.sub("", unwrapped)
        unwrapped_ctx = unwrapped != text_lf
        if unwrapped_ctx:
            text_lf = unwrapped
            print("  [migrate] Unwrapped <!-- bmad:context --> markers in AGENTS.md (repo context preserved)")
        if stripped_bmad or unwrapped_ctx:
            if text_lf.strip():
                if not text_lf.endswith("\n"):
                    text_lf += "\n"
                _write_text_preserve_format(agents_path, text_lf, has_bom, eol)
            else:
                agents_path.unlink()

    # 6. Clean `# >>> bmad-template` in `.git/info/exclude`
    if bmad_info["has_bmad_exclude"] and exclude_path and exclude_path.is_file():
        shared_now = _sibling_needs_bmad_exclude(target)
        ex_lf, ex_bom, ex_eol = _read_text_preserve_format(exclude_path)
        cleaned_ex, removed_ex = _remove_exclude_block(ex_lf, BMAD_EXCLUDE_START_PREFIX, BMAD_EXCLUDE_END_MARKER)
        if shared_now or (ex_lf, ex_bom, ex_eol) != bmad_info["exclude_snapshot"]:
            print("  [migrate] Kept BMad exclude block because ownership or file contents changed.")
        elif removed_ex:
            _write_text_preserve_format(exclude_path, cleaned_ex, ex_bom, ex_eol)
            print("  [migrate] Cleaned # >>> bmad-template block from .git/info/exclude")
            if (target / ".claude").exists():
                print(
                    "  [migrate] Note: A local .claude path exists. Removing the old bmad-template exclude "
                    "block un-ignores it; configure your own local ignore if needed."
                )

    # 7. Delete legacy .github/instructions/bmad-template.instructions.md if present
    legacy_inst = _assert_confined_path(target, *BMAD_LEGACY_INSTRUCTIONS.parts)
    if legacy_inst.is_file():
        legacy_inst.unlink()
        print(f"  [migrate] Removed legacy {BMAD_LEGACY_INSTRUCTIONS.as_posix()}")
        if legacy_inst.parent.is_dir() and not any(legacy_inst.parent.iterdir()):
            legacy_inst.parent.rmdir()

    if bmad_info["disposable_output"]:
        _remove_disposable_output(target, bmad_info["disposable_output"])
    elif bmad_info["has_bmad_output"]:
        nested_note = " (nested git repo detected at _bmad-output/.git)" if bmad_info["bmad_output_nested_git"] else ""
        print(f"  [migrate] Left _bmad-output/ untouched{nested_note}")

    if needs_helper:
        _install_migration_helper(target, template_root, migration_skill, backup_dir=str(backup_dir) if backup_dir else None)
        record_migration_checkpoint(registry_path, target, pending_helper=False)

    return (str(backup_dir) if backup_dir is not None else None), backup_has_custom, needs_helper


def _install_migration_helper(
    target: Path, template_root: Path, migration_skill: str, *, backup_dir: str | None = None
) -> None:
    helper_src = template_root / "migration" / migration_skill
    if not helper_src.is_dir():
        raise FileNotFoundError(
            f"Required migration helper directory is missing: {helper_src}"
        )
    skills_dir = _assert_confined_path(target, ".agents", "skills")
    sync_directory(helper_src, _assert_child_within(target, skills_dir, migration_skill))
    print(f"  [migrate] Installed conditional helper .agents/skills/{migration_skill}/")
    if backup_dir is not None:
        print(f"  [migrate] Backup path for {migration_skill}: {backup_dir}")
    print(
        f"  [migrate] Next step: invoke `{migration_skill}` in your AI coding agent to distill "
        "project rules, backfill ADO IDs, and self-clean the helper when finished."
    )


# --------------------------------------------------------------------------------------
# Mode & local-rules resolution
# --------------------------------------------------------------------------------------


def _prompt_yes_no(prompt: str, *, default_yes: bool = True) -> bool:
    suffix = " [Y/n]: " if default_yes else " [y/N]: "
    try:
        answer = input(prompt + suffix).strip().lower()
    except EOFError:
        return default_yes
    if not answer:
        return default_yes
    return answer in {"y", "yes"}


def _prompt_mode(default_mode: str) -> str:
    try:
        answer = input(f"Install mode (committed/local) [{default_mode}]: ").strip().lower()
    except EOFError:
        return default_mode
    if not answer:
        return default_mode
    return answer if answer in {"committed", "local"} else default_mode


def resolve_install_mode(
    target: Path,
    args: argparse.Namespace,
    managed_skills: list[str],
    default_mode: str,
    registry_path: Path,
) -> tuple[str, str | None]:
    """Return (mode, local_rules_target_or_None)."""
    reg = get_registered_project(registry_path, target)

    tracked_candidates = [f".agents/skills/{skill}" for skill in managed_skills]
    if args.mode:
        mode = args.mode
    elif reg and reg.get("mode") in {"committed", "local"}:
        mode = str(reg["mode"])
    elif has_any_tracked_files(target, tracked_candidates):
        # Tracked managed skills always indicate committed mode even if a sibling local worktree retains .git/info/exclude.
        mode = "committed"
    elif has_worklens_exclude_block(target):
        mode = "local"
    elif (
        is_git_repo(target)
        and is_git_tracked(target, "AGENTS.md")
        and has_worklens_agents_block(target / "AGENTS.md")
    ):
        mode = "committed"
    elif not args.non_interactive and sys.stdin.isatty():
        mode = _prompt_mode(default_mode)
    else:
        mode = default_mode

    if mode == "committed":
        return mode, None

    if args.local_rules:
        return mode, args.local_rules
    if reg and reg.get("local_rules") in LOCAL_RULES_TARGETS:
        return mode, str(reg["local_rules"])

    agents_tracked = is_git_repo(target) and is_git_tracked(target, "AGENTS.md")
    if agents_tracked and not args.non_interactive and sys.stdin.isatty():
        if has_worklens_agents_block(target / "AGENTS.md"):
            if not _prompt_yes_no("Update the tracked AGENTS.md worklens block? Declining cancels installation."):
                raise ValueError("Installation cancelled. Use --local-rules none to explicitly remove the block.")
            return mode, "agents"
        update_agents = _prompt_yes_no(
            "AGENTS.md is tracked in git. Update its managed worklens block in place?",
            default_yes=True,
        )
        return mode, ("agents" if update_agents else "none")
    return mode, "agents"


# --------------------------------------------------------------------------------------
# Subcommands
# --------------------------------------------------------------------------------------


def cmd_bootstrap(template_root: Path, args: argparse.Namespace) -> int:
    manifest = load_manifest(template_root)
    version = manifest_version(manifest)
    if not args.no_shim:
        shim = install_shim(template_root)
        print(f"Installed worklens-sync v{version} shim -> {shim}")
    else:
        print(f"worklens v{version} ready (--no-shim specified; skipped shim update).")
    return 0


def cmd_install(template_root: Path, target: Path, args: argparse.Namespace) -> int:
    manifest = load_manifest(template_root)
    version = manifest_version(manifest)
    skills, retired_skills, migration_skill = manifest_skills(manifest)
    default_mode = str((manifest.get("defaults") or {}).get("default_mode") or "committed").strip()
    registry_path = default_registry_path()

    if not target.is_dir():
        print(f"ERROR: Target directory does not exist: {target}", file=sys.stderr)
        return 2

    # Preflight: resolve mode + validate downgrade guard and local-mode git requirement BEFORE any mutations.
    ok, err = check_version_downgrade(target, version, force=args.force)
    if not ok:
        print(f"ERROR: {err}", file=sys.stderr)
        return 2

    mode, local_rules = resolve_install_mode(target, args, skills, default_mode, registry_path)
    if mode == "local" and not is_git_repo(target):
        print(f"ERROR: --mode local requires a git repository (not found at {target}).", file=sys.stderr)
        return 2

    # Automatic BMad detection & optional/explicit migration
    backup_dir: str | None = None
    backup_has_custom = True
    helper_synced = False
    prior_reg_pre = get_registered_project(registry_path, target)
    bmad_info = detect_bmad_presence(target, preserved_skills=_preserved_bmad_skills_from_reg(prior_reg_pre))
    if bmad_info["shared_exclude"]:
        print("Keeping shared BMad exclude block while another worktree has or may have _bmad/.")
    if bmad_info["retained_output"] and not args.from_bmad and not (target / ".agents" / "skills" / migration_skill).is_dir():
        print(RETAINED_OUTPUT_GUIDANCE)
    if bmad_info["detected"] and not args.no_migrate_bmad:
        found_items: list[str] = []
        if bmad_info["has_bmad_dir"]:
            found_items.append("_bmad/")
        if bmad_info["bmad_state_error"]:
            found_items.append("invalid _bmad/.bmad-template-state.json")
        if bmad_info["bmad_skills"]:
            found_items.append(f"{len(bmad_info['bmad_skills'])} BMad skill(s) in .agents/skills/")
        if bmad_info["has_bmad_agents"]:
            found_items.append("<!-- bmad-template:start --> in AGENTS.md")
        if bmad_info["has_bmad_context"]:
            found_items.append("<!-- bmad:context --> in AGENTS.md")
        if bmad_info["has_bmad_exclude"]:
            found_items.append("# >>> bmad-template in .git/info/exclude")
        if bmad_info["has_legacy_instructions"]:
            found_items.append(BMAD_LEGACY_INSTRUCTIONS.as_posix())

        if bmad_info["disposable_output"]:
            found_items.append("disposable _bmad-output/")
        should_migrate = False
        if args.from_bmad:
            should_migrate = True
        elif bmad_info["local_cleanup"]:
            print(f"Local BMad remnants after migration ({', '.join(found_items)}).")
            if not args.non_interactive and sys.stdin.isatty():
                should_migrate = _prompt_yes_no(
                    "Back up _bmad/custom/ and remove these local remnants?", default_yes=False
                )
            else:
                print("Run worklens-sync --from-bmad to clean up.")
        elif not args.non_interactive and sys.stdin.isatty():
            print(f"Detected existing BMad installation in {target}: {', '.join(found_items)}")
            should_migrate = _prompt_yes_no("Migrate BMad runtime to worklens (with verified _bmad/custom/ backup)?", default_yes=True)
        else:
            print(
                f"Note: Detected existing BMad installation ({', '.join(found_items)}). "
                "Skipping destructive migration in non-interactive mode; re-run with --from-bmad to migrate."
            )

        if should_migrate:
            action = "Cleaning local BMad remnants" if bmad_info["local_cleanup"] else "Migrating BMad runtime"
            print(f"{action} in {target}...")
            backup_dir, backup_has_custom, helper_synced = migrate_from_bmad(
                target, template_root, migration_skill, bmad_info, registry_path
            )

    elif args.from_bmad and bmad_info["has_bmad_output"]:
        print("  [migrate] Left _bmad-output/ untouched")

    # Resume pending migration helper installation if an earlier migration failed after deleting _bmad/
    prior_reg = get_registered_project(registry_path, target)
    resumed_helper = False
    raw_prior_backup = str(prior_reg["last_bmad_backup"]) if (prior_reg and prior_reg.get("last_bmad_backup")) else None
    live_prior_backup = (
        raw_prior_backup if (raw_prior_backup and (Path(raw_prior_backup) / "custom").is_dir()) else None
    )
    if prior_reg and prior_reg.get("pending_bmad_helper") and not args.no_migrate_bmad:
        _install_migration_helper(
            target,
            template_root,
            migration_skill,
            backup_dir=live_prior_backup,
        )
        resumed_helper = True
        helper_synced = True

    if not args.no_shim:
        install_shim(template_root)

    # 1. Sync managed skills from skills/<name>/ -> <target>/.agents/skills/<name>/
    skills_dst = _assert_confined_path(target, ".agents", "skills")
    skills_dst.mkdir(parents=True, exist_ok=True)
    for skill in skills:
        sync_directory(template_root / "skills" / skill, _assert_child_within(target, skills_dst, skill))

    # 1b. Refresh an already-installed migration helper on sync (or reinstall on explicit --from-bmad
    #     for already-migrated repos that still have _bmad-output/ or a live backed-up custom/ dir).
    if migration_skill and not args.no_migrate_bmad and not helper_synced:
        existing_helper = _assert_child_within(target, skills_dst, migration_skill)
        should_refresh_helper = existing_helper.is_dir() or (
            args.from_bmad and (live_prior_backup is not None or bmad_info["output_needs_helper"])
        )
        if should_refresh_helper:
            _install_migration_helper(
                target,
                template_root,
                migration_skill,
                backup_dir=live_prior_backup,
            )

    # 2. Remove retired skills listed in manifest.toml
    removed_retired: list[str] = []
    for retired in retired_skills:
        retired_dir = _assert_child_within(target, skills_dst, retired)
        if retired_dir.exists() or _is_link_or_junction(retired_dir):
            _remove_path_safe(retired_dir)
            removed_retired.append(retired)

    # 3. Sync managed AGENTS.md block
    rules_src = template_root / "rules" / "agents-rules.md"
    if not rules_src.is_file():
        raise FileNotFoundError(f"Missing rules file: {rules_src}")
    rules_text = rules_src.read_text(encoding="utf-8-sig").strip()

    agents_path = target / "AGENTS.md"
    agents_tracked = is_git_repo(target) and is_git_tracked(target, "AGENTS.md")
    if mode == "committed" or local_rules == "agents":
        upsert_agents_block(agents_path, rules_text, version)
    elif mode == "local" and local_rules == "none":
        remove_agents_block(agents_path)

    # 4. Update .git/info/exclude (local mode excludes only worklens-managed paths; never touches .claude;
    #    preserves union of entries still needed by sibling worktrees, live or offline)
    retained_exclude_siblings: list[Path] = []
    hidden_committed_paths: list[str] = []
    if is_git_repo(target):
        has_existing_exclude = has_worklens_exclude_block(target)
        if mode == "local":
            sib_exclude, _ = _sibling_needed_exclude_entries(
                target,
                skills,
                migration_skill,
                registry_path,
                include_unregistered_disk=has_existing_exclude,
            )
            own_exclude = [f".agents/skills/{skill}/" for skill in skills]
            if (skills_dst / migration_skill).is_dir():
                own_exclude.append(f".agents/skills/{migration_skill}/")
            if local_rules == "agents" and not agents_tracked:
                own_exclude.append("AGENTS.md")
            update_git_exclude(target, _merge_exclude_entries(own_exclude, sib_exclude, skills, migration_skill))
        elif has_existing_exclude:
            sib_exclude, sib_needing = _sibling_needed_exclude_entries(
                target, skills, migration_skill, registry_path, include_unregistered_disk=True
            )
            update_git_exclude(target, sib_exclude)
            if sib_exclude:
                retained_exclude_siblings = sib_needing
                sib_set = set(sib_exclude)
                for skill in skills:
                    entry = f".agents/skills/{skill}/"
                    rel = f".agents/skills/{skill}"
                    if entry in sib_set and has_ignored_untracked_files(target, [rel]):
                        hidden_committed_paths.append(rel)
                if "AGENTS.md" in sib_set and has_ignored_untracked_files(target, ["AGENTS.md"]):
                    hidden_committed_paths.append("AGENTS.md")
        else:
            update_git_exclude(target, [])

    # 5. Record machine-local metadata in %USERPROFILE%\.worklens\registry.json
    register_project(
        registry_path,
        target,
        mode,
        version,
        local_rules=local_rules,
        last_bmad_backup=backup_dir,
        backup_has_custom=backup_has_custom,
        clear_pending_helper=resumed_helper,
    )

    extra = f", removed retired: {', '.join(removed_retired)}" if removed_retired else ""
    rules_desc = f", local-rules={local_rules}" if mode == "local" else ""
    print(f"Synced worklens v{version} into {target} (mode={mode}{rules_desc}, {len(skills)} skills{extra}).")
    if retained_exclude_siblings:
        print(
            "Note: Retained shared .git/info/exclude entries for sibling worktree(s): "
            + ", ".join(str(p) for p in retained_exclude_siblings)
        )
        if hidden_committed_paths:
            print(
                "Note: Because those shared exclude entries also hide this worktree's untracked managed files, "
                f"force-stage only these paths to commit them: git -C {_quote_shell_path(target)} add -f -- "
                + " ".join(hidden_committed_paths)
            )
    if is_git_repo(target):
        unsynced_siblings = find_unsynced_sibling_worktrees(
            target,
            skills,
            registry_path,
            expect_agents_block=(mode == "committed" or local_rules == "agents"),
        )
        if unsynced_siblings:
            print(f"Note: {len(unsynced_siblings)} linked worktree(s) missing worklens:")
            for sib_path, reason in unsynced_siblings:
                print(f"  - {sib_path} ({reason}) -> run: {_format_sync_cmd(sib_path)}")
    return 0


def cmd_update_all(template_root: Path, args: argparse.Namespace) -> int:
    registry_path = default_registry_path()
    registry = load_json_file(registry_path)
    if not args.no_shim:
        install_shim(template_root)
    projects = registry.get("projects")
    if not isinstance(projects, dict) or not projects:
        print("No registered worklens projects found.")
        return 0

    failures = 0
    for path_str in sorted(projects.keys()):
        proj = Path(path_str)
        sub_args = argparse.Namespace(**vars(args))
        # Let resolve_install_mode validate the registered mode & local_rules cleanly.
        sub_args.mode = None
        sub_args.local_rules = None
        sub_args.non_interactive = True
        sub_args.no_shim = True
        try:
            # An unmounted drive can leave an empty folder behind. Never write into it.
            if not proj.is_dir() or not any(proj.iterdir()):
                print(f"Skipping missing project: {proj}")
                continue
            rc = cmd_install(template_root, proj, sub_args)
        except (FileNotFoundError, ValueError, RuntimeError, OSError, tomllib.TOMLDecodeError) as exc:
            print(f"ERROR updating {proj}: {exc}", file=sys.stderr)
            rc = 1
        if rc != 0:
            failures += 1
    return 1 if failures else 0


def cmd_doctor(template_root: Path, target: Path) -> int:
    manifest = load_manifest(template_root)
    version = manifest_version(manifest)
    skills, _, migration_skill = manifest_skills(manifest)
    registry_path = default_registry_path()

    print(f"worklens template : v{version} ({template_root})")
    print(f"cache root        : {default_cache_root()}")
    print(f"registry          : {registry_path} ({'present' if registry_path.is_file() else 'absent'})")
    shim_path = default_bin_dir() / "worklens-sync.cmd"
    print(f"shim              : {shim_path} ({'present' if shim_path.is_file() else 'absent'})")
    print(f"uv                : {shutil.which('uv') or 'NOT FOUND'}")
    print(f"git               : {shutil.which('git') or 'NOT FOUND'}")

    if not target.is_dir():
        print(f"ERROR: Target directory does not exist: {target}", file=sys.stderr)
        return 2

    issues: list[str] = []
    reg = get_registered_project(registry_path, target)
    installed_ver = read_installed_agents_version(target / "AGENTS.md")
    print(f"\nProject           : {target}")
    print(f"  registered mode : {reg.get('mode') if reg else '(unregistered)'}")
    print(f"  AGENTS.md ver   : v{installed_ver}" if installed_ver else "  AGENTS.md ver   : (missing)")

    skills_dir = target / ".agents" / "skills"
    missing_skills = [s for s in skills if not (skills_dir / s / "SKILL.md").is_file()]
    if missing_skills:
        issues.append(f"Missing managed skill(s): {', '.join(missing_skills)}")
    if (skills_dir / migration_skill).is_dir():
        print(f"  migration helper: .agents/skills/{migration_skill}/ still present (remove once migration finishes)")
    if reg and reg.get("last_bmad_backup"):
        print(f"  BMad backup     : {reg['last_bmad_backup']}")

    if reg and reg.get("last_bmad_cleanup_backup"):
        print(f"  Cleanup backup  : {reg['last_bmad_cleanup_backup']}")
    bmad_info = detect_bmad_presence(target, preserved_skills=_preserved_bmad_skills_from_reg(reg))
    if bmad_info.get("bmad_state_error"):
        issues.append(str(bmad_info["bmad_state_error"]))
    elif bmad_info["retained_output"] and not (skills_dir / migration_skill).is_dir():
        issues.append(RETAINED_OUTPUT_GUIDANCE)
    elif bmad_info["local_cleanup"]:
        issues.append("Local BMad remnants after migration. Run worklens-sync and accept cleanup "
                      "or run worklens-sync --from-bmad.")
    elif bmad_info["detected"]:
        issues.append("Leftover BMad artifacts detected (re-run worklens-sync --from-bmad to migrate)")

    warnings: list[str] = []
    agents_path = target / "AGENTS.md"
    has_block = False
    if agents_path.is_file() and not _is_link_or_junction(agents_path):
        try:
            start, _ = _find_unique_marker_pair(
                agents_path.read_text(encoding="utf-8-sig"), WORKLENS_START_RE, WORKLENS_END_RE, "worklens"
            )
            has_block = start is not None
        except ValueError as exc:
            issues.append(str(exc))
    mode = reg.get("mode") if reg else None
    expect_agents = has_block
    if mode == "committed":
        expect_agents = True
    elif mode == "local" and reg.get("local_rules") in LOCAL_RULES_TARGETS:
        expect_agents = reg["local_rules"] == "agents"
    if expect_agents and not has_block:
        issues.append("Missing or incomplete managed block in AGENTS.md")
    if is_git_repo(target):
        for sib_path, reason in find_unsynced_sibling_worktrees(
            target, skills, registry_path, expect_agents_block=expect_agents
        ):
            warnings.append(f"Linked worktree missing worklens: {sib_path} ({reason}) -> run: {_format_sync_cmd(sib_path)}")

    if warnings:
        print("\nDoctor warnings:")
        for warning in warnings:
            print(f"  - {warning}")

    if issues:
        print("\nDoctor found issues:")
        for issue in issues:
            print(f"  - {issue}")
        return 1
    print("\nDoctor check PASSED." if not warnings else "\nDoctor check PASSED (with warnings).")
    return 0


def cmd_uninstall(template_root: Path, target: Path) -> int:
    manifest = load_manifest(template_root)
    skills, retired_skills, migration_skill = manifest_skills(manifest)
    registry_path = default_registry_path()

    if not target.is_dir():
        print(f"ERROR: Target directory does not exist: {target}", file=sys.stderr)
        return 2

    skills_dir = _assert_confined_path(target, ".agents", "skills")
    load_json_file(registry_path)  # Validate before removing any files.
    removed: list[str] = []
    for name in [*skills, *retired_skills, migration_skill]:
        p = _assert_child_within(target, skills_dir, name)
        if p.exists() or _is_link_or_junction(p):
            _remove_path_safe(p)
            removed.append(name)

    # Prune empty .agents/skills and .agents directories without touching unmanaged skills
    if skills_dir.is_dir() and not any(skills_dir.iterdir()):
        skills_dir.rmdir()
        agents_dir = target / ".agents"
        if agents_dir.is_dir() and not any(agents_dir.iterdir()):
            agents_dir.rmdir()

    removed_agents = remove_agents_block(target / "AGENTS.md")
    removed_exclude = False
    retained_exclude_siblings: list[Path] = []
    if is_git_repo(target):
        if has_worklens_exclude_block(target):
            sib_exclude, sib_needing = _sibling_needed_exclude_entries(
                target, skills, migration_skill, registry_path, include_unregistered_disk=True
            )
            if sib_exclude:
                update_git_exclude(target, sib_exclude)
                retained_exclude_siblings = sib_needing
            else:
                removed_exclude = update_git_exclude(target, [])
        else:
            removed_exclude = update_git_exclude(target, [])
    unregister_project(registry_path, target)

    print(
        f"Uninstalled worklens from {target} "
        f"(skills removed: {len(removed)}, AGENTS.md updated: {removed_agents}, exclude cleaned: {removed_exclude})."
    )
    if retained_exclude_siblings:
        print(
            "Note: Retained shared .git/info/exclude entries for sibling worktree(s): "
            + ", ".join(str(p) for p in retained_exclude_siblings)
        )
    return 0


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="worklens-sync",
        description="Install, update, diagnose, migrate, or remove worklens skills and AGENTS.md rules.",
    )
    parser.add_argument(
        "positional",
        nargs="*",
        help="Optional subcommand (bootstrap|install|update-all|doctor|uninstall) and/or target directory.",
    )
    parser.add_argument("--template-root", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--caller-cwd", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--invoked-script", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--mode", choices=("committed", "local"), default=None, help="Install mode.")
    parser.add_argument(
        "--local-rules",
        choices=LOCAL_RULES_TARGETS,
        default=None,
        help="In local mode, whether to manage the AGENTS.md rules block ('agents' or 'none').",
    )
    parser.add_argument(
        "--ref",
        default=None,
        help="Git tag or branch synced by worklens-sync.cmd (default: latest v* release tag).",
    )
    parser.add_argument(
        "--from-bmad",
        action="store_true",
        help="Migrate an existing BMad installation to worklens without prompting (includes verified _bmad/custom/ backup).",
    )
    parser.add_argument(
        "--no-migrate-bmad",
        action="store_true",
        help="Skip automatic BMad detection and migration.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow downgrading a newer worklens version already stamped in AGENTS.md.",
    )
    parser.add_argument("--non-interactive", action="store_true", help="Never prompt for input.")
    parser.add_argument("--no-shim", action="store_true", help="Skip updating %%USERPROFILE%%\\.local\\bin\\worklens-sync.cmd.")
    parser.add_argument("--offline", action="store_true", help="Run without network calls.")
    return parser


def _resolve_command_and_target(args: argparse.Namespace) -> tuple[str, Path | None]:
    pos = list(args.positional)
    caller_cwd = args.caller_cwd.resolve() if args.caller_cwd is not None else Path.cwd().resolve()

    if not pos:
        # First-run downloaded script with zero args runs bootstrap only (never modifies caller CWD).
        if args.invoked_script is not None and not is_installed_invocation(args.invoked_script):
            return "bootstrap", None
        return "install", caller_cwd

    first = pos[0].lower()
    if first in SUBCOMMANDS:
        cmd = first
        rest = pos[1:]
    else:
        cmd = "install"
        rest = pos

    if len(rest) > 1:
        raise ValueError(f"Unexpected extra positional arguments: {' '.join(rest[1:])}")

    if cmd in {"bootstrap", "update-all"}:
        if rest:
            raise ValueError(f"Subcommand '{cmd}' does not accept a target directory.")
        return cmd, None

    if rest:
        raw_target = Path(rest[0])
        target = raw_target.resolve() if raw_target.is_absolute() else (caller_cwd / raw_target).resolve()
    else:
        target = caller_cwd
    return cmd, target


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass

    args = build_parser().parse_args(argv)
    if args.from_bmad and args.no_migrate_bmad:
        print("ERROR: Cannot combine --from-bmad and --no-migrate-bmad.", file=sys.stderr)
        return 2

    template_root = (
        args.template_root.resolve()
        if args.template_root is not None
        else Path(__file__).resolve().parents[1]
    )

    try:
        cmd, target = _resolve_command_and_target(args)
        if cmd == "bootstrap":
            return cmd_bootstrap(template_root, args)
        if cmd == "install":
            assert target is not None
            return cmd_install(template_root, target, args)
        if cmd == "update-all":
            return cmd_update_all(template_root, args)
        if cmd == "doctor":
            assert target is not None
            return cmd_doctor(template_root, target)
        if cmd == "uninstall":
            assert target is not None
            return cmd_uninstall(template_root, target)
    except (FileNotFoundError, ValueError, RuntimeError, OSError, tomllib.TOMLDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, (FileNotFoundError, ValueError)) else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
