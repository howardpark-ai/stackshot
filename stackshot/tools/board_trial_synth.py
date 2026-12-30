"""board_trial_synth.py: the shape of a board in counts and length distributions (`shape`), and an invented board of that shape at any multiple of its size (`generate`). Standard library only.

The shape holds numbers under fixed names, never a word, name or id of the board it was read from, so it can be carried to a test machine that must hold no real data. The generated board is
laid out as the trial reads one (board_trial_work.board_at): the store inside its own git history, state files, and a pages repository."""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import time
from pathlib import Path

from stackshot.tools import board_trial_work as _work

VERSION = 1
AT = (0, 10, 25, 50, 75, 90, 99, 100)      # the percentiles a distribution is kept as
SYNTHETIC = "generated-board"              # a file at the root of a generated board: what it holds is invented
RECORDS = {"landed": ("landed.json", "closes"), "for_you": ("for-you.json", "keys"), "pending_answer": ("answers.json", None), "page_debt": ("ledger.json", None),
           "held_line": ("handback-held.json", None), "recheck": ("recheck.json", "pending")}
# The size the design page reports for a live board, for a run with no shape file.
TODAY = {"items": 2500, "commits": 30000}
WORDS = ("board item page step data read draw send time list row note link plan check test build release change value field record count size copy file line text mark "
         "open close keep move add set show load store query index server client view panel card group chip label date hour week answer ask option").split()
PEOPLE = 6      # invented sessions that move items


def dist(values: list[float]) -> dict:
    v = sorted(values)
    if not v:
        return {"n": 0, "mean": 0, "at": [0] * len(AT)}
    return {"n": len(v), "mean": round(sum(v) / len(v), 1), "at": [v[round(p / 100 * (len(v) - 1))] for p in AT]}


def sample(d: dict, rng: random.Random) -> int:
    """A value drawn from a kept distribution: a straight line between the two percentiles a uniform draw falls between."""
    u = rng.random() * 100
    for i in range(1, len(AT)):
        if u <= AT[i]:
            low, high = d["at"][i - 1], d["at"][i]
            return round(low + (high - low) * (u - AT[i - 1]) / (AT[i] - AT[i - 1]))
    return round(d["at"][-1])


# ---------------------------------------------------------------- the shape of a board

def _json_file(path: Path) -> object:
    try:
        return _work.parsed(path.read_bytes())
    except OSError:
        return None


def _length(value: object) -> int:
    return len(value) if isinstance(value, str) else len(json.dumps(value, ensure_ascii=False))


def shape(board: _work.Board) -> dict:
    """Counts and length distributions of the board at `board`: numbers only."""
    lengths: dict[str, list[float]] = {k: [] for k in ("subject", "description", "next", "ask", "steps", "step_text", "options", "answers", "answer_text", "timeline",
                                                        "timeline_text", "after", "item_bytes")}
    counts = {"items": 0, "completed": 0, "decision": 0, "test": 0, "unreadable": 0}
    movers: set[str] = set()
    for _gid, path in _work.item_files(board.store):
        doc = _json_file(path)
        if not isinstance(doc, dict):
            counts["unreadable"] += 1
            continue
        meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        counts["items"] += 1
        counts["completed"] += doc.get("status") == "completed"
        counts["decision"] += "decision" in str(meta.get("needs") or "")
        counts["test"] += meta.get("test") is True
        movers.add(str(meta.get("mover") or ""))
        lengths["item_bytes"].append(path.stat().st_size)
        lengths["subject"].append(_length(doc.get("subject") or ""))
        lengths["description"].append(_length(doc.get("description") or ""))
        for name in ("next", "ask"):
            if meta.get(name):
                lengths[name].append(_length(meta[name]))
        for field, count, text in (("steps", "steps", "step_text"), ("answers", "answers", "answer_text"), ("timeline", "timeline", "timeline_text")):
            rows = meta.get(field) if isinstance(meta.get(field), list) else []
            lengths[count].append(len(rows))
            lengths[text] += [_length(r.get("text") or "") for r in rows if isinstance(r, dict)]
        for field in ("options", "after"):
            if isinstance(meta.get(field), list):
                lengths[field].append(len(meta[field]))
    _prefix, commits = _work.history(board.store)
    versions: dict[str, int] = {}
    for _sha, _ct, rels in commits:
        for rel in rels:
            versions[rel] = versions.get(rel, 0) + 1
    out: dict = {"v": VERSION, "counts": counts, "movers": len(movers - {""}), "lengths": {k: dist(v) for k, v in lengths.items()},
                 "history": {"commits": len(commits), "versions_per_item": dist([versions.get(f"{p.parent.name}/{p.name}", 1) for _g, p in _work.item_files(board.store)]),
                             "files_per_commit": dist([len(r) for _s, _c, r in commits])}}
    translations = [p for p in (board.state / "translations").glob("*/*.json")]
    canvases = [p for p in (board.state / "canvas").glob("*/*.html")]
    out["translations"] = {"files": len(translations), "languages": len({p.parent.name for p in translations}), "bytes": dist([p.stat().st_size for p in translations])}
    out["canvases"] = {"records": len(list((board.state / "canvas").glob("*/canvas.json"))), "page_bytes": dist([p.stat().st_size for p in canvases])}
    records = {}
    for kind, (name, field) in RECORDS.items():
        doc = _json_file(board.state / name)
        held = doc.get(field) if isinstance(doc, dict) and field else doc
        records[kind] = len(held) if isinstance(held, (dict, list)) else 0
    out["records"] = records
    github = _json_file(board.store / "github.json")
    out["map"] = {name: len(github[name]) if isinstance(github, dict) and isinstance(github.get(name), dict) else 0 for name in ("issues", "aliases")}
    projects = _json_file(board.store / "projects.json")
    out["projects"] = len(projects["pages"]) if isinstance(projects, dict) and isinstance(projects.get("pages"), dict) else 0
    pages = [p for p in board.pages.rglob("*.md")] if board.pages else []
    out["pages"] = {"files": len(pages), "bytes": dist([p.stat().st_size for p in pages])}
    return out


