#!/usr/bin/env python3
"""
Sync worklens work items (`docs/work/YYYY-MM-DD-<branch-slug>/01-*.md`) into Azure DevOps
as child work items, and record ADO metadata back into local YAML frontmatter.

Source of truth: branch-scoped work folders under the store (default `docs/work/`).
  - Dated folders: `docs/work/YYYY-MM-DD-<branch-slug>/`
  - Optional shared overview: `00-overview.md` (included as parent context, not synced as a child
    unless explicitly passed via `--file`).
  - Work items: `01-<slug>.md`, `02-<slug>.md`, ... with minimal YAML frontmatter
    (`id`, `type`, `status`, `created`) and four sections (`Request`, `Definition of Done`,
    `What Was Done & Why`, `Verification & Review`).

Default discovery (`--discover` or sync without `--file`) finds items missing `ado_work_item_id`
in YAML frontmatter, grouped by dated folder so the user can confirm parent work item ID(s)
(`--parent-id` / `--parent-map`).

Key safety & hygiene guarantees:
  - Explicit monotonic states: `planned` -> `New`, `blocked` -> `Active`, `done` -> `Resolved`
    (never moves state backwards and never alters `Closed` or `Removed` items' state).
  - Zero ADO tag pollution: emits at most one clean `<branch-slug>` tag (or none with `--no-tags`);
    idempotency hash `ado_sync_hash` is stored locally in YAML frontmatter alongside
    `ado_work_item_id`, `ado_url`, and `ado_parent_id`.
  - Duplicate guard: before creating an unlinked child item, checks existing children under the
    confirmed parent for a normalized title match and halts unless `--link-existing` is passed.
  - BMad migration backfill: `--backfill-bmad-tags` resolves existing `story-*` / `bmad-item-*`
    tags under a parent to ADO work item IDs.

Authentication (`--auth auto|entra|pat`, default `auto`): signed-in Azure CLI account first via
`az account get-access-token` (Entra bearer token, never printed), falling back to a PAT from an
environment variable or Windows Credential Manager (never passed on argv).

Requires Python 3.12+. Standard library only — no pip install needed.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import email.utils
import hashlib
import html
import http.client
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

# --------------------------------------------------------------------------------------
# Defaults (auto-detected from git remote / project root; override on the command line)
# --------------------------------------------------------------------------------------

sys.dont_write_bytecode = True

DEFAULT_ORG_URL = ""
DEFAULT_PROJECT = ""
DEFAULT_WORK_ITEM_TYPE = "User Story"
DEFAULT_WORK_ITEM_TYPE_ARG = "auto"
DEFAULT_PAT_ENV = "AZDO_PAT"
DEFAULT_CREDENTIAL_TARGET = "AzureDevOps"
AZURE_DEVOPS_RESOURCE_ID = "499b84ac-1321-427f-aa17-267ca6975798"  # Entra application id of Azure DevOps
API_VERSION = "7.1"
MAX_SLUG_LEN = 48


def find_project_root(start: Path | None = None) -> Path:
    """Nearest ancestor holding `.git`, falling back to nearest `docs/work`, then `start`."""
    current = (start or Path.cwd()).resolve()
    docs_work_root: Path | None = None
    while True:
        if (current / ".git").exists():
            return current
        if docs_work_root is None and (current / "docs" / "work").is_dir():
            docs_work_root = current
        if current.parent == current:
            return docs_work_root or (start or Path.cwd()).resolve()
        current = current.parent


def resolve_default_store(project_root: Path) -> Path:
    """Default worklens store directory: `<project_root>/docs/work`."""
    return project_root / "docs" / "work"


def _cap_slug_on_dash(cleaned: str, max_len: int) -> str:
    if len(cleaned) <= max_len:
        return cleaned
    if cleaned[max_len] == "-":
        return cleaned[:max_len].rstrip("-")
    head = cleaned[:max_len]
    if "-" in head:
        return head.rsplit("-", 1)[0].rstrip("-")
    return head.rstrip("-")


def flatten_branch_name(branch: str, max_len: int = MAX_SLUG_LEN) -> str:
    """Flatten a git branch name into a lowercase hyphenated slug capped at `max_len` on `-` boundaries."""
    cleaned = re.sub(r"[^0-9a-zA-Z]+", "-", branch.strip().lower()).strip("-")
    return _cap_slug_on_dash(cleaned, max_len) or "work"


def _flatten_branch_windows_safe(branch: str, max_len: int = MAX_SLUG_LEN) -> str:
    """Flatten `/` and Windows-unsafe characters to `-` while preserving `.` and `_`, capped on `-` boundaries."""
    cleaned = re.sub(r'[/\\:*?"<>|\s]+', "-", branch.strip().lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return _cap_slug_on_dash(cleaned, max_len) or "work"


def validate_org_url(org_url: str) -> str:
    """Ensure org_url uses HTTPS with a hostname and contains no embedded credentials."""
    cleaned = org_url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError(
            f"Invalid --org-url '{org_url}': must be an https:// URL with a hostname."
        )
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(
            "Invalid --org-url: embedded credentials (user:pass@) are not allowed. "
            "Use `az login` or AZDO_PAT / Windows Credential Manager instead."
        )
    return cleaned


def detect_current_branch(project_root: Path) -> str:
    """Return the currently checked-out git branch name, or raise ValueError on detached HEAD."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(project_root), "branch", "--show-current"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Could not detect current git branch: {exc}") from None
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ValueError(f"Could not detect current git branch ({detail}).")
    branch = proc.stdout.strip()
    if not branch:
        raise ValueError(
            "Detached HEAD detected (no current branch). Check out a branch or pass --branch / --file."
        )
    return branch


