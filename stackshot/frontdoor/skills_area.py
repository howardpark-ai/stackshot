"""skills_area.py: the shared skills area of a brain behind the front door: who may write it, where everyone else proposes, and whose name a change carries.

A brain backend with `skills_owner` and/or `skills_editors` set has two page areas:

  * `team-skills/<skill>[/...]`: the shared skills. Only the owner and the editors write there (a brain call that changes a page, with a slug or a page list under it).
  * `skill-proposals/<skill>/<short name>`: any member writes there. A proposal is how a plain member asks for a change; the board's owner reads it and applies it.

A brain with neither key is not touched by anything here: the call goes through exactly as it did.

`SkillsArea.gate(brain, caller, tool, args)` is called by `DoorTool.run` before a brain call. It either raises a ToolError (the refusal, in words a client shows as it is) or
returns the arguments to send, with the `edited_by` frontmatter of the pages written under the two areas set to the caller (the door sets it; whatever the caller wrote
there is replaced), and a `Note` whose `finish(outcome)` writes the one log line of the write: caller, tool, slug, result and which carrier of the name was used
(`log+frontmatter` for a put, `log` for a tool that changes a page in place: the git author of the page commit arrives with the board's publisher, which nothing calls yet).

Every brain tool is classified: READS (never refused), WRITES (a tool that changes a page, with the names of its arguments that hold a slug) or OTHER_WRITES (a change that
names no page). A tool in none of the three is refused for any call that names a page under either area, the owner's included, so a tool a brain adds later fails closed.
A slug that is not written exactly (`Team-Skills/x`, `team-skills/../x`, a leading or trailing slash, an encoded or look-alike slash) and that reads as a page under either area once
it is normalized is refused for everyone.

The rights are read from the config at the time of the write (`config_source`, which looks at the config file's signature and parses it again only when it changed), so an
editor named or removed there changes at the next write with no restart. A file that cannot be read again, or that parses but no longer has the skills keys of a brain that had
them, leaves the last good reading in force (the settings of the start when there has been none): a broken file never switches the area off and never gives a removed editor the
right back. The area is turned off by editing the config and restarting.

A write tool that takes a page list (`put_pages`) is refused whole when its `pages` is not a list of objects (a JSON string that holds a list, a string inside the list). In a call
of an unclassified tool, a text that starts with `{` or `[` and parses as JSON is searched inside too, so a slug carried in a JSON string is not a way past.
A text that is too deep (more than MAX_DEPTH levels), too long (more than MAX_JSON_CHARS) or too nested to parse is not searched, and the call of an unclassified tool that holds one is refused.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Callable, Iterable
from urllib.parse import unquote

from fastmcp.exceptions import ToolError

from stackshot.core.frontdoor_config import Backend, Settings
from stackshot.frontdoor.backend import log

SKILLS = "team-skills"
PROPOSALS = "skill-proposals"
AREAS = (SKILLS, PROPOSALS)
_SEG = r"[a-z0-9_][a-z0-9._-]*"
CANONICAL = {SKILLS: re.compile(rf"{SKILLS}/{_SEG}(?:/{_SEG})*"), PROPOSALS: re.compile(rf"{PROPOSALS}/{_SEG}/{_SEG}(?:/{_SEG})*")}
_SLASHES = str.maketrans({c: "/" for c in "\\∕⁄／⧸╱᜵⫻⫽﹨＼⧵"})

# Tools that only read: a call is never refused for the page it names.
READS = frozenset("""
entity synthesize get_page list_pages fetch find_pages get_page_upload get_write_request list_write_requests list_write_conflicts search query assemble_evidence search_modes
search_exact search_by_image get_tags get_links get_backlinks list_link_sources traverse_graph wanted_pages get_timeline get_brain_health get_versions get_brain_identity
get_raw_data resolve_slugs get_chunks whois get_ingest_log storage_find storage_get storage_list reveal_secret find_orphans rank_entities get_calibration_profile takes_list
takes_search takes_scorecard takes_calibration whoami sources_list sources_status sources_resolve_path get_recent_salience find_anomalies chronicle_day
chronicle_on_this_day chronicle_since chronicle_last_seen ontology_get ontology_dimensions ontology_conflicts volunteer_chronicle volunteer_context extraction_pending
entity_identity_list recall context_pack delta memory_recall get_memory_settings find_contradictions find_experts find_trajectory code_callers code_callees code_def
code_refs code_blast code_flow get_active_schema_pack list_schema_packs schema_stats schema_lint schema_graph schema_explain_type schema_review_orphans open_loops
questions_list questions_status learned list_skills get_skill get_skill_asset
""".split())

# Tools that change a page: the names of the arguments that hold a slug (a value of any shape is searched for text, so a list or an object in one is not a way past).
_SLUG = ("slug",)
WRITES: dict[str, tuple[str, ...]] = {
    "put_page": ("slug", "rename_from"), "edit_page": _SLUG, "append_page": _SLUG, "delete_page": _SLUG, "restore_page": _SLUG, "capture": _SLUG,
    "add_tag": _SLUG, "remove_tag": _SLUG, "add_timeline_entry": _SLUG, "revert_version": _SLUG, "put_raw_data": _SLUG,
    "takes_add": _SLUG, "takes_update": _SLUG, "takes_resolve": _SLUG, "takes_supersede": _SLUG, "begin_page_upload": _SLUG,
    "promote_guest_note": ("slug", "to"), "add_link": ("from", "to"), "remove_link": ("from", "to"),
    "extract_entities": ("source_slug",), "extract_facts": ("source_slug",), "memory_propose": ("target", "to"),
}
BATCH = "put_pages"       # `pages`: a list of {slug, content, ...}
STAMPED = frozenset({"put_page", BATCH})      # the tools whose content carries the page's frontmatter, so the door can set `edited_by` in it

# Tools that change something and name no page (an upload in progress was checked when it began).
OTHER_WRITES = frozenset("""
upload_page_part commit_page_upload abort_page_upload remember forget rate_answer log_ingest confirm_memory think request_tools ontology_propose memory_write
memory_conversation_mode forget_fact learned_keep learned_undo loops_close loops_mute loops_unmute questions_pin questions_refresh questions_unpin mute_notice cancel_write_request
""".split())


def unclassified(names: Iterable[str]) -> list[str]:
    """The tools of a catalog that are in none of the three tables: each is refused for a page under either area until it is classified."""
    known = READS | OTHER_WRITES | WRITES.keys() | {BATCH}
    return sorted(n for n in names if n not in known)


def proposal_sentence(slug: str = "") -> str:
    parts = slug.split("/")
    skill = parts[1] if len(parts) > 1 and re.fullmatch(_SEG, parts[1]) else "<skill>"
    return (f"you may not change {_shown(slug)}: the shared skills are changed by the board's owner and its editors. "
            f"Put your proposal at {PROPOSALS}/{skill}/<short name> (any member may write there); the board's owner reads it and applies it.")


def _shown(s: Any) -> str:
    return json.dumps(str(s)[:80])


def _strings(v: Any, depth: int = 0) -> Iterable[str]:
    if isinstance(v, str):
        yield v
    elif depth < 8 and isinstance(v, dict):
        for k, x in v.items():
            yield from _strings(k, depth + 1)
            yield from _strings(x, depth + 1)
    elif depth < 8 and isinstance(v, (list, tuple)):
        for x in v:
            yield from _strings(x, depth + 1)


MAX_DEPTH = 8  # how deep a call's arguments are searched (a text parsed as JSON costs one level, a list or object one more)
MAX_JSON_CHARS = 1_000_000  # the longest text that is parsed as JSON; a longer one that could be JSON is not searched and the call is refused


class _Unsearchable(Exception):
    """A part of an unclassified tool's arguments that cannot be searched for a page: too deep, too long or too nested to read."""


