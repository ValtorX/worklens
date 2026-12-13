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
import shutil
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


def run_git(target: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        return subprocess.run(
            [git, "-C", str(target), *args],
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


def is_installed_invocation(invoked_script: Path | None) -> bool:
    if invoked_script is None:
        return True
    installed_path = default_bin_dir() / "worklens-sync.cmd"
    try:
        if invoked_script.exists() and installed_path.exists():
            return os.path.samefile(invoked_script, installed_path)
    except OSError:
        pass
    return os.path.normcase(str(invoked_script.resolve())) == os.path.normcase(str(installed_path.resolve()))


# --------------------------------------------------------------------------------------
# Machine-local registry (zero tracked state files in target repos)
# --------------------------------------------------------------------------------------


def load_json_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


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


def register_project(
    registry_path: Path,
    target: Path,
    mode: str,
    version: str,
    *,
    local_rules: str | None = None,
    last_bmad_backup: str | None = None,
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
        entry["last_bmad_backup"] = last_bmad_backup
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
    if not agents_path.is_file():
        return False
    text = agents_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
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


def upsert_agents_block(agents_path: Path, rules_content: str, version: str) -> None:
    """Insert or replace the standalone `<!-- worklens:start vX.Y.Z -->` ... `<!-- worklens:end -->` block."""
    if _is_link_or_junction(agents_path):
        raise ValueError(f"Refusing to read or overwrite symlink/junction at {agents_path}")
    block = f"<!-- worklens:start v{version} -->\n{rules_content.strip()}\n{WORKLENS_END_MARKER}"
    if agents_path.is_file():
        text_lf, has_bom, eol = _read_text_preserve_format(agents_path)
        start_match = WORKLENS_START_RE.search(text_lf)
        end_match = WORKLENS_END_RE.search(text_lf, start_match.end()) if start_match else WORKLENS_END_RE.search(text_lf)
        if start_match and end_match:
            new_text = text_lf[: start_match.start()] + block + text_lf[end_match.end() :]
        elif start_match or end_match:
            raise ValueError(
                f"Malformed worklens marker block in {agents_path}: found only one of start/end markers."
            )
        else:
            new_text = (text_lf.rstrip("\n") + "\n\n" + block + "\n") if text_lf.strip() else (block + "\n")
        if not new_text.endswith("\n"):
            new_text += "\n"
        _write_text_preserve_format(agents_path, new_text, has_bom, eol)
    else:
        _write_text_preserve_format(agents_path, block + "\n", False, "\n")


def _strip_marker_block(
    text_lf: str, start_re: re.Pattern[str], end_re: re.Pattern[str]
) -> tuple[str, bool]:
    start_match = start_re.search(text_lf)
    if not start_match:
        return text_lf, False
    end_match = end_re.search(text_lf, start_match.end())
    if not end_match:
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
    remaining, changed = _strip_marker_block(text_lf, WORKLENS_START_RE, WORKLENS_END_RE)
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


def _remove_exclude_block(text_lf: str, start_prefix: str, end_marker: str) -> tuple[str, bool]:
    lines = text_lf.splitlines()
    out: list[str] = []
    in_block = False
    removed = False
    for line in lines:
        stripped = line.strip()
        if not in_block and stripped.startswith(start_prefix):
            in_block = True
            removed = True
            continue
        if in_block:
            if stripped == end_marker:
                in_block = False
            continue
        out.append(line)
    if in_block:
        raise ValueError(
            f"Malformed .git/info/exclude block: found '{start_prefix}' without closing '{end_marker}'."
        )
    if not removed:
        return text_lf, False
    cleaned = "\n".join(out).rstrip("\n")
    return (cleaned + "\n") if cleaned else "", True


def has_worklens_exclude_block(target: Path) -> bool:
    exclude_path = resolve_git_exclude_path(target)
    if exclude_path is None or not exclude_path.is_file():
        return False
    text = exclude_path.read_text(encoding="utf-8-sig")
    return EXCLUDE_START_MARKER in text and EXCLUDE_END_MARKER in text


def update_git_exclude(target: Path, entries: list[str]) -> bool:
    """Write or remove `# >>> worklens` block in `.git/info/exclude`. Never touches `.claude`."""
    exclude_path = resolve_git_exclude_path(target)
    if exclude_path is None:
        return False
    if exclude_path.is_file():
        text_lf, has_bom, eol = _read_text_preserve_format(exclude_path)
    else:
        if not entries:
            return False
        text_lf, has_bom, eol = "", False, "\n"

    base, _ = _remove_exclude_block(text_lf, EXCLUDE_START_MARKER, EXCLUDE_END_MARKER)
    if not entries:
        if base == text_lf:
            return False
        _write_text_preserve_format(exclude_path, base, has_bom, eol)
        return True

    prefix = resolve_git_rel_prefix(target)
    scoped_entries = [f"/{prefix}/{e.lstrip('/')}" if prefix else f"/{e.lstrip('/')}" for e in entries]
    block = "\n".join([EXCLUDE_START_MARKER, *scoped_entries, EXCLUDE_END_MARKER]) + "\n"
    new_text = (base.rstrip("\n") + "\n\n" + block) if base.strip() else block
    if new_text == text_lf:
        return False
    _write_text_preserve_format(exclude_path, new_text, has_bom, eol)
    return True


# --------------------------------------------------------------------------------------
# Automatic BMad Detection & Verified External-Backup Migration
# --------------------------------------------------------------------------------------


def detect_bmad_presence(target: Path) -> dict[str, Any]:
    """Scan target repository for BMad runtime artifacts without modifying anything."""
    bmad_dir = target / "_bmad"
    bmad_custom_dir = bmad_dir / "custom"
    bmad_output_dir = target / "_bmad-output"
    bmad_output_nested_git = (bmad_output_dir / ".git").exists()

    skills_dir = target / ".agents" / "skills"
    bmad_skills: list[str] = []
    if skills_dir.is_dir() and not _is_link_or_junction(target / ".agents") and not _is_link_or_junction(skills_dir):
        for entry in sorted(skills_dir.iterdir()):
            if (entry.is_dir() or _is_link_or_junction(entry)) and (
                entry.name.lower().startswith("bmad") or entry.name.lower().startswith("bmod-")
            ):
                bmad_skills.append(entry.name)

    agents_path = target / "AGENTS.md"
    has_bmad_agents = False
    has_bmad_context = False
    if agents_path.is_file():
        text = agents_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        has_bmad_agents = bool(BMAD_AGENTS_START_RE.search(text))
        has_bmad_context = bool(BMAD_CONTEXT_START_RE.search(text))

    exclude_path = resolve_git_exclude_path(target)
    has_bmad_exclude = False
    if exclude_path and exclude_path.is_file():
        has_bmad_exclude = BMAD_EXCLUDE_START_PREFIX in exclude_path.read_text(encoding="utf-8-sig")

    has_legacy_instructions = (target / BMAD_LEGACY_INSTRUCTIONS).is_file()

    detected = any(
        (
            bmad_dir.is_dir(),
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
        "has_bmad_output": bmad_output_dir.is_dir(),
        "bmad_output_nested_git": bmad_output_nested_git,
        "bmad_skills": bmad_skills,
        "has_bmad_agents": has_bmad_agents,
        "has_bmad_context": has_bmad_context,
        "has_bmad_exclude": has_bmad_exclude,
        "has_legacy_instructions": has_legacy_instructions,
    }


def backup_and_verify_bmad_custom(target: Path) -> Path | None:
    """Mandatorily copy all of `_bmad/custom/` to an external backup dir and verify every file's SHA-256."""
    src_custom = _assert_confined_path(target, "_bmad", "custom")
    if not src_custom.is_dir():
        return None
    _assert_no_escaping_links(src_custom)

    source_files = sorted(p for p in src_custom.rglob("*") if p.is_file())
    root = default_backups_root()
    root.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^0-9A-Za-z._-]+", "-", target.resolve().name).strip("-") or "repo"
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_dir = root / f"{safe_name}-{stamp}"
    counter = 1
    while backup_dir.exists():
        backup_dir = root / f"{safe_name}-{stamp}-{counter}"
        counter += 1

    dst_custom = backup_dir / "custom"
    shutil.copytree(src_custom, dst_custom)

    # Verify every file copied cleanly with matching size & SHA-256 before caller may delete _bmad/.
    for src_file in source_files:
        rel = src_file.relative_to(src_custom)
        dst_file = dst_custom / rel
        if not dst_file.is_file():
            raise RuntimeError(f"Backup verification failed: missing {dst_file}")
        if src_file.stat().st_size != dst_file.stat().st_size:
            raise RuntimeError(f"Backup verification failed: size mismatch for {rel}")
        if _file_sha256(src_file) != _file_sha256(dst_file):
            raise RuntimeError(f"Backup verification failed: SHA-256 mismatch for {rel}")

    return backup_dir


def migrate_from_bmad(
    target: Path,
    template_root: Path,
    migration_skill: str,
    bmad_info: dict[str, Any],
) -> str | None:
    """Execute safe BMad -> worklens runtime migration without touching `_bmad-output/` or unmanaged skills.

    Returns the external backup directory path string (or None if `_bmad/custom/` was absent).
    """
    backup_dir: Path | None = None
    has_custom_files = False

    # 1. Mandatory verified external backup BEFORE deleting _bmad/
    if bmad_info["has_bmad_custom"]:
        src_custom = target / "_bmad" / "custom"
        has_custom_files = any(p.is_file() for p in src_custom.rglob("*"))
        backup_dir = backup_and_verify_bmad_custom(target)
        print(f"  [migrate] Backed up and verified _bmad/custom/ -> {backup_dir}")

    # 2. Delete _bmad/ only after verified backup succeeded
    bmad_dir = target / "_bmad"
    if bmad_dir.exists() or _is_link_or_junction(bmad_dir):
        _remove_path_safe(bmad_dir)
        print("  [migrate] Removed _bmad/")

    # 3. Remove ONLY BMad-managed skills (bmad*, bmod-*); preserve unmanaged project skills
    skills_dir = _assert_confined_path(target, ".agents", "skills")
    removed_skills: list[str] = []
    for name in bmad_info["bmad_skills"]:
        skill_path = _assert_child_within(target, skills_dir, name)
        if skill_path.exists() or _is_link_or_junction(skill_path):
            _remove_path_safe(skill_path)
            removed_skills.append(name)
    if removed_skills:
        print(f"  [migrate] Removed {len(removed_skills)} BMad skill(s) (preserved unmanaged skills)")

    # 4. In AGENTS.md: strip bmad-template managed block and unwrap <!-- bmad:context --> markers
    agents_path = _assert_confined_path(target, "AGENTS.md")
    if agents_path.is_file():
        text_lf, has_bom, eol = _read_text_preserve_format(agents_path)
        text_lf, stripped_bmad = _strip_marker_block(text_lf, BMAD_AGENTS_START_RE, BMAD_AGENTS_END_RE)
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

    # 5. Clean `# >>> bmad-template` in `.git/info/exclude`
    exclude_path = resolve_git_exclude_path(target)
    if exclude_path and exclude_path.is_file():
        ex_lf, ex_bom, ex_eol = _read_text_preserve_format(exclude_path)
        cleaned_ex, removed_ex = _remove_exclude_block(ex_lf, BMAD_EXCLUDE_START_PREFIX, BMAD_EXCLUDE_END_MARKER)
        if removed_ex:
            _write_text_preserve_format(exclude_path, cleaned_ex, ex_bom, ex_eol)
            print("  [migrate] Cleaned # >>> bmad-template block from .git/info/exclude")
            if (target / ".claude").exists():
                print(
                    "  [migrate] Note: A local .claude path exists. Removing the old bmad-template exclude "
                    "block un-ignores it; configure your own local ignore if needed."
                )

    # 6. Delete legacy .github/instructions/bmad-template.instructions.md if present
    legacy_inst = _assert_confined_path(target, *BMAD_LEGACY_INSTRUCTIONS.parts)
    if legacy_inst.is_file():
        legacy_inst.unlink()
        print(f"  [migrate] Removed legacy {BMAD_LEGACY_INSTRUCTIONS.as_posix()}")
        if legacy_inst.parent.is_dir() and not any(legacy_inst.parent.iterdir()):
            legacy_inst.parent.rmdir()

    # 7. Never touch _bmad-output/; conditionally install migration helper only when content exists
    if bmad_info["has_bmad_output"]:
        nested_note = " (nested git repo detected at _bmad-output/.git)" if bmad_info["bmad_output_nested_git"] else ""
        print(f"  [migrate] Left _bmad-output/ untouched{nested_note}")

    needs_helper = bool(bmad_info["has_bmad_output"] or has_custom_files)
    if needs_helper:
        helper_src = template_root / "migration" / migration_skill
        if helper_src.is_dir():
            sync_directory(helper_src, _assert_child_within(target, skills_dir, migration_skill))
            print(f"  [migrate] Installed conditional helper .agents/skills/{migration_skill}/")
            if backup_dir is not None:
                print(f"  [migrate] Backup path for {migration_skill}: {backup_dir}")
            print(
                f"  [migrate] Next step: invoke `{migration_skill}` in your AI coding agent to distill "
                "project rules, backfill ADO IDs, and self-clean the helper when finished."
            )

    return str(backup_dir) if backup_dir is not None else None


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

    if args.mode:
        mode = args.mode
    elif reg and reg.get("mode") in {"committed", "local"}:
        mode = str(reg["mode"])
    elif has_worklens_exclude_block(target):
        mode = "local"
    else:
        # Fresh clone inference: infer committed if tracked managed files exist in git ls-files.
        tracked_candidates = [f".agents/skills/{skill}" for skill in managed_skills]
        if has_any_tracked_files(target, tracked_candidates) or (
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
    bmad_info = detect_bmad_presence(target)
    if bmad_info["detected"] and not args.no_migrate_bmad:
        found_items: list[str] = []
        if bmad_info["has_bmad_dir"]:
            found_items.append("_bmad/")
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

        should_migrate = False
        if args.from_bmad:
            should_migrate = True
        elif not args.non_interactive and sys.stdin.isatty():
            print(f"Detected existing BMad installation in {target}: {', '.join(found_items)}")
            should_migrate = _prompt_yes_no("Migrate BMad runtime to worklens (with verified _bmad/custom/ backup)?", default_yes=True)
        else:
            print(
                f"Note: Detected existing BMad installation ({', '.join(found_items)}). "
                "Skipping destructive migration in non-interactive mode; re-run with --from-bmad to migrate."
            )

        if should_migrate:
            print(f"Migrating BMad runtime in {target}...")
            backup_dir = migrate_from_bmad(target, template_root, migration_skill, bmad_info)

    if not args.no_shim:
        install_shim(template_root)

    # 1. Sync managed skills from skills/<name>/ -> <target>/.agents/skills/<name>/
    skills_dst = _assert_confined_path(target, ".agents", "skills")
    skills_dst.mkdir(parents=True, exist_ok=True)
    for skill in skills:
        sync_directory(template_root / "skills" / skill, _assert_child_within(target, skills_dst, skill))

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

    # 4. Update .git/info/exclude (local mode excludes only worklens-managed paths; never touches .claude)
    if is_git_repo(target):
        if mode == "local":
            exclude_entries = [f".agents/skills/{skill}/" for skill in skills]
            if (skills_dst / migration_skill).is_dir():
                exclude_entries.append(f".agents/skills/{migration_skill}/")
            if local_rules == "agents" and not agents_tracked:
                exclude_entries.append("AGENTS.md")
            update_git_exclude(target, exclude_entries)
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
    )

    extra = f", removed retired: {', '.join(removed_retired)}" if removed_retired else ""
    rules_desc = f", local-rules={local_rules}" if mode == "local" else ""
    print(f"Synced worklens v{version} into {target} (mode={mode}{rules_desc}, {len(skills)} skills{extra}).")
    return 0


def cmd_update_all(template_root: Path, args: argparse.Namespace) -> int:
    if not args.no_shim:
        install_shim(template_root)
    registry_path = default_registry_path()
    registry = load_json_file(registry_path)
    projects = registry.get("projects")
    if not isinstance(projects, dict) or not projects:
        print("No registered worklens projects found.")
        return 0

    failures = 0
    for path_str in sorted(projects.keys()):
        proj = Path(path_str)
        if not proj.is_dir():
            print(f"Skipping missing project: {proj}")
            continue
        sub_args = argparse.Namespace(**vars(args))
        # Let resolve_install_mode validate the registered mode & local_rules cleanly.
        sub_args.mode = None
        sub_args.local_rules = None
        sub_args.non_interactive = True
        sub_args.no_shim = True
        try:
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

    bmad_info = detect_bmad_presence(target)
    if bmad_info["detected"]:
        issues.append("Leftover BMad artifacts detected (re-run worklens-sync --from-bmad to migrate)")

    if issues:
        print("\nDoctor found issues:")
        for issue in issues:
            print(f"  - {issue}")
        return 1
    print("\nDoctor check PASSED.")
    return 0


def cmd_uninstall(template_root: Path, target: Path) -> int:
    manifest = load_manifest(template_root)
    skills, retired_skills, migration_skill = manifest_skills(manifest)
    registry_path = default_registry_path()

    if not target.is_dir():
        print(f"ERROR: Target directory does not exist: {target}", file=sys.stderr)
        return 2

    skills_dir = _assert_confined_path(target, ".agents", "skills")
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
    removed_exclude = update_git_exclude(target, []) if is_git_repo(target) else False
    unregister_project(registry_path, target)

    print(
        f"Uninstalled worklens from {target} "
        f"(skills removed: {len(removed)}, AGENTS.md updated: {removed_agents}, exclude cleaned: {removed_exclude})."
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
    parser.add_argument("--no-shim", action="store_true", help="Skip updating %USERPROFILE%\\.local\\bin\\worklens-sync.cmd.")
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