def _parse_retry_after(headers: Any, default_delay: float) -> float:
    """Parse numeric seconds or HTTP-date Retry-After header safely, clamped to >= 0."""
    if headers is None:
        return default_delay
    raw = headers.get("Retry-After")
    if not raw:
        return default_delay
    raw_str = str(raw).strip()
    if not raw_str:
        return default_delay
    try:
        return max(0.0, float(raw_str))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        now = datetime.datetime.now(datetime.timezone.utc)
        return max(0.0, (dt - now).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return default_delay


def parse_ado_remote_url(remote_url: str) -> tuple[str | None, str | None]:
    """Extract (org_url, project) from an Azure DevOps git remote URL."""
    url = remote_url.strip()
    if not url:
        return None, None

    # SSH: git@ssh.dev.azure.com:v3/{org}/{project}/{repo}
    ssh_match = re.match(
        r"^(?:ssh://)?[^@]+@ssh\.dev\.azure\.com(?::22)?[:/]v3/([^/]+)/([^/]+)/",
        url,
        re.IGNORECASE,
    )
    if ssh_match:
        org = urllib.parse.unquote(ssh_match.group(1))
        project = urllib.parse.unquote(ssh_match.group(2))
        return f"https://dev.azure.com/{urllib.parse.quote(org, safe='')}", project

    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    parts = [urllib.parse.unquote(p) for p in parsed.path.strip("/").split("/") if p]

    # HTTPS: https://dev.azure.com/{org}/{project}/_git/{repo}
    #    or: https://dev.azure.com/{org}/_git/{project} (shorthand when repo == project)
    if host == "dev.azure.com" and "_git" in parts:
        git_idx = parts.index("_git")
        if git_idx >= 2:
            org = parts[0]
            project = parts[1]
            return f"https://dev.azure.com/{urllib.parse.quote(org, safe='')}", project
        if git_idx == 1 and len(parts) > 2:
            org = parts[0]
            project = parts[2]
            return f"https://dev.azure.com/{urllib.parse.quote(org, safe='')}", project

    # Legacy HTTPS: https://{org}.visualstudio.com/[DefaultCollection/][{project}/]_git/{repo}
    if host.endswith(".visualstudio.com") and "_git" in parts:
        git_idx = parts.index("_git")
        raw_host = parsed.netloc.rsplit("@", 1)[-1].split(":", 1)[0]
        org = urllib.parse.quote(raw_host.split(".", 1)[0], safe="")
        if git_idx >= 1:
            candidate = parts[git_idx - 1]
            if candidate.lower() != "defaultcollection":
                return f"https://dev.azure.com/{org}", candidate
            if len(parts) > git_idx + 1:
                return f"https://dev.azure.com/{org}", parts[git_idx + 1]
        elif git_idx == 0 and len(parts) > 1:
            return f"https://dev.azure.com/{org}", parts[1]

    return None, None


def detect_ado_from_git(project_root: Path) -> tuple[str | None, str | None]:
    """Inspect `git remote get-url origin` to infer Azure DevOps org URL and project."""
    git = shutil.which("git")
    if git is None:
        return None, None
    try:
        result = subprocess.run(
            [git, "-C", str(project_root), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    if result.returncode != 0:
        return None, None
    return parse_ado_remote_url(result.stdout)


REPO_ROOT = find_project_root()
DATED_FOLDER_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")
WORK_ITEM_FILE_RE = re.compile(r"^(\d{2,})-(.+)\.md$", re.IGNORECASE)
BMAD_LEGACY_TAG_PREFIXES = ("story-", "bmad-item-")

FIELD_TITLE = "System.Title"
FIELD_DESCRIPTION = "System.Description"
FIELD_REPRO_STEPS = "Microsoft.VSTS.TCM.ReproSteps"
FIELD_STATE = "System.State"
FIELD_TAGS = "System.Tags"
FIELD_AREA = "System.AreaPath"
FIELD_ITERATION = "System.IterationPath"
FIELD_ASSIGNED_TO = "System.AssignedTo"
FIELD_ACCEPTANCE = "Microsoft.VSTS.Common.AcceptanceCriteria"

# Worklens item status -> Azure DevOps Agile state (never auto-Closed before merge).
STATUS_TO_STATE = {
    "planned": "New",
    "draft": "New",
    "backlog": "New",
    "todo": "New",
    "ready": "New",
    "blocked": "Active",
    "in-progress": "Active",
    "in progress": "Active",
    "wip": "Active",
    "active": "Active",
    "done": "Resolved",
    "built": "Resolved",
    "review": "Resolved",
    "in-review": "Resolved",
    "resolved": "Resolved",
    "complete": "Resolved",
    "completed": "Resolved",
}
DEFAULT_STATE = "New"

STATE_RANK = {
    "new": 0,
    "to do": 0,
    "approved": 1,
    "active": 1,
    "committed": 1,
    "doing": 1,
    "resolved": 2,
    "closed": 3,
    "done": 3,
    "removed": 4,
}
TERMINAL_STATES = {"closed", "removed", "done"}

# Team story-point scale, calibrated on human (not AI) effort.
#   1  ->  4-6h    very small, minimal complexity
#   2  ->  6-12h   small, low complexity
#   3  -> 12-18h   medium, moderate complexity
#   5  -> 18-30h   large, high complexity
#   8+ -> must be split into smaller stories
POINT_BANDS: tuple[tuple[float, int], ...] = ((6.0, 1), (12.0, 2), (18.0, 3), (30.0, 5))
VALID_POINTS = {0.5, *(points for _, points in POINT_BANDS)}
MAX_ESTIMATE_HOURS = POINT_BANDS[-1][0]
DEFAULT_POINTS_FIELD = "Microsoft.VSTS.Scheduling.StoryPoints"  # Scrum process uses ...Scheduling.Effort

_HOURS = re.compile(r"^\s*([\d]+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\s*$", re.IGNORECASE)
_POINTS_HINT = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*)?(?:Story\s*Points|Estimated\s*Effort|Estimate|Effort)(?:\*\*)?\s*[:=]\s*(?:\*\*)?\s*([0-9]+(?:\.[0-9]+)?(?:\s*(?:h|hr|hrs|hour|hours))?)\s*(?:\*\*)?\s*$",
    re.IGNORECASE,
)


class EstimateError(ValueError):
    """An estimate is unusable — bad format, or too large to be a single story."""


def points_from_hours(hours: float, where: str) -> int:
    if hours <= 0:
        raise EstimateError(f"{where}: estimate must be greater than zero (got {hours}h).")
    for upper, points in POINT_BANDS:
        if hours <= upper:
            return points
    raise EstimateError(
        f"{where}: {hours:g}h exceeds the {MAX_ESTIMATE_HOURS:g}h ceiling for a single story "
        "(that is an 8+) — split it into smaller stories rather than forcing a point value."
    )


def parse_points_value(raw: Any, where: str) -> int | float:
    """Accept a point value ('3') or a man-hour estimate ('14h', '20 hours')."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        text = f"{raw:g}"
    else:
        text = str(raw).strip()
    if not text:
        raise EstimateError(f"{where}: empty estimate.")

    hours_match = _HOURS.match(text)
    if hours_match:
        return points_from_hours(float(hours_match.group(1)), where)

    try:
        value = float(text)
    except ValueError:
        raise EstimateError(
            f"{where}: cannot read '{text}' as story points or hours. "
            "Use a point value (1, 2, 3, 5) or hours ('14h')."
        ) from None

    if value not in VALID_POINTS:
        allowed = ", ".join(f"{points:g}" for points in sorted(VALID_POINTS))
        if value > max(VALID_POINTS):
            raise EstimateError(
                f"{where}: {value:g} points is an 8+ — split it into smaller stories. "
                f"Allowed: {allowed}."
            )
        raise EstimateError(f"{where}: {value:g} is not on the scale. Allowed: {allowed}.")
    return int(value) if value.is_integer() else value


def _normalize_lookup_key(key: str) -> str:
    norm = key.strip().replace("\\", "/").lower()
    if norm.startswith("./"):
        norm = norm[2:]
    return norm


def parse_points_arg(spec: str) -> dict[str, str]:
    """Parse '--points 15.2=3,15.4=20h' into normalized lowercase keys."""
    mapping: dict[str, str] = {}
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        if "=" not in token:
            raise EstimateError(f"--points: expected 'story=value', got '{token}'.")
        key, value = token.split("=", 1)
        mapping[_normalize_lookup_key(key)] = value.strip()
    return mapping


def load_points_file(path: Path) -> dict[str, Any]:
    """Read a points map from JSON ({"01": 3}) or plain 'key = value' lines."""
    text = path.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        mapping: dict[str, Any] = {}
        for number, line in enumerate(text.splitlines(), start=1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            if "=" not in line and ":" not in line:
                raise EstimateError(f"{path}:{number}: expected 'story = value', got '{line}'.")
            separator = "=" if "=" in line else ":"
            key, value = line.split(separator, 1)
            mapping[_normalize_lookup_key(key)] = value.strip()
        return mapping
    if not isinstance(data, dict):
        raise EstimateError(f"{path}: expected a JSON object mapping story key -> points.")
    return {_normalize_lookup_key(str(key)): value for key, value in data.items()}


class AdoError(RuntimeError):
    """Azure DevOps REST call failed."""


# --------------------------------------------------------------------------------------
# Markdown -> HTML (Azure DevOps rich-text fields accept a safe HTML subset)
# --------------------------------------------------------------------------------------

_CODE_SPAN = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
_STRIKE = re.compile(r"~~(.+?)~~", re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_ORDERED = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
_HRULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_FENCE = re.compile(r"^\s*```")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")


def _split_table_row(line: str) -> list[str]:
    """Split a GFM 4.10 pipe-table row on unescaped `|` before inline parsing (`\\|` -> `|`)."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        bs = 0
        j = len(s) - 2
        while j >= 0 and s[j] == "\\":
            bs += 1
            j -= 1
        if bs % 2 == 0:
            s = s[:-1]
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            bs_end = i
            while bs_end < len(s) and s[bs_end] == "\\":
                bs_end += 1
            bs_count = bs_end - i
            if bs_end < len(s) and s[bs_end] == "|":
                if bs_count % 2 == 1:
                    buf.append("\\" * (bs_count - 1))
                    buf.append("|")
                else:
                    buf.append("\\" * bs_count)
                    cells.append("".join(buf).strip())
                    buf.clear()
                i = bs_end + 1
                continue
            buf.append("\\" * bs_count)
            i = bs_end
            continue
        if ch == "|":
            cells.append("".join(buf).strip())
            buf.clear()
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _parse_table_header(header_line: str, sep_line: str) -> list[str] | None:
    """Return header cells if `header_line` + `sep_line` start a valid GFM pipe table."""
    if "|" not in header_line or "|" not in sep_line:
        return None
    if not _TABLE_SEP.match(sep_line):
        return None
    headers = _split_table_row(header_line)
    seps = _split_table_row(sep_line)
    if not headers or len(headers) != len(seps):
        return None
    return headers


def _render_inline(text: str) -> str:
    """Escape, then apply inline markdown. Code spans are masked so they stay literal."""
    spans: list[str] = []

    def _mask(match: re.Match[str]) -> str:
        spans.append(match.group(1))
        return f"\x00CODE{len(spans) - 1}\x00"

    masked = _CODE_SPAN.sub(_mask, text)
    out = html.escape(masked, quote=False)

    def _link(match: re.Match[str]) -> str:
        label, target = match.group(1), match.group(2)
        if "\x00CODE" in target:
            raw_target = re.sub(
                r"\x00CODE(\d+)\x00",
                lambda m: spans[int(m.group(1))],
                target,
            )
            if raw_target.startswith(("http://", "https://")):
                safe_target = html.escape(raw_target, quote=True)
                return f'<a href="{safe_target}">{label or safe_target}</a>'
            return f"<code>{label or html.escape(raw_target, quote=True)}</code>"
        if target.startswith(("http://", "https://")):
            # `target` is already HTML-escaped with quote=False above; only escape attribute quotes.
            safe_target = target.replace('"', "&quot;").replace("'", "&#x27;")
            return f'<a href="{safe_target}">{label or target}</a>'
        # Relative repo paths are not resolvable from Azure DevOps; render as literal text.
        return f"<code>{label or target}</code>"

    out = _LINK.sub(_link, out)
    out = _STRIKE.sub(r"<s>\1</s>", out)
    out = _BOLD.sub(r"<strong>\1</strong>", out)
    out = _ITALIC.sub(r"<em>\1</em>", out)

    for index, span in enumerate(spans):
        out = out.replace(f"\x00CODE{index}\x00", f"<code>{html.escape(span, quote=True)}</code>")
    return out


def markdown_to_html(markdown: str) -> str:
    """Convert a practical subset of markdown to the HTML Azure DevOps renders.

    Blank lines do NOT terminate a list (BMad stories use loose lists heavily); a list
    is closed only by a non-list block or end of input, so `<ol>` numbering stays
    continuous. Nested lists are emitted inside their parent `<li>`.
    """
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    parts: list[str] = []
    paragraph: list[str] = []
    # Open lists, outermost first: [indent, tag, li_open].
    stack: list[list[Any]] = []
    in_fence = False
    fence: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            parts.append("<p>" + "<br>".join(_render_inline(line) for line in paragraph) + "</p>")
            paragraph.clear()

    def pop_list() -> None:
        indent, tag, li_open = stack.pop()
        if li_open:
            parts.append("</li>")
        parts.append(f"</{tag}>")

    def close_lists() -> None:
        while stack:
            pop_list()
            if stack and stack[-1][2]:
                # The parent's <li> wrapped the nested list; close it too.
                stack[-1][2] = False
                parts.append("</li>")

    def emit_item(indent: int, tag: str, content: str) -> None:
        while stack and stack[-1][0] > indent:
            pop_list()
            if stack and stack[-1][2]:
                stack[-1][2] = False
                parts.append("</li>")
        if stack and stack[-1][0] == indent and stack[-1][1] != tag:
            pop_list()
        if not stack or stack[-1][0] < indent:
            parts.append(f"<{tag}>")
            stack.append([indent, tag, False])
        elif stack[-1][2]:
            parts.append("</li>")
            stack[-1][2] = False
        parts.append(f"<li>{content}")
        stack[-1][2] = True

    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        if _FENCE.match(raw):
            if in_fence:
                parts.append("<pre><code>" + html.escape("\n".join(fence), quote=False) + "</code></pre>")
                fence.clear()
                in_fence = False
            else:
                flush_paragraph()
                close_lists()
                in_fence = True
            idx += 1
            continue
        if in_fence:
            fence.append(raw)
            idx += 1
            continue

        if not raw.strip():
            flush_paragraph()
            idx += 1
            continue

        if _HRULE.match(raw):
            flush_paragraph()
            close_lists()
            parts.append("<hr>")
            idx += 1
            continue

        heading = _HEADING.match(raw)
        if heading:
            flush_paragraph()
            close_lists()
            level = min(len(heading.group(1)) + 2, 6)
            parts.append(f"<h{level}>{_render_inline(heading.group(2).strip())}</h{level}>")
            idx += 1
            continue

        bullet = _BULLET.match(raw)
        ordered = None if bullet else _ORDERED.match(raw)
        item = bullet or ordered
        if item:
            flush_paragraph()
            emit_item(
                len(item.group(1).expandtabs(4)),
                "ul" if bullet else "ol",
                _render_inline(item.group(2).strip()),
            )
            idx += 1
            continue

        if raw.lstrip().startswith(">"):
            flush_paragraph()
            close_lists()
            parts.append(f"<blockquote>{_render_inline(raw.lstrip()[1:].strip())}</blockquote>")
            idx += 1
            continue

        table_headers = _parse_table_header(raw, lines[idx + 1]) if idx + 1 < len(lines) else None
        if table_headers is not None:
            flush_paragraph()
            close_lists()
            col_count = len(table_headers)
            table_html = [
                "<table><thead><tr>",
                "".join(f"<th>{_render_inline(cell)}</th>" for cell in table_headers),
                "</tr></thead>",
            ]
            body_rows: list[str] = []
            j = idx + 2
            while j < len(lines):
                row_line = lines[j]
                if (
                    not row_line.strip()
                    or _FENCE.match(row_line)
                    or _HRULE.match(row_line)
                    or _HEADING.match(row_line)
                    or _BULLET.match(row_line)
                    or _ORDERED.match(row_line)
                    or row_line.lstrip().startswith(">")
                    or "|" not in row_line
                ):
                    break
                cells = _split_table_row(row_line)
                if len(cells) < col_count:
                    cells.extend([""] * (col_count - len(cells)))
                elif len(cells) > col_count:
                    cells = cells[:col_count]
                body_rows.append("<tr>" + "".join(f"<td>{_render_inline(cell)}</td>" for cell in cells) + "</tr>")
                j += 1
            if body_rows:
                table_html.append("<tbody>")
                table_html.extend(body_rows)
                table_html.append("</tbody>")
            table_html.append("</table>")
            parts.append("".join(table_html))
            idx = j
            continue

        indent = len(raw) - len(raw.lstrip())
        if stack and indent > stack[-1][0]:
            # Continuation text belonging to the current list item.
            parts.append("<br>" + _render_inline(raw.strip()))
            idx += 1
            continue

        close_lists()
        paragraph.append(raw.strip())
        idx += 1

    if in_fence and fence:
        parts.append("<pre><code>" + html.escape("\n".join(fence), quote=False) + "</code></pre>")
    flush_paragraph()
    close_lists()
    return "".join(parts)


# --------------------------------------------------------------------------------------
# Story model + markdown parsing + unified discovery + frontmatter metadata write-back
# --------------------------------------------------------------------------------------


@dataclass
class WorkItem:
    folder: str
    branch_slug: str
    number: str
    slug: str
    title: str
    status: str
    record_type: str
    request_md: str
    dod_md: str
    done_why_md: str
    verification_md: str
    overview_md: str
    source: str
    record_path: Path
    type_explicit: bool = False
    points_hint: str = ""
    points: int | float | None = None
    ado_work_item_id: int | None = None
    ado_url: str = ""
    ado_parent_id: int | None = None
    ado_sync_hash: str = ""

    @property
    def group(self) -> str:
        return self.folder

    @property
    def is_synced(self) -> bool:
        return self.ado_work_item_id is not None

    @property
    def is_bug(self) -> bool:
        norm_type = self.record_type.strip().lower()
        if self.type_explicit:
            return norm_type in {"bug", "bugfix"}
        if norm_type in {"bug", "bugfix"}:
            return True
        if self.slug.lower().startswith(("bug-", "fix-")):
            return True
        return self.branch_slug.lower().startswith(("bug-", "fix-"))

    @property
    def key(self) -> str:
        return f"{self.folder}/{self.number}"

    @property
    def display_label(self) -> str:
        return f"{self.branch_slug} #{self.number}"

    @property
    def work_item_title(self) -> str:
        return self.title

    def description_markdown(self, include_context: bool = True) -> str:
        blocks: list[str] = []
        if include_context and self.overview_md:
            blocks.append("### Feature Overview\n\n" + self.overview_md)
        if self.request_md:
            blocks.append("### Request\n\n" + self.request_md)
        if self.done_why_md:
            blocks.append("### What Was Done & Why\n\n" + self.done_why_md)
        blocks.append(f"---\n\n_Synced from `{self.source}` (`{self.key}`)._")
        return "\n\n".join(blocks)

    def acceptance_criteria_markdown(self) -> str:
        blocks: list[str] = []
        if self.dod_md:
            blocks.append(self.dod_md)
        if self.verification_md:
            blocks.append("### Verification & Review\n\n" + self.verification_md)
        return "\n\n".join(blocks)


def resolve_work_item_type(item: WorkItem, work_item_type_arg: str = DEFAULT_WORK_ITEM_TYPE_ARG) -> str:
    """Resolve ADO work item type: 'auto' maps bug records to Bug and others to User Story."""
    override = (work_item_type_arg or "").strip()
    if override and override.lower() != "auto":
        return override
    return "Bug" if item.is_bug else DEFAULT_WORK_ITEM_TYPE


def build_ado_work_item_url(org_url: str, project: str, work_item_id: int) -> str:
    """Build the deterministic Azure DevOps web URL for a work item."""
    return f"{org_url.rstrip('/')}/{urllib.parse.quote(project, safe='')}/_workitems/edit/{work_item_id}"


def _relative_source(path: Path, store: Path | None = None) -> str:
    resolved = path.resolve()
    candidates = [REPO_ROOT]
    if store is not None:
        store_resolved = store.resolve()
        candidates.extend([store_resolved.parent, store_resolved])
    for root in candidates:
        try:
            return str(resolved.relative_to(root)).replace("\\", "/")
        except ValueError:
            continue
    return str(path).replace("\\", "/")


def _normalize_slug(raw: str) -> str:
    slug = re.sub(r"[^0-9a-zA-Z._-]+", "-", raw.strip().lower()).strip("-")
    return slug or "item"


def _parse_optional_int(raw: str) -> int | None:
    cleaned = raw.strip()
    if not cleaned or cleaned.lower() in {"null", "none", "~"}:
        return None
    try:
        value = int(cleaned)
    except ValueError:
        return None
    return value if value > 0 else None


def _split_frontmatter(text: str) -> tuple[str, str, str] | None:
    """Split text into (opening_delim, header, rest_from_closing_delim) using line-anchored `---`."""
    open_match = re.match(r"^---[ \t]*(\r?\n)", text)
    if open_match is None:
        return None
    close_match = re.search(r"^---[ \t]*(\r?\n|\Z)", text[open_match.end() :], re.MULTILINE)
    if close_match is None:
        return None
    opening = text[: open_match.end()]
    header = text[open_match.end() : open_match.end() + close_match.start()]
    rest = text[open_match.end() + close_match.start() :]
    return opening, header, rest


def _strip_frontmatter(text: str) -> str:
    parts = _split_frontmatter(text)
    if parts is None:
        return text
    _, _, rest = parts
    close_line = re.match(r"^---[ \t]*(\r?\n|\Z)", rest)
    return rest[close_line.end() :] if close_line is not None else rest


def _unescape_yaml_double_quoted(raw: str) -> str:
    escapes = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "/": "/"}
    return re.sub(r"\\(.)", lambda m: escapes.get(m.group(1), m.group(1)), raw)


def _frontmatter_value(text: str, key: str) -> str:
    """Read a simple scalar frontmatter value without requiring a YAML dependency."""
    parts = _split_frontmatter(text.lstrip("\ufeff"))
    if parts is None:
        return ""

    _, header, _ = parts
    match = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", header, re.MULTILINE)
    if not match:
        return ""

    value = match.group(1).strip()
    if not value:
        return ""
    if value[0] == "'":
        sq_match = re.match(r"^'((?:''|[^'])*)'(?:[ \t]*(?:#.*)?)?$", value)
        if sq_match:
            return sq_match.group(1).replace("''", "'")
    elif value[0] == '"':
        dq_match = re.match(r'^"((?:\\.|[^"\\])*)"(?:[ \t]*(?:#.*)?)?$', value)
        if dq_match:
            return _unescape_yaml_double_quoted(dq_match.group(1))
    if value.startswith("#"):
        return ""
    return re.sub(r"[ \t]+#.*$", "", value).strip()


def _read_ado_frontmatter(raw_text: str) -> tuple[int | None, str, int | None, str]:
    work_item_id = _parse_optional_int(_frontmatter_value(raw_text, "ado_work_item_id"))
    ado_url = _frontmatter_value(raw_text, "ado_url").strip()
    parent_id = _parse_optional_int(_frontmatter_value(raw_text, "ado_parent_id"))
    sync_hash = _frontmatter_value(raw_text, "ado_sync_hash").strip()
    return work_item_id, ado_url, parent_id, sync_hash