def _bracket_depth(t: str, limit: int) -> int:
    """How deep the brackets of a JSON-looking text nest (brackets inside a quoted string do not count), counted without parsing; stops as soon as `limit` is passed.
    The parser's own answer to a very deep text differs by Python version (a RecursionError, or a plain syntax error), so the depth is read here first."""
    n = top = 0
    quoted = escaped = False
    for ch in t:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            n += 1
            if n > top:
                top = n
                if top > limit:
                    return top
        elif ch in "]}":
            n -= 1
    return top


def _json_strings(v: Any, depth: int = 0) -> Iterable[str]:
    """Like `_strings`, and a text that starts with `{` or `[` and parses as JSON is searched inside too (to a depth of MAX_DEPTH, for a text of up to MAX_JSON_CHARS).
    What is left unsearched (a JSON-looking text past either limit, a container past the depth) raises `_Unsearchable`: the caller refuses, never lets it through."""
    if isinstance(v, str):
        yield v
        t = v.lstrip()
        if t[:1] in ("{", "["):
            if depth >= MAX_DEPTH:
                raise _Unsearchable("depth")
            if len(v) > MAX_JSON_CHARS:
                raise _Unsearchable("size")
            if _bracket_depth(t, MAX_DEPTH - depth - 1) > MAX_DEPTH - depth - 1:
                raise _Unsearchable("depth")
            try:
                inner = json.loads(t)
            except RecursionError:
                raise _Unsearchable("depth") from None
            except ValueError:
                return
            yield from _json_strings(inner, depth + 1)
    elif isinstance(v, (dict, list, tuple)):
        if depth >= MAX_DEPTH:
            raise _Unsearchable("depth")
        if isinstance(v, dict):
            for k, x in v.items():
                yield from _json_strings(k, depth + 1)
                yield from _json_strings(x, depth + 1)
        else:
            for x in v:
                yield from _json_strings(x, depth + 1)