def today(items: int = TODAY["items"], commits: int = TODAY["commits"]) -> dict:
    """A shape for a run with no shape file: the reported size of a live board, its lengths assumed."""
    def around(low: int, mid: int, high: int) -> dict:
        return {"n": items, "mean": mid, "at": [low, low, (low + mid) // 2, mid, (mid + high) // 2, high, high * 2, high * 3]}
    return {"v": VERSION, "counts": {"items": items, "completed": items * 9 // 10, "decision": items // 50, "test": 0, "unreadable": 0}, "movers": PEOPLE,
            "lengths": {"subject": around(30, 70, 120), "description": around(100, 350, 700), "next": around(40, 200, 600), "ask": around(80, 160, 240), "steps": around(0, 3, 8),
                        "step_text": around(30, 90, 200), "options": around(2, 3, 4), "answers": around(0, 1, 3), "answer_text": around(10, 80, 300), "timeline": around(0, 3, 10),
                        "timeline_text": around(40, 120, 300), "after": {**around(1, 1, 3), "n": items // 20}, "item_bytes": around(800, 2500, 6000)},
            "history": {"commits": commits, "versions_per_item": around(2, 14, 40), "files_per_commit": around(1, 1, 3)},
            "translations": {"files": items, "languages": 1, "bytes": around(200, 900, 2500)}, "canvases": {"records": 200, "page_bytes": around(5000, 30000, 100000)},
            "records": {"landed": 300, "for_you": 200, "pending_answer": 5, "page_debt": 20, "held_line": 10, "recheck": 30}, "map": {"issues": items, "aliases": items // 3},
            "projects": 40, "pages": {"files": 60, "bytes": around(1000, 6000, 30000)}}


# ---------------------------------------------------------------- a board of that shape

def _text(n: int, rng: random.Random) -> str:
    if n <= 0:
        return ""
    words, size = [], 0
    while size <= n:
        words.append(rng.choice(WORDS))
        size += len(words[-1]) + 1
    return " ".join(words)[:n].rstrip() or "x"


def _bulleted(n: int, rng: random.Random) -> str:
    return "\n".join("- " + _text(min(110, n - at), rng) for at in range(0, max(n, 1), 112))


class _Item:
    """One invented item and its versions: what stays the same, and what grows from one version to the next."""

    def __init__(self, n: int, shape: dict, total: int, projects: list[str], now: float, rng: random.Random):
        lengths = shape["lengths"]
        self.n, self.gid = n, f"s{n}"
        self.completed = rng.random() < shape["counts"]["completed"] / max(1, shape["counts"]["items"])
        self.decision = not self.completed and rng.random() < shape["counts"]["decision"] / max(1, shape["counts"]["items"] - shape["counts"]["completed"])
        created = now - rng.uniform(1.0, 365.0) * 86400.0
        k = max(1, sample(shape["history"]["versions_per_item"], rng))
        self.times = [created, *sorted(rng.uniform(created, now) for _ in range(k - 1))]
        self.project = rng.choice(projects)
        self.writer = f"builder-{rng.randrange(max(1, shape['movers']))}"
        self.subject = _text(max(5, sample(lengths["subject"], rng)), rng)
        self.description = _bulleted(max(10, sample(lengths["description"], rng)), rng)
        self.step_texts = [_text(max(5, sample(lengths["step_text"], rng)), rng) for _ in range(sample(lengths["steps"], rng))]
        self.answers = [_text(max(3, sample(lengths["answer_text"], rng)), rng) for _ in range(sample(lengths["answers"], rng))]
        self.timeline = [_text(max(5, sample(lengths["timeline_text"], rng)), rng) for _ in range(sample(lengths["timeline"], rng))]
        self.options = [_text(20, rng) for _ in range(max(2, sample(lengths["options"], rng)))] if self.decision else []
        self.ask = f"Decide: {_text(max(20, sample(lengths['ask'], rng) - 60), rng)}? · Recommend: {_text(10, rng)} · Stakes: low · By: no date" if self.decision else ""
        self.after = [f"s{rng.randrange(1, total + 1)}"] if rng.random() < lengths["after"]["n"] / max(1, shape["counts"]["items"]) else []

    def version(self, j: int) -> bytes:
        k, at = len(self.times), self.times[j]
        grown = (j + 1) / k
        last = j == k - 1
        done = int(len(self.step_texts) * (1.0 if self.completed and last else grown * 0.8))
        meta: dict = {"project": self.project, "mover": _work.MEMBER if self.decision else self.writer}
        if self.step_texts:
            meta["steps"] = [{"text": f"{self.writer}: {t}", "status": "done" if i < done else "open", "by": self.writer, "at": at} for i, t in enumerate(self.step_texts)]
            meta["next"] = "\n".join(s["text"] for s in meta["steps"] if s["status"] == "open")
        if self.answers:
            meta["answers"] = [{"ts": at, "kind": "comment", "text": t, "via": "board"} for t in self.answers[:int(len(self.answers) * grown)]]
        if self.timeline:
            meta["timeline"] = [{"at": at, "by": self.writer, "text": t} for t in self.timeline[:int(len(self.timeline) * grown)]]
        if self.after:
            meta["after"] = self.after
        if self.decision:
            meta.update(needs=["decision"], ask=self.ask, options=[{"label": o, "line": o, "recommended": i == 0} for i, o in enumerate(self.options)])
        doc = {"id": str(self.n), "subject": self.subject, "description": self.description, "status": "completed" if self.completed and last else "open",
               "updated": at, "state_updated": at, "confirmed": at, "written_by": self.writer, "metadata": meta}
        doc["generated_version"] = j      # a key nothing reads, so that two versions of one item are never the same bytes
        return json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")


def _git_env() -> dict[str, str]:
    return {**os.environ, "GIT_AUTHOR_NAME": "trial", "GIT_AUTHOR_EMAIL": _work.ADDRESS, "GIT_COMMITTER_NAME": "trial", "GIT_COMMITTER_EMAIL": _work.ADDRESS,
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def _git(repo: Path, *args: str) -> None:
    if subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=_git_env(), timeout=1800).returncode:
        raise _work.Refused(f"git {args[0]} failed while generating a board")


def _history(data: Path, items: list[_Item], commits: int) -> None:
    """The store's git history, through `git fast-import`: every item's versions in time order, shared out over `commits` commits."""
    events = sorted((at, item.n, j) for item in items for j, at in enumerate(item.times))
    commits = max(1, min(commits, len(events)))
    proc =subprocess.Popen(["git", "-C", str(data), "fast-import", "--quiet"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_git_env())
    assert proc.stdin is not None
    try:
        for c in range(commits):
            chunk = events[c * len(events) // commits:(c + 1) * len(events) // commits]
            proc.stdin.write(f"commit refs/heads/main\ncommitter trial <{_work.ADDRESS}> {int(chunk[-1][0])} +0000\ndata 5\nsave\n\n".encode())
            for _at, n, j in {n: (at, n, j) for at, n, j in chunk}.values():      # one version of an item a commit: the latest of the chunk
                body = items[n - 1].version(j)
                proc.stdin.write(f"M 100644 inline board-data/s/{n}.json\ndata {len(body)}\n".encode() + body + b"\n")
    finally:
        proc.stdin.close()
        if proc.wait(timeout=1800):
            raise _work.Refused("git fast-import failed while generating a board")


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), encoding="utf-8")


def generate(shape: dict, out: Path, scale: int = 1, seed: int = 1) -> dict:
    """An invented board of `shape` with `scale` times its items, history, translations, canvases and records, at `out` (which must not exist). → its counts."""
    if shape.get("v") != VERSION:
        raise _work.Refused("this shape was written by another version of the trial")
    rng, now = random.Random(seed), time.time()
    total = max(1, shape["counts"]["items"] * scale)
    out.mkdir(mode=0o700)
    data, store, state, pages = out / "data", out / "data/board-data", out / "state", out / "pages"
    (store / "s").mkdir(parents=True)
    state.mkdir()
    pages.mkdir()
    (out / SYNTHETIC).write_text("every word in this board is invented\n", encoding="utf-8")
    projects = [f"projects/area-{i}" for i in range(max(1, shape["projects"]))]
    items = [_Item(n, shape, total, projects, now, rng) for n in range(1, total + 1)]
    _git(data, "init", "-q", "-b", "main")
    _history(data, items, max(1, shape["history"]["commits"] * scale))
    _git(data, "reset", "-q", "--hard")
    _write(store / "next-id", str(total + 1))
    _write(store / "anchors.json", {})
    _write(store / "projects.json", {"pages": {key: {"title": key[9:], "name": key[9:], "org": "work", "tags": [], "type": "project", "session": f"builder-{i % max(1, shape['movers'])}",
                                                     "status": "active"} for i, key in enumerate(projects)}})
    mirrored = items[:min(total, shape["map"]["issues"] * scale)]
    _write(store / "github.json", {"repo": "", "issues": {i.gid: i.n for i in mirrored}, "aliases": {f"l{i.n}": i.gid for i in items[:min(total, shape["map"]["aliases"] * scale)]}})
    _git(data, "add", "-A")
    _git(data, "commit", "-q", "-m", "board files")
    _state(shape, state, items, scale, now, rng)
    _git(pages, "init", "-q", "-b", "main")
    for i in range(max(len(projects), shape["pages"]["files"])):
        key = projects[i] if i < len(projects) else f"projects/note-{i}"
        _write(pages / f"{key}.md", f"---\ntitle: {key[9:]}\n---\n\n# {key[9:]}\n\n## Current state\n\n{_text(max(20, sample(shape['pages']['bytes'], rng)), rng)}\n")
    _git(pages, "add", "-A")
    _git(pages, "commit", "-q", "-m", "pages")
    return {"items": total, "versions": sum(len(i.times) for i in items), "scale": scale}


def _state(shape: dict, state: Path, items: list[_Item], scale: int, now: float, rng: random.Random) -> None:
    some = {kind: items[-max(1, shape["records"][kind] * scale):] if shape["records"][kind] else [] for kind in RECORDS}
    closed = [i for i in items if i.completed]
    _write(state / "landed.json", {"closes": {i.gid: {"ts": now - rng.uniform(0, 30) * 86400.0, "outcome": "done", "by": i.writer, "project": i.project, "cleared": 0}
                                              for i in closed[-max(1, shape["records"]["landed"] * scale):] if shape["records"]["landed"]}})
    _write(state / "for-you.json", {"rows": [], "keys": {f"{i.gid}:done:{k}": now for k, i in enumerate(some["for_you"])}, "seq": len(some["for_you"])})
    _write(state / "answers.json", {i.gid: {"ts": now, "kind": "comment", "text": _text(80, rng), "via": "board"} for i in some["pending_answer"]})
    _write(state / "ledger.json", {i.project: {i.writer: {"ts": now, "item": i.gid}} for i in some["page_debt"]})
    _write(state / "handback-held.json", {f"{i.gid}|{k}": {"gid": i.gid, "ts": now} for k, i in enumerate(some["held_line"])})
    _write(state / "recheck.json", {"pending": {f"close:{i.gid}": {"gid": i.gid} for i in some["recheck"]}, "later": {}})
    _write(state / "recheck-queue.jsonl", "".join(json.dumps({"t": now, "kind": "close", "gid": i.gid}) + "\n" for i in some["recheck"]))
    languages = ["ko", "ja", "de"][:max(1, shape["translations"]["languages"])]
    for k in range(min(shape["translations"]["files"] * scale, len(items) * len(languages))):
        item = items[k % len(items)]
        _write(state / "translations" / languages[k // len(items)] / f"{item.gid}.json",
               {"strings": {item.subject: _text(max(10, sample(shape["translations"]["bytes"], rng) - len(item.subject) - 40), rng)}, "tries": 0})
    for number in range(1, shape["canvases"]["records"] * scale + 1):
        item = items[(number - 1) * 7 % len(items)]
        body = f'<div data-decision="{item.n}"><button data-option="{_text(8, rng)}">{_text(8, rng)}</button></div><p>{_text(sample(shape["canvases"]["page_bytes"], rng), rng)}</p>'
        sha = hashlib.sha256(body.encode()).hexdigest()
        _write(state / "canvas" / str(number) / f"{sha}.html", body)
        _write(state / "canvas" / str(number) / "canvas.json", {"schema": 1, "number": number, "title": _text(30, rng), "item": item.gid,
                                                                "current": {"sha256": sha, "bytes": len(body), "modified": now, "session": item.writer}, "versions": []})