def write_ado_metadata(
    path: Path,
    work_item_id: int,
    ado_url: str,
    parent_id: int | None,
    sync_hash: str | None = None,
) -> bool:
    """Atomically record ado_work_item_id, ado_url, and optionally ado_parent_id/ado_sync_hash.

    Preserves UTF-8 BOM, CRLF/LF line endings, unrelated frontmatter keys, and the entire
    document body verbatim. Prepends clean YAML frontmatter if the file does not have one.
    Returns True if the file was updated.
    """
    raw_bytes = path.read_bytes()
    has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    text = raw_bytes[3:].decode("utf-8") if has_bom else raw_bytes.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"

    escaped_url = ado_url.replace("'", "''")
    meta_values: dict[str, str] = {
        "ado_work_item_id": str(work_item_id),
        "ado_url": f"'{escaped_url}'",
    }
    meta_order: list[str] = ["ado_work_item_id", "ado_url"]
    if parent_id is not None:
        meta_values["ado_parent_id"] = str(parent_id)
        meta_order.append("ado_parent_id")
    if sync_hash:
        meta_values["ado_sync_hash"] = sync_hash
        meta_order.append("ado_sync_hash")

    parts = _split_frontmatter(text)
    if parts is not None:
        opening, header, rest = parts
        target_pattern = re.compile(rf"^({'|'.join(meta_order)}):[ \t]*")

        seen: set[str] = set()
        updated_lines: list[str] = []
        skip_continuations = False
        pending_blanks: list[str] = []
        for line in header.splitlines(keepends=True):
            if skip_continuations:
                if line.strip() == "":
                    pending_blanks.append(line)
                    continue
                if re.match(r"^[ \t]+", line):
                    pending_blanks.clear()
                    continue
                if pending_blanks:
                    updated_lines.extend(pending_blanks)
                    pending_blanks.clear()
                skip_continuations = False
            key_match = target_pattern.match(line)
            if key_match:
                key = key_match.group(1)
                skip_continuations = True
                if key in seen:
                    continue
                seen.add(key)
                line_eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else eol)
                updated_lines.append(f"{key}: {meta_values[key]}{line_eol}")
            else:
                updated_lines.append(line)
        if pending_blanks:
            updated_lines.extend(pending_blanks)

        if updated_lines and not updated_lines[-1].endswith(("\n", "\r")):
            updated_lines[-1] = updated_lines[-1] + eol

        for key in meta_order:
            if key not in seen:
                updated_lines.append(f"{key}: {meta_values[key]}{eol}")

        new_text = opening + "".join(updated_lines) + rest
    else:
        meta_lines = "".join(f"{key}: {meta_values[key]}{eol}" for key in meta_order)
        frontmatter = f"---{eol}{meta_lines}---{eol}"
        separator = eol if text and not text.startswith(("\n", "\r\n")) else ""
        new_text = frontmatter + separator + text

    new_bytes = (b"\xef\xbb\xbf" if has_bom else b"") + new_text.encode("utf-8")
    if new_bytes == raw_bytes:
        return False

    orig_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(new_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        if orig_mode is not None:
            os.chmod(tmp_path, orig_mode)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return True


def _section(body: str, heading_pattern: str) -> str:
    """Return the body of the first `## <heading>` section matching `heading_pattern` (fence-aware)."""
    target_re = re.compile(rf"^##\s+{heading_pattern}(?:\s|$)", re.IGNORECASE)
    any_h2_re = re.compile(r"^##\s+")
    fence_char: str | None = None
    fence_len = 0
    capturing = False
    captured: list[str] = []

    for line in body.splitlines():
        fence_match = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)
            if fence_char is None:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                fence_char, fence_len = None, 0
            if capturing:
                captured.append(line)
            continue

        if fence_char is None:
            if not capturing and target_re.match(line):
                capturing = True
                continue
            if capturing and any_h2_re.match(line):
                break

        if capturing:
            captured.append(line)

    if not capturing:
        return ""
    cleaned = re.sub(r"<!--.*?-->", "", "\n".join(captured), flags=re.DOTALL)
    return cleaned.strip()


def _extract_points_hint_from_body(body: str) -> str:
    """Scan non-fenced markdown body lines for an explicit numeric/hours estimate hint."""
    fence_char: str | None = None
    fence_len = 0
    for line in body.splitlines():
        fence_match = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)
            if fence_char is None:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                fence_char, fence_len = None, 0
            continue
        if fence_char is not None:
            continue
        match = _POINTS_HINT.match(line)
        if match:
            return match.group(1).strip()
    return ""