def normalize(raw: str) -> str:
    """`raw` as a page address would be read once look-alikes are undone: percent-decoding, compatibility forms (a full-width letter), the slashes that are not '/', control and
    format characters, surrounding space and case."""
    s = raw
    for _ in range(3):
        d = unquote(s)
        if d == s:
            break
        s = d
    s = unicodedata.normalize("NFKC", s).translate(_SLASHES)
    s = "".join(c for c in s if unicodedata.category(c)[0] != "C").strip()
    return s.casefold()


def resolved(n: str) -> str:
    out: list[str] = []
    for p in n.split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            if out:
                out.pop()
            continue
        out.append(p)
    return "/".join(out)


def area_of(raw: str) -> tuple[str | None, bool]:
    """(the area `raw` names, whether it names it exactly). The area is the one the normalized address, or that address with its '.' and '..' parts resolved, lies under."""
    n = normalize(raw)
    for form in (n.lstrip("/"), resolved(n)):
        for a in AREAS:
            if form == a or form.startswith(a + "/"):
                return a, raw == n and CANONICAL[a].fullmatch(raw) is not None
    return None, False


def stamp(text: str, who: str) -> str:
    """`text` (a page's markdown) with `edited_by: <who>` as the one such key of its frontmatter; a page with no frontmatter gets one."""
    line = f"edited_by: {json.dumps(who)}"
    lines = text.split("\n")
    cr = "\r" if lines and lines[0].endswith("\r") else ""
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            kept: list[str] = []
            skipping = False
            for ln in lines[1:end]:
                if re.match(r"""^["']?edited_by["']?\s*:""", ln):
                    skipping = True
                    continue
                if skipping and ln[:1] in (" ", "\t"):
                    continue
                skipping = False
                kept.append(ln)
            return "\n".join(["---" + cr] + kept + [line + cr] + lines[end:])
    return f"---{cr}\n{line}{cr}\n---{cr}\n{text}"


class Note:
    """One allowed write: its log line is written when the call ends."""

    def __init__(self, caller: str, tool: str, slugs: list[str], carrier: str):
        self.caller, self.tool, self.slugs, self.carrier = caller, tool, slugs, carrier

    def finish(self, outcome: str) -> None:
        log.info("skills write: caller=%s tool=%s slug=%s result=%s carrier=%s", _shown(self.caller), self.tool, _shown(",".join(self.slugs)), outcome, self.carrier)


def _refuse(caller: str | None, tool: str, slugs: list[str], why: str, text: str) -> ToolError:
    log.info("skills write: caller=%s tool=%s slug=%s result=refused:%s", _shown(caller or ""), tool, _shown(",".join(slugs)), why)
    return ToolError(text)


class SkillsArea:
    def __init__(self, settings: Settings, reread: Callable[[], Settings] | None = None):
        self.settings = settings
        self.reread = reread

    def backend(self, brain: str) -> Backend | None:
        """The brain backend `brain` as the config says now (the last good reading while the file cannot be read, the start's before any); None for a name that is no brain."""
        s = self.reread() if self.reread is not None else self.settings
        return next((x for x in s.backends if x.name == brain and x.kind == "brain"), None)

    def can_write(self, brain: str, caller: str | None) -> bool:
        b = self.backend(brain)
        return bool(b and b.skills and caller and (caller == b.skills_owner or caller in b.skills_editors))

    def _paths(self, tool: str, args: dict[str, Any]) -> list[str]:
        """Every text of the call that could be a page's address: the slug arguments of a classified tool, every text of the call of an unclassified one."""
        if tool in WRITES:
            return [s for k in WRITES[tool] for s in _strings(args.get(k))]
        if tool == BATCH:
            pages = args.get("pages")
            if isinstance(pages, list):
                return [s for p in pages for s in (_strings(p.get("slug")) if isinstance(p, dict) else _strings(p))]
            return list(_strings(pages))
        if tool in OTHER_WRITES:
            return []
        return list(_json_strings(args))

    def gate(self, brain: str, caller: str | None, tool: str, args: dict[str, Any]) -> tuple[dict[str, Any], Note | None]:
        """(the arguments to send, the note to finish when the call ends) for a brain call, or a ToolError. A brain with no skills setting, a read and a call that names no page
        under either area are returned as they came, with no note."""
        if tool in READS:
            return args, None
        b = self.backend(brain)
        if b is None or not b.skills:
            return args, None
        if tool == BATCH and not (isinstance(args.get("pages"), list) and all(isinstance(p, dict) for p in args["pages"])):
            raise _refuse(caller, tool, [], "bad-pages", "put_pages needs `pages` to be a list of objects, each with a slug and content: a text, or a text inside the list, is refused because the shared skills area cannot be checked in it.")
        try:
            paths = self._paths(tool, args)
        except _Unsearchable as e:
            raise _refuse(caller, tool, [], f"unsearchable-{e}",
                          f"tool '{tool}' is not one the front door knows how to keep out of the shared skills area, and its arguments are too deep, too long or too nested to be searched for a page under {SKILLS}/ or {PROPOSALS}/, so the call is refused.") from None
        hits = [(raw, *area_of(raw)) for raw in paths]
        hits = [h for h in hits if h[1] is not None]
        if not hits:
            return args, None
        slugs = [h[0] for h in hits]
        known = tool in WRITES or tool == BATCH or tool in OTHER_WRITES
        if not known:
            raise _refuse(caller, tool, slugs, "unclassified-tool",
                          f"tool '{tool}' is not one the front door knows how to keep out of the shared skills area, so a call of it that names a page under {SKILLS}/ or {PROPOSALS}/ is refused.")
        if not caller:
            raise _refuse(caller, tool, slugs, "no-caller", "the shared skills area can be written only by a named member.")
        # a proposal page that is spelled right but lacks a part (`skill-proposals/x`) is told its shape below; every other page that is not written exactly is refused here
        inexact = next((h[0] for h in hits if not h[2] and not (h[1] == PROPOSALS and h[0] == normalize(h[0]) == resolved(h[0]))), None)
        if inexact is not None:
            raise _refuse(caller, tool, slugs, "inexact-slug",
                          f"{_shown(inexact)} is not an exact page address: write it in lower case, with '/' between its parts, no leading or trailing '/', no '.' or '..' part and no encoded or look-alike slash.")
        owner = caller == b.skills_owner or caller in b.skills_editors
        for raw, area, _ in hits:
            if area == SKILLS and not owner:
                raise _refuse(caller, tool, slugs, "not-editor", proposal_sentence(raw))
            if area == PROPOSALS and not CANONICAL[PROPOSALS].fullmatch(raw):
                raise _refuse(caller, tool, slugs, "bad-proposal-slug", f"{_shown(raw)} is not a proposal page: write it at {PROPOSALS}/<skill>/<short name>.")
        stamped = tool in STAMPED
        if stamped:
            args = self._stamped(tool, dict(args), caller)
        return args, Note(caller, tool, slugs, "log+frontmatter" if stamped else "log")

    @staticmethod
    def _stamped(tool: str, args: dict[str, Any], caller: str) -> dict[str, Any]:
        if tool == "put_page":
            if isinstance(args.get("content"), str):
                args["content"] = stamp(args["content"], caller)
        elif isinstance(args.get("pages"), list):
            pages = []
            for p in args["pages"]:
                if isinstance(p, dict) and isinstance(p.get("slug"), str) and isinstance(p.get("content"), str) and area_of(p["slug"])[0]:
                    p = {**p, "content": stamp(p["content"], caller)}
                pages.append(p)
            args["pages"] = pages
        return args

    def text(self, caller: str | None, brains: list[str]) -> str:
        """The paragraph the front door adds to its instructions for a caller whose brains include one with the skills area on; "" when none does."""
        on = [b for b in (self.backend(n) for n in brains) if b is not None and b.skills]
        if not on:
            return ""
        mine = any(caller and (caller == b.skills_owner or caller in b.skills_editors) for b in on)
        who = (f"You may change them: write the page under {SKILLS}/, and your name is recorded on every change." if mine else
               f"You may read them but not change them: put a proposed change at {PROPOSALS}/<skill>/<short name>, which any member may write; the board's owner reads it and applies it.")
        return (f"SHARED SKILLS: the team's skills are the pages under {SKILLS}/ of the shared brain. {who} "
                f"A lesson that is the team's goes to a proposal page ({PROPOSALS}/<skill>/<short name>); a personal one stays in the person's own memory.")