def _extract_heading_title(body: str) -> str:
    match = re.search(r"^#\s+(.+?)\s*$", body, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _read_overview(folder_path: Path) -> str:
    overview_path = folder_path / "00-overview.md"
    if not overview_path.is_file():
        return ""
    raw = overview_path.read_text(encoding="utf-8-sig")
    body = _strip_frontmatter(raw).strip()
    body = re.sub(r"^#\s+[^\n]*\n?", "", body, count=1).strip()
    return body


def parse_work_file(path: Path, store: Path | None = None, overview_md: str | None = None) -> WorkItem:
    """Parse one `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md` file into a WorkItem."""
    raw = path.read_text(encoding="utf-8-sig")
    body = _strip_frontmatter(raw)

    folder_name = path.parent.name
    folder_match = DATED_FOLDER_RE.match(folder_name)
    branch_slug = folder_match.group(2) if folder_match else _normalize_slug(folder_name)

    file_match = WORK_ITEM_FILE_RE.match(path.name)
    file_num = file_match.group(1) if file_match else "01"
    file_slug = file_match.group(2) if file_match else _normalize_slug(path.stem)

    fm_id = _frontmatter_value(raw, "id").strip()
    number = fm_id or file_num
    raw_type = _frontmatter_value(raw, "type").strip().lower()
    type_explicit = bool(raw_type)
    record_type = raw_type or "feature"
    status = _frontmatter_value(raw, "status").strip().lower() or "planned"

    ado_id, ado_url, ado_parent_id, ado_sync_hash = _read_ado_frontmatter(raw)
    title = _extract_heading_title(body) or file_slug.replace("-", " ").title()

    request_md = _section(body, r"Request")
    dod_md = _section(body, r"Definition\s+of\s+Done")
    done_why_md = _section(body, r"What\s+Was\s+Done(?:\s*&\s*Why|\s+and\s+Why)?")
    verification_md = _section(body, r"Verification(?:\s*&\s*Review|\s+and\s+Review)?")

    if not any((request_md, dod_md, done_why_md, verification_md)):
        fallback_body = re.sub(r"^#\s+[^\n]*\n?", "", body.strip(), count=1).strip()
        if fallback_body:
            request_md = fallback_body

    points_hint = _frontmatter_value(raw, "points").strip() or _frontmatter_value(raw, "estimate").strip()
    if not points_hint:
        points_hint = _extract_points_hint_from_body(body)

    if overview_md is None:
        overview_md = "" if path.name.lower() == "00-overview.md" else _read_overview(path.parent)

    return WorkItem(
        folder=folder_name,
        branch_slug=branch_slug,
        number=number,
        slug=file_slug,
        title=title,
        status=status,
        record_type=record_type,
        request_md=request_md,
        dod_md=dod_md,
        done_why_md=done_why_md,
        verification_md=verification_md,
        overview_md=overview_md,
        source=_relative_source(path, store),
        record_path=path.resolve(),
        type_explicit=type_explicit,
        points_hint=points_hint,
        ado_work_item_id=ado_id,
        ado_url=ado_url,
        ado_parent_id=ado_parent_id,
        ado_sync_hash=ado_sync_hash,
    )


def _dated_folders(store: Path) -> list[Path]:
    if not store.is_dir():
        return []
    folders = [
        entry
        for entry in store.iterdir()
        if entry.is_dir() and DATED_FOLDER_RE.match(entry.name)
    ]
    folders.sort(key=lambda p: p.name)
    return folders


def resolve_branch_folder(store: Path, branch_spec: str, *, allow_newest: bool = False) -> Path:
    """Resolve a `--branch` or `--current-branch` value to one dated folder under `store`.

    When `allow_newest=True` (used by `--current-branch`), returns the newest matching dated
    folder. When `allow_newest=False` (explicit `--branch`), fails loudly if a bare branch slug
    matches more than one dated folder so reused branch names across dates are never ambiguous.
    """
    folders = _dated_folders(store)
    cleaned = branch_spec.strip().strip("/\\")
    if not cleaned:
        raise ValueError("Branch name or work folder cannot be empty.")

    exact = [f for f in folders if f.name.lower() == cleaned.lower()]
    if len(exact) == 1:
        return exact[0]

    strict_slug = flatten_branch_name(cleaned).lower()
    win_slug = _flatten_branch_windows_safe(cleaned).lower()
    candidate_slugs = {strict_slug, win_slug}
    matches = [
        f
        for f in folders
        if (m := DATED_FOLDER_RE.match(f.name)) is not None and m.group(2).lower() in candidate_slugs
    ]
    if not matches:
        raise ValueError(f"No work folder under {store} matches branch '{branch_spec}' (slug '{strict_slug}').")
    if len(matches) == 1:
        return matches[0]
    if allow_newest:
        return matches[-1]
    names = ", ".join(f.name for f in matches)
    raise ValueError(
        f"Ambiguous branch '{branch_spec}': multiple dated folders match ({names}). "
        "Pass the full YYYY-MM-DD-<branch-slug> folder name via --branch or --group."
    )


def collect_folder_items(folder_path: Path, store: Path) -> list[WorkItem]:
    overview_md = _read_overview(folder_path)
    candidates: list[tuple[int, str, Path]] = []
    for entry in folder_path.iterdir():
        if not entry.is_file():
            continue
        match = WORK_ITEM_FILE_RE.match(entry.name)
        if not match:
            continue
        num = int(match.group(1))
        if num == 0:
            continue
        candidates.append((num, entry.name.lower(), entry))
    candidates.sort()
    return [parse_work_file(path, store=store, overview_md=overview_md) for _, _, path in candidates]


def discover_work_items(store: Path) -> list[WorkItem]:
    items: list[WorkItem] = []
    for folder in _dated_folders(store):
        items.extend(collect_folder_items(folder, store))
    return items


def _resolve_input_file(raw: str, store: Path | None = None) -> Path:
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate.resolve()
    from_cwd = candidate.resolve()
    if from_cwd.is_file():
        return from_cwd
    from_repo = (REPO_ROOT / candidate).resolve()
    if from_repo.is_file():
        return from_repo
    if store is not None:
        from_store = (store / candidate).resolve()
        if from_store.is_file():
            return from_store
    return from_repo


def collect_file_items(file_args: Sequence[str], store: Path) -> list[WorkItem]:
    items: list[WorkItem] = []
    seen: set[Path] = set()
    for raw in file_args:
        candidate = _resolve_input_file(raw, store)
        if not candidate.is_file():
            raise FileNotFoundError(f"Work file not found: {raw}")
        if candidate in seen:
            continue
        seen.add(candidate)
        items.append(parse_work_file(candidate, store=store))
    return items


def group_sort_key(group_name: str) -> tuple[str]:
    return (group_name.lower(),)


def normalize_title(title: str) -> str:
    """Normalize a work item title for duplicate detection (case-, dash-, and whitespace-insensitive)."""
    cleaned = title.strip().lower().replace("\u2014", "-").replace("\u2013", "-")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def resolve_target_state(current_state: str | None, desired_state: str | None) -> str | None:
    """Return target ADO state enforcing monotonic progression; never regresses or alters terminal states."""
    if not desired_state:
        return None
    if not current_state or not current_state.strip():
        return desired_state
    cur_norm = current_state.strip().lower()
    des_norm = desired_state.strip().lower()
    if cur_norm in TERMINAL_STATES:
        return None
    if cur_norm == des_norm:
        return None
    cur_rank = STATE_RANK.get(cur_norm)
    des_rank = STATE_RANK.get(des_norm)
    if cur_rank is None and des_norm == "new":
        return None
    if cur_rank is not None and des_rank is not None and des_rank <= cur_rank:
        return None
    return desired_state

def map_state(status: str) -> str:
    normalized = re.sub(r"\s+", " ", status.strip().lower())
    normalized = re.sub(r"^[^\w]+|[^\w)]+$", "", normalized)
    for token, state in STATUS_TO_STATE.items():
        if normalized == token or normalized.startswith(token + " "):
            return state
    return DEFAULT_STATE


# --------------------------------------------------------------------------------------
# Azure DevOps REST client
# --------------------------------------------------------------------------------------


class AdoClient:
    RETRY_STATUS = {429, 500, 502, 503, 504}

    def __init__(
        self,
        org_url: str,
        project: str,
        authorization: str,
        auth_method: str = "PAT",
        timeout: int = 60,
    ) -> None:
        self._org_url = org_url.rstrip("/")
        self._project = project
        self._auth = authorization
        self._auth_method = auth_method
        self._timeout = timeout

    def _request(
        self,
        method: str,
        url: str,
        payload: Any = None,
        content_type: str = "application/json",
        *,
        creating: bool = False,
    ) -> Any:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        last_error: Exception | None = None

        for attempt in range(5):
            request = urllib.request.Request(url, data=body, method=method)
            request.add_header("Authorization", self._auth)
            request.add_header("Accept", "application/json")
            if body is not None:
                request.add_header("Content-Type", content_type)
            try:
                with urllib.request.urlopen(request, timeout=self._timeout) as response:
                    status = getattr(response, "status", None)
                    if status == 203:
                        if self._auth_method == "Entra":
                            hint = (
                                "Check `az account show` is the right account (run `az login` again if "
                                "the session expired) and that it can read and write work items in the project."
                            )
                        else:
                            hint = "Check the token is valid, not expired, and has Work Items (Read & Write) scope."
                        raise AdoError(
                            f"Azure DevOps rejected the {self._auth_method} credential (401/203). {hint}"
                        )
                    if creating:
                        try:
                            result = json.loads(response.read().decode("utf-8"))
                        except (UnicodeError, json.JSONDecodeError, http.client.HTTPException, OSError) as exc:
                            raise AdoError("Create outcome unknown. Check the parent before retrying.") from exc
                        if not isinstance(result, dict) or type(result.get("id")) is not int or result["id"] <= 0:
                            raise AdoError("Create response lacks a valid ID. Check the parent before retrying.")
                        return result
                    raw = response.read().decode("utf-8")
                    if not raw:
                        return {}
                    try:
                        return json.loads(raw)
                    except json.JSONDecodeError as exc:
                        raise AdoError(
                            f"{method} {url} -> HTTP {status or 'unknown'} returned non-JSON response: {raw[:500]}"
                        ) from exc
            except urllib.error.HTTPError as exc:
                if creating and exc.code >= 500:
                    raise AdoError(f"Create outcome unknown (HTTP {exc.code}). Check the parent before retrying.") from None
                detail = exc.read().decode("utf-8", errors="replace")
                if exc.code == 401 or exc.code == 203:
                    if self._auth_method == "Entra":
                        hint = (
                            "Check `az account show` is the right account (run `az login` again if "
                            "the session expired) and that it can read and write work items in the project."
                        )
                    else:
                        hint = "Check the token is valid, not expired, and has Work Items (Read & Write) scope."
                    raise AdoError(
                        f"Azure DevOps rejected the {self._auth_method} credential (401/203). {hint}"
                    ) from None
                if exc.code in self.RETRY_STATUS and attempt < 4:
                    delay = _parse_retry_after(exc.headers, float(2**attempt))
                    time.sleep(min(delay, 30.0))
                    last_error = AdoError(f"{method} {url} -> HTTP {exc.code}: {detail[:500]}")
                    continue
                raise AdoError(f"{method} {url} -> HTTP {exc.code}: {detail[:2000]}") from None
            except urllib.error.URLError as exc:
                if creating:
                    raise AdoError(f"Create outcome unknown ({exc.reason}). Check the parent before retrying.") from None
                if attempt < 4:
                    time.sleep(2**attempt)
                    last_error = AdoError(f"{method} {url} -> {exc.reason}")
                    continue
                raise AdoError(f"{method} {url} -> {exc.reason}") from None

            except (http.client.HTTPException, OSError) as exc:
                if creating:
                    raise AdoError("Create outcome unknown. Check the parent before retrying.") from exc
                raise AdoError(f"{method} {url} -> {exc}") from exc

        raise last_error or AdoError(f"{method} {url} failed")

    def get_work_item(self, work_item_id: int, expand: str | None = None) -> dict[str, Any]:
        query = {"api-version": API_VERSION}
        if expand:
            query["$expand"] = expand
        url = f"{self._org_url}/_apis/wit/workitems/{work_item_id}?{urllib.parse.urlencode(query)}"
        return self._request("GET", url)

    def get_work_items_batch(self, ids: Sequence[int], fields: Sequence[str]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        url = (
            f"{self._org_url}/{urllib.parse.quote(self._project, safe='')}"
            f"/_apis/wit/workitemsbatch?api-version={API_VERSION}"
        )
        for start in range(0, len(ids), 190):
            chunk = list(ids[start : start + 190])
            payload = {"ids": chunk, "fields": list(fields), "errorPolicy": "Omit"}
            raw_items = self._request("POST", url, payload).get("value") or []
            results.extend(
                item for item in raw_items if isinstance(item, dict) and item.get("id") is not None
            )
        return results

    def get_classification_nodes(self, structure: str, depth: int = 6) -> dict[str, Any]:
        query = {"api-version": API_VERSION, "$depth": str(depth)}
        url = (
            f"{self._org_url}/{urllib.parse.quote(self._project, safe='')}"
            f"/_apis/wit/classificationnodes/{urllib.parse.quote(structure, safe='')}?{urllib.parse.urlencode(query)}"
        )
        return self._request("GET", url)

    def create_work_item(
        self,
        work_item_type: str,
        operations: list[dict[str, Any]],
        bypass_rules: bool = False,
    ) -> dict[str, Any]:
        query = {"api-version": API_VERSION}
        if bypass_rules:
            query["bypassRules"] = "true"
        url = (
            f"{self._org_url}/{urllib.parse.quote(self._project, safe='')}/_apis/wit/workitems/"
            f"${urllib.parse.quote(work_item_type, safe='')}?{urllib.parse.urlencode(query)}"
        )
        return self._request("POST", url, operations, content_type="application/json-patch+json", creating=True)

    def update_work_item(
        self,
        work_item_id: int,
        operations: list[dict[str, Any]],
        bypass_rules: bool = False,
    ) -> dict[str, Any]:
        query = {"api-version": API_VERSION}
        if bypass_rules:
            query["bypassRules"] = "true"
        url = f"{self._org_url}/_apis/wit/workitems/{work_item_id}?{urllib.parse.urlencode(query)}"
        return self._request("PATCH", url, operations, content_type="application/json-patch+json")


# --------------------------------------------------------------------------------------
# Sync
# --------------------------------------------------------------------------------------


def parse_tags(value: str | None) -> list[str]:
    return [tag.strip() for tag in (value or "").split(";") if tag.strip()]


def identity_matches(current: Any, desired: str) -> bool:
    """System.AssignedTo comes back as an identity object, not the string we send."""
    if not desired:
        return True
    if current is None:
        return False
    if isinstance(current, str):
        candidates = [current]
    else:
        candidates = [
            str(current.get(key, ""))
            for key in ("uniqueName", "mailAddress", "displayName", "principalName")
        ]
    wanted = desired.strip().lower()
    return any(value.strip().lower() == wanted for value in candidates if value)


def _extract_identity_value(value: Any) -> str | None:
    """Resolve an Azure DevOps identity object or string to a clean assignee string, or None."""
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, dict):
        if value.get("inactive") is True:
            return None
        for key in ("uniqueName", "mailAddress", "principalName", "displayName"):
            raw = value.get(key)
            if isinstance(raw, str):
                stripped = raw.strip()
                if stripped:
                    return stripped
    return None


def _inspect_parent_create_defaults(
    parent: dict[str, Any] | None,
    target_project: str | None = None,
) -> tuple[dict[str, str], set[str]]:
    """Extract create-time defaults and cross-project skipped classification fields from a parent."""
    if not isinstance(parent, dict):
        return {}, set()
    fields = parent.get("fields")
    if not isinstance(fields, dict):
        return {}, set()

    defaults: dict[str, str] = {}
    skipped_cross_project: set[str] = set()
    raw_parent_project = fields.get("System.TeamProject")
    parent_project = raw_parent_project.strip() if isinstance(raw_parent_project, str) else ""
    expected_project = target_project.strip() if isinstance(target_project, str) else ""
    project_mismatch = bool(
        parent_project
        and expected_project
        and parent_project.lower() != expected_project.lower()
    )
    for field_name in (FIELD_AREA, FIELD_ITERATION):
        raw = fields.get(field_name)
        if not isinstance(raw, str):
            continue
        stripped = raw.strip()
        if not stripped:
            continue
        root_segment = stripped.split("\\", 1)[0].strip()
        root_mismatch = bool(
            expected_project and root_segment.lower() != expected_project.lower()
        )
        if project_mismatch or root_mismatch:
            skipped_cross_project.add(field_name)
        else:
            defaults[field_name] = stripped

    assignee = _extract_identity_value(fields.get(FIELD_ASSIGNED_TO))
    if assignee:
        defaults[FIELD_ASSIGNED_TO] = assignee
    return defaults, skipped_cross_project


def _resolve_create_fields(
    desired_fields: dict[str, Any],
    parent_defaults: dict[str, str],
) -> dict[str, Any]:
    """Return create-time fields with parent defaults applied for omitted CLI flags."""
    resolved = dict(desired_fields)
    for field_name in (FIELD_AREA, FIELD_ITERATION, FIELD_ASSIGNED_TO):
        existing = resolved.get(field_name)
        if isinstance(existing, str):
            stripped = existing.strip()
            if stripped:
                resolved[field_name] = stripped
                continue
            resolved.pop(field_name, None)
        elif existing is not None:
            continue
        if field_name in parent_defaults:
            resolved[field_name] = parent_defaults[field_name]
    return resolved


def _format_create_fields_summary(
    create_fields: dict[str, Any],
    desired_fields: dict[str, Any],
    offline: bool = False,
    skipped_cross_project: Iterable[str] = (),
) -> str:
    skipped_set = set(skipped_cross_project)
    parts: list[str] = []
    for label, field_name in (
        ("assignee", FIELD_ASSIGNED_TO),
        ("iteration", FIELD_ITERATION),
        ("area", FIELD_AREA),
    ):
        value = create_fields.get(field_name)
        if isinstance(value, str) and value.strip():
            raw_desired = desired_fields.get(field_name)
            is_override = isinstance(raw_desired, str) and bool(raw_desired.strip())
            source = "override" if is_override else "inherited"
            parts.append(f"{label}={value.strip()} ({source})")
        elif offline:
            parts.append(f"{label}=(parent unknown; offline)")
        elif field_name in skipped_set:
            parts.append(f"{label}=(skipped; cross-project parent)")
        else:
            parts.append(f"{label}=(unset)")
    return ", ".join(parts)


def build_desired(
    item: WorkItem,
    args: argparse.Namespace,
    *,
    existing_work_item_type: str | None = None,
) -> dict[str, Any]:
    description = markdown_to_html(item.description_markdown(include_context=not args.no_context))
    acceptance_md = item.acceptance_criteria_markdown()
    acceptance = markdown_to_html(acceptance_md) if acceptance_md else ""
    state = map_state(item.status) if not args.no_state else None
    work_item_type = (
        existing_work_item_type.strip()
        if isinstance(existing_work_item_type, str) and existing_work_item_type.strip()
        else resolve_work_item_type(item, getattr(args, "work_item_type", DEFAULT_WORK_ITEM_TYPE_ARG))
    )
    description_field = FIELD_REPRO_STEPS if work_item_type.strip().lower() == "bug" else FIELD_DESCRIPTION

    tags: list[str] = []
    if not getattr(args, "no_tags", False) and item.branch_slug:
        tags.append(item.branch_slug)
    for raw_tag in getattr(args, "extra_tag", ()):
        cleaned = str(raw_tag).strip()
        if cleaned and not any(existing.lower() == cleaned.lower() for existing in tags):
            tags.append(cleaned)

    payload: dict[str, Any] = {
        FIELD_TITLE: item.work_item_title,
        description_field: description,
        FIELD_ACCEPTANCE: acceptance,
    }
    if state:
        payload[FIELD_STATE] = state
    # Only sent when supplied (non-blank), so an unset flag never wipes a value set by hand in ADO.
    area_path = args.area_path.strip() if isinstance(args.area_path, str) else ""
    iteration_path = args.iteration_path.strip() if isinstance(args.iteration_path, str) else ""
    assigned_to = args.assigned_to.strip() if isinstance(args.assigned_to, str) else ""
    if area_path:
        payload[FIELD_AREA] = area_path
    if iteration_path:
        payload[FIELD_ITERATION] = iteration_path
    if assigned_to:
        payload[FIELD_ASSIGNED_TO] = assigned_to
    if item.points is not None:
        payload[args.points_field] = item.points

    # Hash only the rendered HTML body fields + title/type that are not fetched in batch live checks,
    # so omitting ephemeral CLI flags (e.g. --points-default) never forces redundant HTML overwrites.
    hash_input = {
        FIELD_TITLE: item.work_item_title,
        description_field: description,
        FIELD_ACCEPTANCE: acceptance,
        "work_item_type": work_item_type.lower(),
    }
    digest = hashlib.sha256(
        json.dumps(hash_input, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]

    return {"fields": payload, "tags": tags, "hash": digest, "state": state}


def _ado_record_from_item(item: dict[str, Any]) -> dict[str, Any]:
    fields = item.get("fields", {})
    tags = parse_tags(fields.get(FIELD_TAGS))
    bmad_legacy_tags = [
        tag for tag in tags if tag.lower().startswith(BMAD_LEGACY_TAG_PREFIXES)
    ]
    return {
        "id": item["id"],
        "fields": fields,
        "tags": tags,
        "bmad_legacy_tags": bmad_legacy_tags,
    }


def _batch_fields(points_field: str) -> list[str]:
    return [
        FIELD_TITLE,
        FIELD_STATE,
        FIELD_TAGS,
        FIELD_AREA,
        FIELD_ITERATION,
        FIELD_ASSIGNED_TO,
        points_field,
        "System.WorkItemType",
        "System.TeamProject",
    ]


def find_existing_children(
    client: AdoClient, parent_id: int, points_field: str = DEFAULT_POINTS_FIELD
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fetch parent (with relations) and return (parent_work_item, normalized_child_records)."""
    parent = client.get_work_item(parent_id, expand="relations")
    child_ids: list[int] = []
    for relation in parent.get("relations") or []:
        if relation.get("rel") != "System.LinkTypes.Hierarchy-Forward":
            continue
        match = re.search(r"/workItems/(\d+)$", relation.get("url", ""), re.IGNORECASE)
        if match:
            child_ids.append(int(match.group(1)))

    if not child_ids:
        return parent, []

    items = client.get_work_items_batch(child_ids, _batch_fields(points_field))
    return parent, [_ado_record_from_item(item) for item in items]


def _index_children(records: Sequence[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_norm_title: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        raw_title = str(record["fields"].get(FIELD_TITLE) or "")
        norm = normalize_title(raw_title)
        if norm:
            by_norm_title.setdefault(norm, []).append(record)
    return by_norm_title


def inspect_bmad_tag_children(
    parent_id: int,
    records: Sequence[dict[str, Any]],
    org_url: str,
    project: str,
) -> list[dict[str, Any]]:
    """Return all child work items under `parent_id` carrying legacy BMad `story-*` / `bmad-item-*` tags."""
    matches: list[dict[str, Any]] = []
    for record in records:
        legacy_tags = list(record.get("bmad_legacy_tags") or ())
        if not legacy_tags:
            continue
        wid = record["id"]
        fields = record.get("fields") or {}
        matches.append(
            {
                "ado_work_item_id": wid,
                "ado_parent_id": parent_id,
                "ado_url": build_ado_work_item_url(org_url, project, wid),
                "title": str(fields.get(FIELD_TITLE) or ""),
                "state": str(fields.get(FIELD_STATE) or ""),
                "work_item_type": str(fields.get("System.WorkItemType") or ""),
                "legacy_tags": legacy_tags,
            }
        )
    matches.sort(key=lambda entry: entry["ado_work_item_id"])
    return matches


def _candidate_legacy_tags_for_markdown(path: Path, raw_text: str) -> set[str]:
    """Infer candidate BMad legacy tags (`story-*`, `bmad-item-*`) that a markdown file may correspond to."""
    tags: set[str] = set()
    stem = path.stem.lower()
    tags.add(f"bmad-item-{_normalize_slug(stem)}")
    stripped = stem
    if stripped.startswith("plan-"):
        stripped = stripped.removeprefix("plan-")
        if stripped:
            tags.add(f"bmad-item-{_normalize_slug(stripped)}")
    if stripped.endswith("-plan"):
        no_suffix = stripped.removesuffix("-plan")
        if no_suffix:
            tags.add(f"bmad-item-{_normalize_slug(no_suffix)}")
    if stem.endswith("-plan"):
        no_suffix = stem.removesuffix("-plan")
        if no_suffix:
            tags.add(f"bmad-item-{_normalize_slug(no_suffix)}")

    if stem.startswith("story-"):
        tags.add(stem)
        story_num = re.sub(r"^story-(\d+)-([0-9a-z]+)(?:-.*)?$", r"story-\1.\2", stem)
        if story_num != stem:
            tags.add(story_num)

    fm_id = _frontmatter_value(raw_text, "id").strip().lower()
    if fm_id:
        tags.add(f"story-{fm_id}")
        tags.add(f"bmad-item-{_normalize_slug(fm_id)}")
        if re.fullmatch(r"\d+-[0-9a-z]+", fm_id):
            tags.add("story-" + fm_id.replace("-", ".", 1))

    heading = _extract_heading_title(_strip_frontmatter(raw_text))
    heading_match = re.match(r"^\s*Story\s+(\d+\.[0-9a-z]+)\b", heading, re.IGNORECASE)
    if heading_match:
        tags.add(f"story-{heading_match.group(1).lower()}")
    return tags


def backfill_bmad_tags(
    client: AdoClient,
    parent_ids: Sequence[int],
    args: argparse.Namespace,
) -> int:
    """Resolve legacy BMad tags under parent(s) to ADO IDs and optionally backfill local markdown files."""
    all_matches: list[dict[str, Any]] = []
    tag_to_match: dict[str, list[dict[str, Any]]] = {}

    for pid in dict.fromkeys(parent_ids):
        _, records = find_existing_children(client, pid, args.points_field)
        found = inspect_bmad_tag_children(pid, records, args.org_url, args.project)
        all_matches.extend(found)
        for entry in found:
            for tag in entry["legacy_tags"]:
                tag_to_match.setdefault(tag.lower(), []).append(entry)

    target_files: list[Path] = []
    if args.file:
        for raw in args.file:
            resolved = _resolve_input_file(raw, args.store)
            if not resolved.is_file():
                raise FileNotFoundError(f"Markdown file not found for backfill: {raw}")
            if resolved not in target_files:
                target_files.append(resolved)
    if getattr(args, "bmad_store", None) is not None:
        store_dir = args.bmad_store
        if not store_dir.is_absolute():
            from_cwd = store_dir.resolve()
            store_dir = from_cwd if from_cwd.is_dir() else (REPO_ROOT / store_dir).resolve()
        if not store_dir.is_dir():
            raise FileNotFoundError(f"BMad store directory not found: {store_dir}")
        for md_path in sorted(store_dir.rglob("*.md")):
            if md_path.is_file() and md_path.resolve() not in target_files:
                target_files.append(md_path.resolve())

    backfilled: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    matched_tags: set[str] = set()
    wrote_count = 0

    # Pass 1: resolve candidate matches per file and detect conflicting/duplicate target claims.
    planned: list[tuple[Path, int | None, list[str], dict[str, Any]]] = []
    files_per_ado_id: dict[int, list[Path]] = {}

    for md_path in target_files:
        try:
            raw_text = md_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        existing_id, _, _, _ = _read_ado_frontmatter(raw_text)
        candidates = _candidate_legacy_tags_for_markdown(md_path, raw_text)
        hits: dict[int, dict[str, Any]] = {}
        hit_tags: list[str] = []
        for cand in sorted(candidates):
            if cand in tag_to_match:
                hit_tags.append(cand)
                for entry in tag_to_match[cand]:
                    hits[entry["ado_work_item_id"]] = entry
        if not hits:
            continue
        if len(hits) > 1:
            ambiguous.append(
                {
                    "file": _relative_source(md_path, args.store),
                    "reason": "multiple_ado_items",
                    "tags": hit_tags,
                    "ado_work_item_ids": sorted(hits.keys()),
                }
            )
            continue
        entry = next(iter(hits.values()))
        if existing_id is not None and existing_id != entry["ado_work_item_id"]:
            ambiguous.append(
                {
                    "file": _relative_source(md_path, args.store),
                    "reason": "conflicting_frontmatter_id",
                    "tags": hit_tags,
                    "ado_work_item_ids": [existing_id, entry["ado_work_item_id"]],
                }
            )
            continue
        planned.append((md_path, existing_id, hit_tags, entry))
        files_per_ado_id.setdefault(entry["ado_work_item_id"], []).append(md_path)

    # Pass 2: skip any ADO ID claimed by multiple markdown files; apply unique matches.
    for md_path, existing_id, hit_tags, entry in planned:
        wid = entry["ado_work_item_id"]
        if len(files_per_ado_id.get(wid, ())) > 1:
            ambiguous.append(
                {
                    "file": _relative_source(md_path, args.store),
                    "reason": "multiple_local_files",
                    "tags": hit_tags,
                    "ado_work_item_ids": [wid],
                }
            )
            continue
        matched_tags.update(hit_tags)
        already_linked = existing_id == wid
        status = "unchanged" if already_linked else ("dry-run" if args.dry_run else "written")
        if not already_linked and not args.dry_run:
            wrote = write_ado_metadata(
                md_path,
                wid,
                entry["ado_url"],
                entry["ado_parent_id"],
            )
            if wrote:
                wrote_count += 1
            else:
                status = "unchanged"
        backfilled.append(
            {
                "file": _relative_source(md_path, args.store),
                "matched_tags": hit_tags,
                "ado_work_item_id": wid,
                "ado_parent_id": entry["ado_parent_id"],
                "ado_url": entry["ado_url"],
                "status": status,
            }
        )

    unmatched_tags = sorted(tag for tag in tag_to_match if tag not in matched_tags)

    if args.json:
        payload = {
            "parents": list(dict.fromkeys(parent_ids)),
            "matches": all_matches,
            "backfilled": backfilled,
            "ambiguous": ambiguous,
            "unmatched_tags": unmatched_tags,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 1 if ambiguous else 0

    print(
        f"Found {len(all_matches)} child work item(s) with legacy BMad tags across "
        f"{len(dict.fromkeys(parent_ids))} parent(s):"
    )
    for entry in all_matches:
        tags_str = ", ".join(entry["legacy_tags"])
        print(
            f"  #{entry['ado_work_item_id']:<7} [{entry['work_item_type']}] {entry['state']:<10} "
            f"(parent #{entry['ado_parent_id']})  {tags_str}  -- {entry['title']}"
        )
    if backfilled:
        print(f"\nBackfill results ({len(backfilled)} file(s)):")
        for rec in backfilled:
            print(
                f"  [{rec['status']}] {rec['file']} <- #{rec['ado_work_item_id']} "
                f"(parent #{rec['ado_parent_id']}, via {', '.join(rec['matched_tags'])})"
            )
    if ambiguous:
        print(f"\nWARNING: {len(ambiguous)} ambiguous/conflicting file match(es) skipped:", file=sys.stderr)
        for rec in ambiguous:
            reason = rec.get("reason")
            if reason == "conflicting_frontmatter_id":
                detail = (
                    f"frontmatter ado_work_item_id #{rec['ado_work_item_ids'][0]} conflicts with "
                    f"tag-matched #{rec['ado_work_item_ids'][1]} (tags {rec['tags']})"
                )
            elif reason == "multiple_local_files":
                detail = f"multiple local files matched ADO ID #{rec['ado_work_item_ids'][0]} (tags {rec['tags']})"
            else:
                detail = f"tags {rec['tags']} matched multiple ADO IDs {rec['ado_work_item_ids']}"
            print(f"  {rec['file']}: {detail}", file=sys.stderr)
    if wrote_count > 0:
        print(
            f"\nNote: Backfilled ADO metadata into {wrote_count} markdown file(s). "
            "Review and commit those frontmatter updates."
        )
    return 1 if ambiguous else 0


def parse_parent_map(specs: Sequence[str]) -> dict[str, int]:
    """Parse repeatable '--parent-map group=id,item=id' values into a lowercase key -> parent_id dict."""
    mapping: dict[str, int] = {}
    for spec in specs:
        for token in spec.split(","):
            token = token.strip()
            if not token:
                continue
            if "=" not in token:
                raise ValueError(f"--parent-map: expected 'group_or_item=parent_id', got '{token}'.")
            key, raw_id = token.split("=", 1)
            key = key.strip().replace("\\", "/").lower()
            if key.startswith("./"):
                key = key[2:]
            raw_id = raw_id.strip()
            if not key:
                raise ValueError(f"--parent-map: empty key in '{token}'.")
            try:
                parent_id = int(raw_id)
            except ValueError:
                raise ValueError(
                    f"--parent-map: parent id for '{key}' must be a positive integer, got '{raw_id}'."
                ) from None
            if parent_id <= 0:
                raise ValueError(
                    f"--parent-map: parent id for '{key}' must be a positive integer, got '{raw_id}'."
                )
            mapping[key] = parent_id
    return mapping


def find_duplicate_ado_ids(items: Sequence[WorkItem]) -> dict[int, list[WorkItem]]:
    """Return any frontmatter ado_work_item_id values claimed by more than one selected work item."""
    by_id: dict[int, list[WorkItem]] = {}
    for item in items:
        if item.ado_work_item_id is not None:
            by_id.setdefault(item.ado_work_item_id, []).append(item)
    return {work_item_id: dupes for work_item_id, dupes in by_id.items() if len(dupes) > 1}


def resolve_parent_ids(
    items: Sequence[WorkItem],
    default_parent_id: int | None,
    parent_map: dict[str, int],
) -> tuple[list[int], list[str]]:
    """Resolve a confirmed parent ID for every work item. Returns (parent_ids, missing_groups)."""
    if default_parent_id is not None and default_parent_id <= 0:
        raise ValueError(f"--parent-id must be a positive integer, got {default_parent_id}.")

    resolved: list[int] = []
    missing_groups: list[str] = []

    for item in items:
        num_unpadded = item.number.lstrip("0") or "0"
        candidates = [
            item.key.lower(),
            item.source.lower(),
            item.record_path.name.lower(),
            item.record_path.stem.lower(),
            item.number.lower(),
            num_unpadded.lower(),
            item.folder.lower(),
            item.branch_slug.lower(),
        ]

        parent_id: int | None = None
        for key in candidates:
            if key in parent_map:
                parent_id = parent_map[key]
                break
        if parent_id is None:
            parent_id = default_parent_id

        if parent_id is None:
            if item.group not in missing_groups:
                missing_groups.append(item.group)
        else:
            resolved.append(parent_id)

    return resolved, missing_groups


def print_classification_tree(node: dict[str, Any], project: str, prefix: str = "") -> None:
    """Print the backslash paths accepted by --iteration-path / --area-path."""
    path = f"{prefix}\\{node['name']}" if prefix else project
    attributes = node.get("attributes") or {}
    window = ""
    if attributes.get("startDate") or attributes.get("finishDate"):
        window = f"   [{str(attributes.get('startDate'))[:10]} .. {str(attributes.get('finishDate'))[:10]}]"
    print(f"  {path}{window}")
    for child in node.get("children") or []:
        print_classification_tree(child, project, path)


def assign_points(items: Sequence[WorkItem], args: argparse.Namespace) -> list[str]:
    """Resolve story points. Precedence: --points > --points-file > work file > --points-default.

    Items with no estimate keep `points = None`, so the field is never sent and an
    estimate already set by hand in Azure DevOps is left alone.
    """
    inline = parse_points_arg(args.points)
    from_file = load_points_file(args.points_file) if args.points_file else {}
    missing: list[str] = []

    for item in items:
        num_unpadded = item.number.lstrip("0") or "0"
        lookup_keys = [
            _normalize_lookup_key(item.key),
            _normalize_lookup_key(item.source),
            _normalize_lookup_key(item.record_path.name),
            _normalize_lookup_key(item.record_path.stem),
            _normalize_lookup_key(item.slug),
            _normalize_lookup_key(item.number),
            _normalize_lookup_key(num_unpadded),
        ]

        for source, mapping in (("--points", inline), (str(args.points_file), from_file)):
            raw = None
            for key in lookup_keys:
                if key in mapping and mapping[key] not in (None, ""):
                    raw = mapping[key]
                    break
            if raw not in (None, ""):
                item.points = parse_points_value(raw, f"{source} [{item.key}]")
                break
        else:
            if item.points_hint:
                item.points = parse_points_value(item.points_hint, f"{item.source} [{item.key}]")
            elif args.points_default:
                item.points = parse_points_value(args.points_default, f"--points-default [{item.key}]")
            else:
                missing.append(item.key)
    return missing


def merge_tags(current: Iterable[str], desired: Iterable[str]) -> list[str]:
    """Keep all existing ADO tags untouched; append only missing desired tags case-insensitively."""
    merged = list(current)
    for tag in desired:
        if not any(existing.lower() == tag.lower() for existing in merged):
            merged.append(tag)
    return merged


def add(operations: list[dict[str, Any]], path: str, value: Any) -> None:
    operations.append({"op": "add", "path": path, "value": value})


def _maybe_record_metadata(
    item: WorkItem,
    work_item_id: int,
    parent_id: int | None,
    sync_hash: str | None,
    args: argparse.Namespace,
    metadata_errors: list[str] | None = None,
) -> int:
    """Record or report ADO metadata write-back for one work item. Returns 1 if written to disk, else 0."""
    if getattr(args, "no_write_metadata", False):
        return 0

    ado_url = build_ado_work_item_url(args.org_url, args.project, work_item_id)
    effective_hash = sync_hash if sync_hash is not None else (item.ado_sync_hash or None)
    needs_update = (
        item.ado_work_item_id != work_item_id
        or (parent_id is not None and item.ado_parent_id != parent_id)
        or item.ado_url != ado_url
        or (effective_hash is not None and item.ado_sync_hash != effective_hash)
    )
    if not needs_update:
        return 0

    parent_desc = f" ado_parent_id={parent_id}" if parent_id is not None else ""
    hash_desc = f" ado_sync_hash={effective_hash}" if effective_hash else ""
    if args.dry_run:
        print(
            f"    [dry-run] METADATA {item.source} <- "
            f"ado_work_item_id={work_item_id}{parent_desc}{hash_desc}"
        )
        return 0

    try:
        wrote = write_ado_metadata(
            item.record_path,
            work_item_id,
            ado_url,
            parent_id,
            sync_hash=effective_hash,
        )
    except (OSError, UnicodeDecodeError) as exc:
        msg = f"Failed to write ADO metadata to {item.source} (work item #{work_item_id}): {exc}"
        print(f"ERROR: {msg}", file=sys.stderr)
        if metadata_errors is not None:
            metadata_errors.append(msg)
        return 0
    item.ado_work_item_id = work_item_id
    item.ado_url = ado_url
    if parent_id is not None:
        item.ado_parent_id = parent_id
    if effective_hash is not None:
        item.ado_sync_hash = effective_hash
    if wrote:
        print(f"    METADATA {item.source} <- ado_work_item_id={work_item_id}{parent_desc}{hash_desc}")
        return 1
    return 0


def sync(
    client: AdoClient,
    items: Sequence[WorkItem],
    args: argparse.Namespace,
    parent_ids: Sequence[int] | None = None,
    prefetched_children: dict[int, list[dict[str, Any]]] | None = None,
    prefetched_parents: dict[int, dict[str, Any]] | None = None,
) -> int:
    if parent_ids is None:
        if args.parent_id is None:
            raise AdoError("No parent ID resolved for sync.")
        if args.parent_id <= 0:
            raise AdoError(f"--parent-id must be a positive integer, got {args.parent_id}.")
        resolved_parents = [args.parent_id for _ in items]
    else:
        resolved_parents = list(parent_ids)
        if len(resolved_parents) != len(items):
            raise AdoError(
                f"Resolved parent_ids count ({len(resolved_parents)}) does not match items count ({len(items)})."
            )
        if any(not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 for pid in resolved_parents):
            raise AdoError(f"All parent IDs must be positive integers, got {resolved_parents!r}.")

    dup_ado_ids = find_duplicate_ado_ids(items)
    if dup_ado_ids:
        details = "; ".join(
            f"#{wid} ({', '.join(entry.source for entry in dupes)})"
            for wid, dupes in sorted(dup_ado_ids.items())
        )
        raise AdoError(f"Duplicate ado_work_item_id collision detected: {details}")

    # Prevent two unlinked local items under the same parent from colliding on normalized title.
    unlinked_by_parent_title: dict[tuple[int, str], list[WorkItem]] = {}
    for entry, pid in zip(items, resolved_parents, strict=True):
        if entry.ado_work_item_id is None:
            norm = normalize_title(entry.work_item_title)
            if norm:
                unlinked_by_parent_title.setdefault((pid, norm), []).append(entry)
    dup_unlinked = {
        key: dupes for key, dupes in unlinked_by_parent_title.items() if len(dupes) > 1
    }
    if dup_unlinked:
        details = "; ".join(
            f"parent #{pid} title '{dupes[0].work_item_title}' ({', '.join(d.source for d in dupes)})"
            for (pid, _), dupes in sorted(dup_unlinked.items())
        )
        raise AdoError(f"Duplicate unlinked work item titles under the same parent: {details}")

    children_index: dict[int, dict[str, list[dict[str, Any]]]] = {}
    children_by_parent_id: dict[int, dict[int, dict[str, Any]]] = {}
    items_by_id: dict[int, dict[str, Any]] = {}
    parent_defaults_by_id: dict[int, dict[str, str]] = {}
    skipped_cross_project_by_id: dict[int, set[str]] = {}
    claimed_ids: set[int] = {
        entry.ado_work_item_id for entry in items if entry.ado_work_item_id is not None
    }
    store_path = getattr(args, "store", None)
    if isinstance(store_path, Path) and store_path.is_dir():
        for existing_item in discover_work_items(store_path):
            if existing_item.ado_work_item_id is not None:
                claimed_ids.add(existing_item.ado_work_item_id)
    is_offline = bool(args.dry_run and getattr(args, "offline", False))
    link_existing = bool(getattr(args, "link_existing", False))
    target_project = (
        getattr(args, "project", None)
        or getattr(client, "_project", None)
        or getattr(client, "project", None)
    )

    if not is_offline:
        unique_parents = list(dict.fromkeys(resolved_parents))
        for pid in unique_parents:
            parent_item: dict[str, Any] | None = None
            if prefetched_children is not None and pid in prefetched_children:
                records = prefetched_children[pid]
                if prefetched_parents is not None:
                    parent_item = prefetched_parents.get(pid)
            else:
                parent_item, records = find_existing_children(client, pid, args.points_field)
            defaults, skipped_cp = _inspect_parent_create_defaults(
                parent_item, target_project=target_project
            )
            parent_defaults_by_id[pid] = defaults
            skipped_cross_project_by_id[pid] = skipped_cp
            children_index[pid] = _index_children(records)
            by_id = children_by_parent_id.setdefault(pid, {})
            for record in records:
                by_id[record["id"]] = record
                items_by_id[record["id"]] = record

        if not args.points_only:
            direct_ids = [
                item.ado_work_item_id
                for item in items
                if item.ado_work_item_id is not None and item.ado_work_item_id not in items_by_id
            ]
            if direct_ids:
                unique_direct_ids = list(dict.fromkeys(direct_ids))
                fetched = client.get_work_items_batch(unique_direct_ids, _batch_fields(args.points_field))
                for raw_item in fetched:
                    record = _ado_record_from_item(raw_item)
                    items_by_id[record["id"]] = record

    created = updated = skipped = metadata_written = 0
    metadata_errors: list[str] = []

    for item, parent_id in zip(items, resolved_parents, strict=True):
        current: dict[str, Any] | None = None
        matched_in_parent = False
        parent_children_by_id = children_by_parent_id.get(parent_id, {})

        if args.points_only:
            if item.ado_work_item_id is not None and item.ado_work_item_id in parent_children_by_id:
                current = parent_children_by_id[item.ado_work_item_id]
                matched_in_parent = True
            elif item.ado_work_item_id is None and not is_offline and parent_id in children_index:
                norm_title = normalize_title(item.work_item_title)
                title_matches = children_index[parent_id].get(norm_title, [])
                if title_matches and link_existing:
                    if len(title_matches) > 1:
                        ids_str = ", ".join(f"#{rec['id']}" for rec in title_matches)
                        raise AdoError(
                            f"{item.display_label} matches multiple existing children under parent "
                            f"#{parent_id} ({ids_str}) with title '{item.work_item_title}'; "
                            "cannot link automatically."
                        )
                    matched_id = title_matches[0]["id"]
                    if matched_id in claimed_ids:
                        raise AdoError(
                            f"{item.display_label} matched existing child #{matched_id}, which is already "
                            "claimed by another selected work item; refusing to double-link."
                        )
                    claimed_ids.add(matched_id)
                    current = title_matches[0]
                    matched_in_parent = True
                    print(
                        f"  LINKING #{current['id']} <- {item.display_label} "
                        "(matched existing child title)"
                    )
        else:
            if item.ado_work_item_id is not None and item.ado_work_item_id in parent_children_by_id:
                current = parent_children_by_id[item.ado_work_item_id]
                matched_in_parent = True
            elif item.ado_work_item_id is not None and item.ado_work_item_id in items_by_id:
                candidate = items_by_id[item.ado_work_item_id]
                actual_project = str(candidate["fields"].get("System.TeamProject") or "").strip()
                if actual_project and actual_project.lower() != args.project.strip().lower():
                    raise AdoError(
                        f"{item.display_label} references ado_work_item_id={candidate['id']} in project "
                        f"'{actual_project}', expected '{args.project}'; refusing to overwrite."
                    )
                expected_wit = resolve_work_item_type(item, args.work_item_type)
                actual_wit = str(candidate["fields"].get("System.WorkItemType") or "").strip()
                allowed_wits = {
                    expected_wit.lower(),
                    "user story",
                    "bug",
                    "product backlog item",
                    "issue",
                }
                if actual_wit and actual_wit.lower() not in allowed_wits:
                    raise AdoError(
                        f"{item.display_label} references ado_work_item_id={candidate['id']} of type "
                        f"'{actual_wit}' (expected '{expected_wit}'); refusing to overwrite."
                    )
                current = candidate
                matched_in_parent = False
                print(
                    f"WARNING: {item.display_label} matched existing work item #{current['id']} "
                    f"directly via ado_work_item_id, which is not a direct child of parent #{parent_id}; "
                    "preserving existing ado_parent_id.",
                    file=sys.stderr,
                )
            else:
                if (
                    item.ado_work_item_id is not None
                    and not is_offline
                ):
                    print(
                        f"WARNING: {item.display_label} has ado_work_item_id={item.ado_work_item_id} "
                        "in frontmatter, but that work item was not found in Azure DevOps "
                        "(deleted or inaccessible); checking parent children before creating a replacement.",
                        file=sys.stderr,
                    )
                if not is_offline and parent_id in children_index:
                    norm_title = normalize_title(item.work_item_title)
                    title_matches = children_index[parent_id].get(norm_title, [])
                    if title_matches:
                        ids_str = ", ".join(f"#{rec['id']}" for rec in title_matches)
                        if not link_existing:
                            raise AdoError(
                                f"Possible duplicate under parent #{parent_id}: {item.display_label} "
                                f"has no linked ado_work_item_id, but existing child {ids_str} "
                                f"already has title '{item.work_item_title}'. "
                                "Re-run with --link-existing to bind to the existing child and backfill "
                                "frontmatter, or rename the work item to create a distinct child."
                            )
                        if len(title_matches) > 1:
                            raise AdoError(
                                f"Ambiguous duplicate under parent #{parent_id}: {item.display_label} "
                                f"matches multiple existing children ({ids_str}) with title "
                                f"'{item.work_item_title}'; record ado_work_item_id manually."
                            )
                        matched_id = title_matches[0]["id"]
                        if matched_id in claimed_ids:
                            raise AdoError(
                                f"Duplicate claim under parent #{parent_id}: {item.display_label} "
                                f"matched existing child #{matched_id}, which is already claimed by "
                                "another selected work item; refusing to double-link."
                            )
                        claimed_ids.add(matched_id)
                        current = title_matches[0]
                        matched_in_parent = True
                        print(
                            f"  LINKING #{current['id']} <- {item.display_label} "
                            "(matched existing child title)"
                        )

        if args.points_only:
            if current is None:
                if item.ado_work_item_id is not None and not is_offline:
                    print(
                        f"WARNING: {item.display_label} has ado_work_item_id={item.ado_work_item_id}, "
                        f"which is not a child of parent #{parent_id}.",
                        file=sys.stderr,
                    )
                raise AdoError(
                    f"{item.display_label} is not an existing child of parent #{parent_id}; "
                    "points-only mode will not create work items (pass --link-existing if matching by title)."
                )
            if item.points is None:
                raise AdoError(f"{item.display_label} has no estimate for points-only mode.")

            current_points = current["fields"].get(args.points_field)
            if current_points == item.points:
                print(f"  unchanged #{current['id']}  {item.display_label}  ({item.points}pt)")
                metadata_written += _maybe_record_metadata(
                    item, current["id"], parent_id, None, args, metadata_errors
                )
                skipped += 1
                continue

            operations = [
                {
                    "op": "add",
                    "path": "/fields/" + args.points_field,
                    "value": item.points,
                }
            ]
            if args.dry_run:
                pts_label = "(unset)" if current_points is None else current_points
                print(
                    f"  [dry-run] UPDATE #{current['id']}  {item.display_label}  "
                    f"({args.points_field}: {pts_label} -> {item.points})"
                )
                _maybe_record_metadata(item, current["id"], parent_id, None, args, metadata_errors)
                updated += 1
                continue

            client.update_work_item(current["id"], operations, args.bypass_rules)
            print(f"  UPDATED #{current['id']}  {item.display_label}  ({item.points}pt)")
            metadata_written += _maybe_record_metadata(
                item, current["id"], parent_id, None, args, metadata_errors
            )
            updated += 1
            continue

        existing_wit = (
            str(current["fields"].get("System.WorkItemType") or "").strip()
            if current is not None
            else None
        )
        desired = build_desired(item, args, existing_work_item_type=existing_wit)
        work_item_type = resolve_work_item_type(item, args.work_item_type)

        if current is None:
            parent_defaults = parent_defaults_by_id.get(parent_id, {})
            create_fields = _resolve_create_fields(desired["fields"], parent_defaults)
            fields_summary = _format_create_fields_summary(
                create_fields,
                desired["fields"],
                offline=is_offline,
                skipped_cross_project=skipped_cross_project_by_id.get(parent_id, ()),
            )
            operations = []
            for field_name, value in create_fields.items():
                # State is applied after creation so initial-state rules cannot reject the create.
                if field_name == FIELD_STATE or value == "":
                    continue
                add(operations, "/fields/" + field_name, value)
            if desired["tags"]:
                add(operations, "/fields/" + FIELD_TAGS, "; ".join(desired["tags"]))
            add(
                operations,
                "/relations/-",
                {
                    "rel": "System.LinkTypes.Hierarchy-Reverse",
                    "url": f"{args.org_url.rstrip('/')}/_apis/wit/workItems/{parent_id}",
                    "attributes": {"comment": f"worklens {item.folder} sync"},
                },
            )

            if args.dry_run:
                print(
                    f"  [dry-run] CREATE  [{work_item_type}] {item.work_item_title}  "
                    f"(parent #{parent_id}, state -> {desired['state'] or 'default'})"
                )
                print(f"    {fields_summary}")
                if not getattr(args, "no_write_metadata", False):
                    print(
                        f"    [dry-run] METADATA {item.source} <- "
                        f"ado_work_item_id=<new> ado_parent_id={parent_id} "
                        f"ado_sync_hash={desired['hash']}"
                    )
                created += 1
                continue

            created_item = client.create_work_item(work_item_type, operations, args.bypass_rules)
            new_id = created_item["id"]
            claimed_ids.add(new_id)
            # Record ADO metadata immediately so a failed follow-up state PATCH never orphans the item locally.
            metadata_written += _maybe_record_metadata(
                item, new_id, parent_id, desired["hash"], args, metadata_errors
            )
            created_record = _ado_record_from_item(created_item)
            if not created_record["tags"] and desired["tags"]:
                created_record["tags"] = list(desired["tags"])
            if FIELD_TITLE not in created_record["fields"]:
                created_record["fields"][FIELD_TITLE] = item.work_item_title
            items_by_id[new_id] = created_record
            children_by_parent_id.setdefault(parent_id, {})[new_id] = created_record
            parent_idx = children_index.setdefault(parent_id, {})
            norm = normalize_title(item.work_item_title)
            if norm:
                parent_idx.setdefault(norm, []).append(created_record)

            created_state = created_item.get("fields", {}).get(FIELD_STATE)
            target_state = resolve_target_state(created_state, desired["state"])
            if target_state:
                state_ops = [{"op": "add", "path": "/fields/" + FIELD_STATE, "value": target_state}]
                client.update_work_item(new_id, state_ops, args.bypass_rules)
            print(
                f"  CREATED #{new_id}  [{work_item_type}] {item.work_item_title}  "
                f"(parent #{parent_id}, state -> {target_state or created_state or 'default'})"
            )
            print(f"    {fields_summary}")
            created += 1
            continue

        effective_parent_id = parent_id if matched_in_parent else item.ado_parent_id
        content_synced = (item.ado_sync_hash == desired["hash"]) and not args.force
        html_fields = {FIELD_DESCRIPTION, FIELD_REPRO_STEPS, FIELD_ACCEPTANCE}

        operations = []
        for field_name, value in desired["fields"].items():
            if field_name == FIELD_STATE or value == "":
                continue
            if content_synced and field_name in html_fields:
                continue
            if field_name == FIELD_ASSIGNED_TO:
                if not identity_matches(current["fields"].get(field_name), value):
                    add(operations, "/fields/" + field_name, value)
                continue
            if current["fields"].get(field_name) != value:
                add(operations, "/fields/" + field_name, value)

        merged_tags = merge_tags(current["tags"], desired["tags"])
        if merged_tags != current["tags"]:
            add(operations, "/fields/" + FIELD_TAGS, "; ".join(merged_tags))

        target_state = resolve_target_state(current["fields"].get(FIELD_STATE), desired["state"])
        if target_state:
            add(operations, "/fields/" + FIELD_STATE, target_state)

        if not operations:
            print(f"  unchanged #{current['id']}  {item.display_label}")
            metadata_written += _maybe_record_metadata(
                item, current["id"], effective_parent_id, desired["hash"], args, metadata_errors
            )
            skipped += 1
            continue

        if args.dry_run:
            changed = ", ".join(op["path"].rsplit("/", 1)[-1] for op in operations)
            print(f"  [dry-run] UPDATE #{current['id']}  {item.display_label}  ({changed})")
            _maybe_record_metadata(
                item, current["id"], effective_parent_id, desired["hash"], args, metadata_errors
            )
            updated += 1
            continue

        client.update_work_item(current["id"], operations, args.bypass_rules)
        print(f"  UPDATED #{current['id']}  {item.display_label}")
        metadata_written += _maybe_record_metadata(
            item, current["id"], effective_parent_id, desired["hash"], args, metadata_errors
        )
        updated += 1

    err_suffix = f" metadata_errors={len(metadata_errors)}" if metadata_errors else ""
    print(
        f"\nDone. created={created} updated={updated} unchanged={skipped} "
        f"metadata_written={metadata_written}{err_suffix}"
    )
    if metadata_written > 0 and not args.dry_run:
        print(
            f"Note: Updated local YAML frontmatter in {metadata_written} work file(s) with ADO metadata. "
            "Commit these docs/work/ changes in the repository that owns docs/work/: on your outer feature branch "
            "(or directly on main if only non-code docs changed), or on docs/work/'s current branch if it is a nested Git checkout."
        )
    return 1 if metadata_errors else 0


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Discover and sync worklens work items (docs/work/YYYY-MM-DD-<branch-slug>/01-*.md) "
            "into Azure DevOps, recording ADO metadata in local YAML frontmatter."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="Repository root containing docs/work/ (auto-detected from cwd when omitted).",
    )
    parser.add_argument(
        "--org-url",
        default=None,
        help="Azure DevOps organisation URL (auto-detected from git remote, or pass --org-url).",
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Azure DevOps project name (auto-detected from git remote origin when omitted).",
    )
    parser.add_argument(
        "--parent-id",
        type=int,
        default=None,
        help="Confirmed parent work item id for all selected items (no default; or use --parent-map).",
    )
    parser.add_argument(
        "--parent-map",
        action="append",
        default=[],
        help=(
            "Per-folder, per-branch-slug, or per-item parent work item IDs, e.g. "
            "'2026-12-13-feat-billing=4000,01=4001' (repeatable)."
        ),
    )
    parser.add_argument(
        "--branch",
        default="",
        help=(
            "Select one dated work folder by exact YYYY-MM-DD-<branch-slug> name or branch name/slug. "
            "Fails loudly if a bare branch slug matches multiple dated folders."
        ),
    )
    parser.add_argument(
        "--current-branch",
        action="store_true",
        help="Select the newest dated work folder matching the currently checked-out git branch.",
    )
    parser.add_argument(
        "--group",
        action="append",
        default=[],
        help=(
            "Filter by dated folder name or branch slug (comma-separated or repeatable). "
            "Fails loudly if a bare branch slug matches multiple dated folders."
        ),
    )
    parser.add_argument(
        "--file",
        action="append",
        default=[],
        help="Explicit markdown work file(s) to select (repeatable; includes synced files).",
    )
    parser.add_argument(
        "--discover",
        action="store_true",
        help="List discovered worklens items grouped by dated folder with zero network calls and zero disk writes.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="With --discover or --backfill-bmad-tags, emit machine-readable JSON.",
    )
    parser.add_argument(
        "--include-synced",
        action="store_true",
        help="Include items that already have ado_work_item_id recorded in YAML frontmatter.",
    )
    parser.add_argument(
        "--unsynced-only",
        action="store_true",
        help="Restrict selection to items missing ado_work_item_id in YAML frontmatter.",
    )
    parser.add_argument(
        "--link-existing",
        action="store_true",
        help=(
            "When an unlinked work item matches an existing child under the parent by normalized title, "
            "link and backfill its frontmatter instead of halting."
        ),
    )
    parser.add_argument(
        "--no-write-metadata",
        action="store_true",
        help="Do not write ado_work_item_id, ado_url, ado_parent_id, and ado_sync_hash back to local YAML frontmatter.",
    )
    parser.add_argument(
        "--work-item-type",
        default=DEFAULT_WORK_ITEM_TYPE_ARG,
        help=(
            "Work item type to create. 'auto' maps type: bug / bugfix (or bug-/fix- slugs) to 'Bug' "
            "and everything else to 'User Story'; pass an explicit value to override all."
        ),
    )
    parser.add_argument(
        "--store",
        type=Path,
        default=None,
        help="Work items folder (defaults to <project-root>/docs/work).",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated item numbers/ranges or slugs to sync, e.g. '1,2-4' or '01,03'. Empty = all.",
    )
    parser.add_argument(
        "--area-path",
        default="",
        help=(
            "System.AreaPath, e.g. 'MyProject\\\\Platform'. When omitted, new child items "
            "inherit the confirmed parent's area path on creation (when in the same project) "
            "while existing items remain untouched on update. When supplied, overrides the "
            "parent value on create AND update."
        ),
    )
    parser.add_argument(
        "--iteration-path",
        default="",
        help=(
            "System.IterationPath, e.g. 'MyProject\\\\Sprint 42'. Must be the full backslash "
            "path starting with the project name. When omitted, new child items inherit the "
            "confirmed parent's sprint/iteration path on creation (when in the same project) "
            "while existing items remain untouched on update. When supplied, overrides the "
            "parent value on create AND update."
        ),
    )
    parser.add_argument(
        "--assigned-to",
        default="",
        help=(
            "System.AssignedTo — use the account UPN/email (e.g. user@example.com). "
            "When omitted, new child items inherit the confirmed parent's assignee on creation "
            "while existing items remain untouched on update. When supplied, overrides the "
            "parent value on create AND update."
        ),
    )
    parser.add_argument(
        "--no-tags",
        action="store_true",
        help="Do not emit the default <branch-slug> tag on created/updated work items.",
    )
    parser.add_argument("--extra-tag", action="append", default=[], help="Additional tag (repeatable).")
    parser.add_argument(
        "--auth",
        choices=("auto", "entra", "pat"),
        default="auto",
        help=(
            "Credential: 'entra' = the signed-in Azure CLI account (az login), 'pat' = a personal "
            "access token, 'auto' = Entra first, PAT when az is missing or not signed in."
        ),
    )
    parser.add_argument("--pat-env", default=DEFAULT_PAT_ENV, help="Env var holding the PAT (--auth pat or the auto fallback).")
    parser.add_argument(
        "--credential-target",
        default=None,
        help=(
            "Windows Credential Manager generic credential target used when the PAT environment "
            "variable is unset (defaults to '<project>-AzureDevOps')."
        ),
    )
    parser.add_argument("--no-state", action="store_true", help="Do not set System.State from item status.")
    parser.add_argument("--no-context", action="store_true", help="Omit 00-overview.md Feature Overview from Description.")
    parser.add_argument("--force", action="store_true", help="Patch HTML content even when ado_sync_hash is unchanged.")
    parser.add_argument(
        "--bypass-rules",
        action="store_true",
        help="Send bypassRules=true (needs Bypass Rules permission; useful for locked state transitions).",
    )
    parser.add_argument(
        "--points",
        default="",
        help=(
            "Inline estimates: '01=1,02=12h'. Accepts points (0.5|1|2|3|5) or human touch hours "
            "('12h'), converted via the team scale: <=6h=1, <=12h=2, <=18h=3, <=30h=5, "
            ">30h is an 8+ and is rejected as needing a split."
        ),
    )
    parser.add_argument(
        "--points-file",
        type=Path,
        default=None,
        help="Estimates map: JSON object or plain 'item = value' lines. Overridden by --points.",
    )
    parser.add_argument(
        "--points-default",
        default="",
        help="Fallback estimate for items absent from every other source. Omit to leave them unset.",
    )
    parser.add_argument(
        "--points-field",
        default=DEFAULT_POINTS_FIELD,
        help="Points field reference name. Scrum projects use Microsoft.VSTS.Scheduling.Effort.",
    )
    parser.add_argument(
        "--points-only",
        action="store_true",
        help="Update only the points field on existing child items; leave content, state, and tags untouched.",
    )
    parser.add_argument(
        "--backfill-bmad-tags",
        action="store_true",
        help=(
            "Resolve legacy BMad story-*/bmad-item-* tags under --parent-id (or --parent-map) to ADO "
            "work item IDs; optionally pass --bmad-store or --file to write IDs into local frontmatter."
        ),
    )
    parser.add_argument(
        "--bmad-store",
        type=Path,
        default=None,
        help="With --backfill-bmad-tags, directory of legacy BMad markdown files to backfill with ADO IDs.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show what would happen; write nothing.")
    parser.add_argument(
        "--list-paths",
        action="store_true",
        help="Print the project's valid iteration and area paths, then exit.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="With --dry-run, skip all Azure DevOps calls (parse + render only).",
    )
    parser.add_argument("--print-html", action="store_true", help="Print rendered HTML for each work item and exit.")
    return parser


def parse_only(spec: str) -> set[str] | None:
    if not spec.strip():
        return None
    wanted: set[str] = set()
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        range_match = re.fullmatch(r"(\d+)-(\d+)", token)
        if range_match:
            low, high = (int(value) for value in range_match.groups())
            if low > high:
                raise ValueError(f"--only: reversed range '{token}' (start > end).")
            for number in range(low, high + 1):
                wanted.add(str(number))
                wanted.add(f"{number:02d}")
        elif re.fullmatch(r"\d+", token):
            wanted.add(token.lower())
            wanted.add(token.lstrip("0") or "0")
        elif re.fullmatch(r"[0-9a-z][0-9a-z._/-]*", token, re.IGNORECASE):
            wanted.add(token.lower())
        else:
            raise ValueError(f"--only: invalid item number, range, or slug '{token}'.")
    return wanted or None


def _item_matches_only(item: WorkItem, wanted: set[str]) -> bool:
    num_unpadded = item.number.lstrip("0") or "0"
    candidates = {
        item.number.lower(),
        num_unpadded.lower(),
        item.key.lower(),
        item.slug.lower(),
        f"{item.number}-{item.slug}".lower(),
        item.record_path.stem.lower(),
    }
    return bool(candidates & wanted)


def parse_groups(specs: Sequence[str]) -> list[str] | None:
    wanted: list[str] = []
    for spec in specs:
        for token in spec.split(","):
            token = token.strip()
            if token:
                wanted.append(token)
    return wanted or None


class CredentialManagerError(RuntimeError):
    """Windows Credential Manager could not be queried."""


def read_windows_credential(target: str) -> str | None:
    """Read a generic credential's UTF-16LE secret without exposing it to stdout."""
    if os.name != "nt":
        return None

    import ctypes
    from ctypes import wintypes

    class Credential(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", wintypes.LPBYTE),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    cred_read = advapi32.CredReadW
    cred_read.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(Credential)),
    ]
    cred_read.restype = wintypes.BOOL
    cred_free = advapi32.CredFree
    cred_free.argtypes = [ctypes.c_void_p]
    cred_free.restype = wintypes.BOOL

    credential = ctypes.POINTER(Credential)()
    if not cred_read(target, 1, 0, ctypes.byref(credential)):  # CRED_TYPE_GENERIC
        error_code = ctypes.get_last_error()
        if error_code == 1168:  # ERROR_NOT_FOUND
            return None
        raise CredentialManagerError(
            f"Windows Credential Manager lookup failed for target '{target}' "
            f"(error {error_code})."
        )

    try:
        record = credential.contents
        if not record.CredentialBlob or record.CredentialBlobSize == 0:
            return ""

        blob = ctypes.string_at(record.CredentialBlob, record.CredentialBlobSize)
        if blob.startswith(b"\xff\xfe") or (len(blob) % 2 == 0 and blob[1::2] and all(byte == 0 for byte in blob[1::2])):
            return blob.decode("utf-16-le").lstrip("\ufeff").rstrip("\x00")
        return blob.rstrip(b"\x00").decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CredentialManagerError(
            f"Windows Credential Manager target '{target}' contains a non-text secret."
        ) from exc
    finally:
        cred_free(credential)


def basic_authorization(pat: str) -> str:
    token = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def read_az_token() -> tuple[str | None, str]:
    """Return (bearer token, "") from the signed-in Azure CLI account, or (None, reason). Never prints the token."""
    az = shutil.which("az")
    if az is None:
        return None, "the Azure CLI (az) is not installed or not on PATH"
    try:
        result = subprocess.run(
            [
                az,
                "account",
                "get-access-token",
                "--resource",
                AZURE_DEVOPS_RESOURCE_ID,
                "--query",
                "accessToken",
                "--output",
                "tsv",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"az could not be run ({exc.__class__.__name__})"
    token = result.stdout.strip()
    if result.returncode != 0 or not token:
        return None, "az is not signed in (run `az login`)"
    return token, ""


def resolve_auth(args: argparse.Namespace) -> tuple[str, str] | None:
    """Return (Authorization header value, method name), or None after printing guidance to stderr."""
    mode = args.auth
    if mode in ("auto", "entra"):
        token, reason = read_az_token()
        if token:
            return f"Bearer {token}", "Entra"
        if mode == "entra":
            print(f"ERROR: --auth entra needs a signed-in Azure CLI account, but {reason}.", file=sys.stderr)
            return None
        print(f"Note: Entra sign-in unavailable ({reason}); falling back to a PAT.", file=sys.stderr)
    pat = resolve_pat(args)
    if pat is None:
        return None
    return basic_authorization(pat), "PAT"


def resolve_pat(args: argparse.Namespace) -> str | None:
    pat = os.environ.get(args.pat_env, "").strip()
    if pat:
        return pat

    try:
        pat = (read_windows_credential(args.credential_target) or "").strip()
    except CredentialManagerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return None
    if pat:
        return pat

    print(
        f"ERROR: environment variable {args.pat_env} is empty and no usable "
        f"Windows Credential Manager entry was found for '{args.credential_target}'.\n"
        f"  PowerShell : $env:{args.pat_env} = '<pat>'\n"
        f"  bash       : export {args.pat_env}='<pat>'\n"
        f"  Credential Manager target: {args.credential_target}\n"
        "The PAT needs 'Work Items (Read, write & manage)' scope.\n"
        "Never pass the PAT as a command-line argument or store it in source code.",
        file=sys.stderr,
    )
    return None


def _render_discovery(items: Sequence[WorkItem], args: argparse.Namespace, include_synced: bool) -> int:
    grouped: dict[str, list[WorkItem]] = {}
    for item in items:
        grouped.setdefault(item.group, []).append(item)

    ordered_groups = sorted(grouped.keys(), key=group_sort_key)

    if args.json:
        payload = {
            "store": str(args.store).replace("\\", "/"),
            "include_synced": include_synced,
            "total": len(items),
            "groups": {
                group: [
                    {
                        "key": item.key,
                        "group": item.group,
                        "folder": item.folder,
                        "branch_slug": item.branch_slug,
                        "number": item.number,
                        "slug": item.slug,
                        "title": item.title,
                        "work_item_title": item.work_item_title,
                        "work_item_type": resolve_work_item_type(item, args.work_item_type),
                        "record_type": item.record_type,
                        "status": item.status,
                        "ado_state": map_state(item.status) if not args.no_state else None,
                        "source": item.source,
                        "record_path": _relative_source(item.record_path, args.store),
                        "synced": item.is_synced,
                        "ado_work_item_id": item.ado_work_item_id,
                        "ado_url": item.ado_url or None,
                        "ado_parent_id": item.ado_parent_id,
                        "ado_sync_hash": item.ado_sync_hash or None,
                    }
                    for item in grouped[group]
                ]
                for group in ordered_groups
            },
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    scope = "all (including synced)" if include_synced else "unsynced only"
    print(f"Discovered {len(items)} worklens item(s) across {len(ordered_groups)} folder(s) ({scope}):\n")
    if not items:
        print("  (none)")
        return 0

    for group in ordered_groups:
        group_items = grouped[group]
        print(f"[{group}] ({len(group_items)} item{'s' if len(group_items) != 1 else ''})")
        for item in group_items:
            wit = resolve_work_item_type(item, args.work_item_type)
            state = map_state(item.status) if not args.no_state else "(unset)"
            sync_badge = f"#{item.ado_work_item_id}" if item.is_synced else "unsynced"
            print(
                f"  {item.key:<42} {wit:<10} {state:<8} {sync_badge:<9} "
                f"{item.title}   <- {item.source}"
            )
        print()

    example_map = ",".join(f"{group}=<ID>" for group in ordered_groups[:3])
    print("Next step: confirm parent work item ID(s) with the user, then preview with --dry-run:")
    print("  --parent-id <ID>   (single parent for all selected items)")
    print(f"  --parent-map {example_map}   (per-folder or per-item parent IDs)")
    return 0


def _select_items(args: argparse.Namespace, project_root: Path) -> tuple[list[WorkItem], bool, int]:
    """Discover and filter worklens items according to CLI flags. Returns (items, include_synced, matched_total)."""
    if args.include_synced and args.unsynced_only:
        raise ValueError("Cannot combine --include-synced and --unsynced-only.")
    if args.branch and args.current_branch:
        raise ValueError("Cannot combine --branch and --current-branch.")
    wanted_groups = parse_groups(args.group)
    if args.file and (args.branch or args.current_branch or wanted_groups):
        raise ValueError("Cannot combine --file with --branch, --current-branch, or --group.")
    if wanted_groups and (args.branch or args.current_branch):
        raise ValueError("Cannot combine --group with --branch or --current-branch.")

    if args.file:
        items = collect_file_items(args.file, args.store)
    elif args.current_branch:
        branch_name = detect_current_branch(project_root)
        folder = resolve_branch_folder(args.store, branch_name, allow_newest=True)
        items = collect_folder_items(folder, args.store)
    elif args.branch:
        folder = resolve_branch_folder(args.store, args.branch, allow_newest=False)
        items = collect_folder_items(folder, args.store)
    elif wanted_groups:
        items = []
        seen_folders: set[Path] = set()
        for spec in wanted_groups:
            matched_folder = resolve_branch_folder(args.store, spec, allow_newest=False)
            if matched_folder not in seen_folders:
                seen_folders.add(matched_folder)
                items.extend(collect_folder_items(matched_folder, args.store))
    else:
        items = discover_work_items(args.store)

    wanted = parse_only(args.only)
    if wanted is not None:
        items = [item for item in items if _item_matches_only(item, wanted)]

    matched_before_sync_filter = len(items)

    scoped_folder_sync = bool(args.branch or args.current_branch or wanted_groups) and not args.discover
    if args.unsynced_only:
        include_synced = False
    elif args.include_synced:
        include_synced = True
    elif args.file or args.points_only or scoped_folder_sync:
        include_synced = True
    else:
        include_synced = False

    if not include_synced:
        items = [item for item in items if not item.is_synced]

    return items, include_synced, matched_before_sync_filter


def _init_ado_client(args: argparse.Namespace) -> AdoClient | None:
    """Validate org_url/project, resolve auth, and construct an AdoClient (or print error & return None)."""
    if not args.org_url:
        print(
            "ERROR: Could not infer Azure DevOps organization URL from git remote. Pass --org-url <url>.",
            file=sys.stderr,
        )
        return None
    try:
        args.org_url = validate_org_url(args.org_url)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return None
    if not args.project:
        print(
            "ERROR: Could not infer Azure DevOps project from git remote. Pass --project <name>.",
            file=sys.stderr,
        )
        return None
    auth = resolve_auth(args)
    if auth is None:
        return None
    return AdoClient(args.org_url, args.project, *auth)


def main(argv: Sequence[str] | None = None) -> int:
    global REPO_ROOT
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass
    args = build_parser().parse_args(argv)

    if sum((args.discover, args.backfill_bmad_tags, args.list_paths)) > 1:
        print("ERROR: --discover, --backfill-bmad-tags and --list-paths are mutually exclusive.", file=sys.stderr)
        return 2
    if args.offline and (args.backfill_bmad_tags or args.list_paths):
        print("ERROR: --offline cannot be used with --backfill-bmad-tags or --list-paths.", file=sys.stderr)
        return 2
    if args.offline and not args.dry_run:
        print("ERROR: --offline requires --dry-run.", file=sys.stderr)
        return 2

    project_root = args.project_root.resolve() if args.project_root is not None else find_project_root()
    REPO_ROOT = project_root
    if args.store is None:
        args.store = resolve_default_store(project_root)

    detected_org, detected_project = detect_ado_from_git(project_root)
    if not args.org_url:
        args.org_url = detected_org or DEFAULT_ORG_URL
    if not args.project:
        args.project = detected_project or DEFAULT_PROJECT
    if not args.credential_target:
        args.credential_target = f"{args.project}-AzureDevOps" if args.project else DEFAULT_CREDENTIAL_TARGET

    if args.list_paths:
        client = _init_ado_client(args)
        if client is None:
            return 2
        try:
            for structure, flag in (("iterations", "--iteration-path"), ("areas", "--area-path")):
                print(f"Valid values for {flag}:")
                print_classification_tree(client.get_classification_nodes(structure), args.project)
                print()
        except AdoError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.backfill_bmad_tags:
        try:
            parent_map = parse_parent_map(args.parent_map)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        parent_ids: list[int] = []
        if args.parent_id is not None:
            if args.parent_id <= 0:
                print(f"ERROR: --parent-id must be a positive integer, got {args.parent_id}.", file=sys.stderr)
                return 2
            parent_ids.append(args.parent_id)
        for pid in parent_map.values():
            if pid not in parent_ids:
                parent_ids.append(pid)
        if not parent_ids:
            print(
                "ERROR: --backfill-bmad-tags requires --parent-id <ID> (or --parent-map).",
                file=sys.stderr,
            )
            return 2
        client = _init_ado_client(args)
        if client is None:
            return 2
        try:
            return backfill_bmad_tags(client, parent_ids, args)
        except (AdoError, FileNotFoundError, OSError, UnicodeDecodeError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    try:
        items, include_synced, matched_before_sync_filter = _select_items(args, project_root)
    except (FileNotFoundError, LookupError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, (FileNotFoundError, ValueError)) else 1

    if args.discover:
        dup_ids = find_duplicate_ado_ids(items)
        if dup_ids:
            details = "; ".join(
                f"#{wid} ({', '.join(entry.source for entry in dupes)})"
                for wid, dupes in sorted(dup_ids.items())
            )
            print(f"WARNING: Duplicate ado_work_item_id collision detected: {details}", file=sys.stderr)
        return _render_discovery(items, args, include_synced)

    if not items:
        if matched_before_sync_filter > 0 and not include_synced:
            print("All matching worklens items are already synced; pass --include-synced to reconcile.")
            return 0
        if args.branch or args.current_branch or args.group or args.only or args.file:
            print("No matching worklens items found.", file=sys.stderr)
            return 1
        print("No unsynced worklens items found. Pass --include-synced to re-reconcile synced items.")
        return 0

    dup_ado_ids = find_duplicate_ado_ids(items)
    if dup_ado_ids:
        details = "; ".join(
            f"#{wid} ({', '.join(entry.source for entry in dupes)})"
            for wid, dupes in sorted(dup_ado_ids.items())
        )
        print(f"ERROR: Duplicate ado_work_item_id collision detected: {details}", file=sys.stderr)
        return 2

    try:
        missing_points = assign_points(items, args)
    except (EstimateError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not args.print_html:
        try:
            parent_map = parse_parent_map(args.parent_map)
            resolved_parents, missing_groups = resolve_parent_ids(items, args.parent_id, parent_map)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        if missing_groups:
            missing_list = ", ".join(missing_groups)
            example = ",".join(f"{group}=<ID>" for group in missing_groups)
            print(
                f"ERROR: Missing confirmed Azure DevOps parent work item ID for folder(s): {missing_list}.\n"
                f"  Supply --parent-id <ID> (for all items) or --parent-map {example}\n"
                "  Run --discover first to inspect grouped unsynced items without calling Azure DevOps.",
                file=sys.stderr,
            )
            return 2
    else:
        resolved_parents = []

    groups = sorted({item.group for item in items}, key=group_sort_key)
    print(f"Resolved {len(items)} worklens item(s) across {len(groups)} folder(s): {', '.join(groups)}")

    for index, item in enumerate(items):
        state = map_state(item.status) if not args.no_state else "(unset)"
        points = str(item.points) if item.points is not None else "-"
        wit = resolve_work_item_type(item, args.work_item_type)
        parent_label = f" -> #{resolved_parents[index]}" if resolved_parents else ""
        print(
            f"  {item.key:<32} {wit:<10} {state:<9} {points:>3}pt{parent_label}  "
            f"{item.title}   <- {item.source}"
        )

    total = sum(item.points for item in items if item.points is not None)
    iteration_arg = args.iteration_path.strip() if isinstance(args.iteration_path, str) else ""
    area_arg = args.area_path.strip() if isinstance(args.area_path, str) else ""
    assigned_arg = args.assigned_to.strip() if isinstance(args.assigned_to, str) else ""
    if args.points_only:
        iteration_banner = area_banner = assignee_banner = "(unchanged)"
    else:
        if args.print_html:
            default_field_label = "(unchanged)"
        elif args.dry_run and args.offline:
            default_field_label = "(parent unknown; offline)"
        else:
            default_field_label = "(inherit from parent on create; unchanged on update)"
        iteration_banner = iteration_arg or default_field_label
        area_banner = area_arg or default_field_label
        assignee_banner = assigned_arg or default_field_label
    print(
        f"\nIteration : {iteration_banner}"
        f"\nArea      : {area_banner}"
        f"\nAssignee  : {assignee_banner}"
        f"\nPoints    : {total} total across {len(items) - len(missing_points)}/{len(items)} items"
        f" -> {args.points_field}"
    )
    if missing_points:
        print(f"            no estimate for: {', '.join(missing_points)} (field left untouched)")
    print()

    if args.print_html:
        for item in items:
            desired = build_desired(item, args)
            print(f"===== {item.display_label} :: {desired['fields'][FIELD_TITLE]} =====")
            if FIELD_REPRO_STEPS in desired["fields"]:
                print("--- Repro Steps ---")
                print(desired["fields"][FIELD_REPRO_STEPS])
            else:
                print("--- Description ---")
                print(desired["fields"][FIELD_DESCRIPTION])
            print("--- Acceptance Criteria ---")
            print(desired["fields"][FIELD_ACCEPTANCE])
            print()
        return 0

    if args.dry_run and args.offline:
        try:
            return sync(
                AdoClient(args.org_url, args.project, "offline", "offline"),
                items,
                args,
                parent_ids=resolved_parents,
            )
        except (AdoError, OSError, UnicodeDecodeError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    client = _init_ado_client(args)
    if client is None:
        return 2
    try:
        prefetched_children: dict[int, list[dict[str, Any]]] = {}
        prefetched_parents: dict[int, dict[str, Any]] = {}
        for parent_id in dict.fromkeys(resolved_parents):
            parent, children = find_existing_children(client, parent_id, args.points_field)
            prefetched_parents[parent_id] = parent
            prefetched_children[parent_id] = children
            raw_parent_fields = parent.get("fields") if isinstance(parent, dict) else None
            parent_fields = raw_parent_fields if isinstance(raw_parent_fields, dict) else {}
            print(
                f"Parent #{parent_id}: [{parent_fields.get('System.WorkItemType')}] "
                f"{parent_fields.get(FIELD_TITLE)}  ({parent_fields.get('System.TeamProject')})"
            )
        print()
        return sync(
            client,
            items,
            args,
            parent_ids=resolved_parents,
            prefetched_children=prefetched_children,
            prefetched_parents=prefetched_parents,
        )
    except (AdoError, OSError, UnicodeDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