def config_source(start: Settings) -> Callable[[], Settings]:
    """A function that gives the front door's settings as the config file says now: the file is parsed again only when its signature changed; `start` until it has been read well.
    The last good reading stays in force when the file cannot be read (a parse error, a half-written file) and when it parses but lacks the skills keys of a brain that had
    them (a truncated file): one line is logged for each such signature, and the file is not parsed again until it changes."""
    from stackshot.core import config as _cfg, frontdoor_config as _fc
    state: dict[str, Any] = {"sig": _cfg.signature(), "settings": start}

    def with_area(s: Settings) -> set[str]:
        return {b.name for b in s.backends if b.kind == "brain" and b.skills}

    def current() -> Settings:
        sig = _cfg.signature()
        if sig is not None and sig != state["sig"]:
            state["sig"] = sig
            try:
                new, _ = _fc.parse(_cfg.load(_cfg.PATH))
            except Exception as e:      # noqa: BLE001  (a config that cannot be read now never changes who may write)
                log.warning("skills area: the config could not be read again, the last good reading stays in force (%s: %s)", type(e).__name__, str(e)[:120])
                return state["settings"]
            lost = with_area(state["settings"]) - with_area(new)
            if lost:
                log.warning("skills area: the config read again has no skills keys for %s, so it is taken as a failed read and the last good reading stays in force", ", ".join(sorted(lost)))
                return state["settings"]
            state["settings"] = new
        return state["settings"]
    return current
