"""Dependency-aware evidence, preserving immutable receipts and native bind identities."""

from __future__ import annotations
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby, takewhile
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Literal

from layerweave.support import api

DAGS = ("数学前提", "Lean 导入")
GROUPS = {
    "数学前提": "mathematical",
    "依赖": "mathematical",
    "数学依赖": "mathematical",
    "Lean 导入": "import",
    "源码导入": "import",
    "核验入口": "evidence",
    "证据": "evidence",
    "形式化": "evidence",
    "对照": "comparison",
    "类比": "comparison",
}
REPLAY = "math_replay"
OWNED = "math_sync_edge"
REVIEW = "math_manual_review"
CHECKPOINT = "math_checkpoint"
RELATIONS = "math_relation_basis"
TABLES = {
    RELATIONS: {
        "id_source": "provided",
        "fields": {"refs": "JSON"},
        "exchange": {"on_copy": "skip"},
    },
    REVIEW: {
        "fields": {
            "item_id": {"type": "INTEGER", "nullable": False},
            "review": {"type": "JSON", "nullable": False},
        },
        "logical_references": [{"fields": ["project_id", "item_id"], "kind": "object"}],
    },
    CHECKPOINT: {
        "fields": {"name": "TEXT", "clock": "TEXT", "cursor": "INTEGER", "payload": "JSON"},
        "exchange": {"on_copy": "skip"},
    },
    REPLAY: {
        "fields": {
            "item_id": {"type": "INTEGER", "nullable": False},
            "receipt": {"type": "JSON", "nullable": False},
        },
        "logical_references": [{"fields": ["project_id", "item_id"], "kind": "object"}],
    },
    OWNED: {
        "id_source": "provided",
        "fields": {"namespace": "TEXT", "active": "INTEGER", "key": "JSON"},
        "exchange": {"on_copy": "skip"},
    },
}


def setup(book, kind):
    with closing(api.open_database(book.path)) as db:
        if kind not in api.table_specs(db):
            api.register_tables(db, {kind: TABLES[kind]})


def tool_rows(book, tx, kind):
    if kind not in api.table_specs(tx.connection):
        return []
    return tx.read(kind, project_id=book.pid)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest(value):
    return sha(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
    )


def edges(book, tx):
    return [
        e
        for e in tx.read(
            "bind", filters={"source_project_id": book.pid, "target_project_id": book.pid}
        )
        if e["tips"] != "annotates"
    ]


def edge_key(edge):
    return (edge["source_id"], edge["target_id"], edge["tips"])


def check_cycles(existing, added, dag_relations):
    """Only forbid a new cycle within a declared relation. Generic links can be cyclic."""
    graphs = defaultdict(lambda: defaultdict(set))
    for a, b, r in existing:
        if r in dag_relations:
            graphs[r][a].add(b)
    for a, b, r in added:
        if r not in dag_relations:
            continue
        graph = graphs[r]
        stack = [b]
        seen = set()
        while stack:
            node = stack.pop()
            if node == a:
                raise ValueError(f"「{r}」关系成环，无法连接 {a} → {b}")
            if node not in seen:
                seen.add(node)
                stack.extend(graph.get(node, ()))
        graph[a].add(b)


def closure(start, adj):
    stack = [start]
    seen = set()
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(adj.get(node, ()))
    return seen


def current_tags(info, state):
    if state not in {"stale", "failed", "incomplete"}:
        return info["tags"]
    return list(
        dict.fromkeys(
            [t for t in info["tags"] if t not in {"已核验快照", "已核验", "已验证"}]
            + [{"stale": "需复核", "failed": "重放失败", "incomplete": "依赖未登记"}[state]]
        )
    )


def source_key(info):
    """Compatibility with 0.4 receipt hashes. Display names, tags and positions are not proof inputs."""
    meta = info["metadata"]
    context = {
        k: meta[k]
        for k in (
            "declaration",
            "toolchain",
            "lean_toolchain",
            "report_sha256",
            "evidence",
            "path",
            "source",
        )
        if k in meta
    }
    return sha(info["text"]), info["kind"], digest(context)


def archive(info):
    meta = info["metadata"]
    return meta.get("recorded_lf_sha256") or meta.get("archived_sha256")


def update_evidence_fields(old, info):
    # A sticky bit cannot tell changed, restored and reverified data apart.
    # The original baseline remains recoverable from the native transaction journal.
    if old and signal(old) != signal(info):
        info.pop("unbound_review", None)
    return info


def changes(db, after=0):
    while True:
        page = api.read_changes(db, after=after, limit=400)
        yield from page["changes"]
        if not page["has_more"]:
            break
        after = page["next_cursor"]


def proof_relation(relation):
    return GROUPS.get(relation) in {"mathematical", "import", "evidence"}


def proof_edge(edge, members, project_id):
    return (
        edge
        and edge["source_kind"] == "object"
        and edge["target_kind"] == "object"
        and proof_relation(edge["tips"])
        and edge["source_project_id"] == project_id
        and edge["target_project_id"] == project_id
        and edge["source_id"] in members
        and edge["target_id"] in members
    )


def remember_relations(book, tx, src, dst, relation):
    """A manual graph predates import batches. Preserve its real edges, not an assumed empty set."""
    if "information" not in src or "information" not in dst or src["information"].get("sync"):
        return
    if not proof_relation(relation) or book.notes in (src["layer"], dst["layer"]):
        return
    if tx.read(RELATIONS, project_id=book.pid, id=src["id"]):
        return
    outgoing = book._bindings(tx, src, "outgoing")
    members = {src["id"]}
    for edge in outgoing:
        if (
            edge["target_kind"] == "object"
            and edge["target_project_id"] == book.pid
            and proof_relation(edge["tips"])
        ):
            target = tx.read("object", project_id=book.pid, id=edge["target_id"])
            if target and target["layer"] != book.notes:
                members.add(target["id"])
    refs = sorted([e["target_id"], e["tips"]] for e in outgoing if proof_edge(e, members, book.pid))
    # First attachment of a claim to the file matching its declared digest establishes the evidence.
    if (
        not refs
        and GROUPS[relation] == "evidence"
        and archive(src["information"]) == sha(dst["information"]["text"])
    ):
        refs = [[dst["id"], relation]]
    if not refs and not archive(src["information"]):
        refs = [[dst["id"], relation]]
    tx.create(RELATIONS, {"id": src["id"], "refs": refs}, project_id=book.pid)


def signal(info):
    return (*source_key(info), archive(info))


class Origins:
    """First observed source and graph, not a Lean receipt. Works on pre-0.5 databases."""

    def __init__(self, book, tx, members, *, after_cursor=0, until_cursor=None):
        self.first = {}
        self.initial = defaultdict(set)
        self.touched = {}
        self.first_op = {}
        self.last_change = {}
        self.adopted_at = {}
        # Imported objects start with the relations in their creation batch.
        # For later adoption, freeze the graph just BEFORE the adoption batch.
        # The original manual pin, if any, takes precedence in Evidence.
        current = defaultdict(set)
        stream = changes(tx.connection, after=after_cursor)
        if until_cursor is not None:
            stream = takewhile(lambda event: event["id"] <= until_cursor, stream)
        for op, events in groupby(stream, key=lambda e: e["operation_id"]):
            batch = list(events)
            for event in batch:
                if event["kind"] != "object" or event["project_id"] != book.pid:
                    continue
                before, after = event["before_data"], event["after_data"]
                original = before or after
                i = original["id"]
                if i not in members:
                    continue
                if i not in self.first:
                    self.first[i] = signal(original["information"])
                    self.first_op[i] = op if not before else None
                if not before or not after:
                    continue
                old_info, new_info = before["information"], after["information"]
                if not old_info.get("sync") and new_info.get("sync") and i not in self.adopted_at:
                    self.initial[i] = current[i].copy()
                    self.adopted_at[i] = event["id"]
                if signal(old_info) != signal(new_info):
                    self.touched[i] = self.last_change[i] = event["id"]
            for event in batch:
                if event["kind"] != "bind":
                    continue
                before, after = event["before_data"], event["after_data"]
                old = before if proof_edge(before, members, book.pid) else None
                new = after if proof_edge(after, members, book.pid) else None
                if old and new and edge_key(old) == edge_key(new):
                    continue
                for edge in (old, new):
                    if not edge:
                        continue
                    i = edge["source_id"]
                    pair = (edge["target_id"], edge["tips"])
                    if edge is new:
                        current[i].add(pair)
                    else:
                        current[i].discard(pair)
                    if self.first_op.get(i) == op:
                        if edge is new:
                            self.initial[i].add(pair)
                        else:
                            self.initial[i].discard(pair)
                    else:
                        self.last_change[i] = event["id"]


def identity(row):
    info = row["information"]
    sync = info.get("sync", {})
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": info["kind"],
        "layer_id": row["layer"],
        "namespace": sync.get("namespace"),
        "stable_id": sync.get("stable_id")
        or info["metadata"].get("stable_id")
        or info["metadata"].get("entry_id")
        or info["metadata"].get("path"),
    }


def routes(start, adj, targets):
    """Deterministic breadth-first paths. Do not recurse through cyclic ordinary links."""
    parent = {start: None}
    queue = [start]
    paths = {}
    for i in queue:
        if i in targets:
            path = []
            node = i
            while node is not None:
                path.append(node)
                node = parent[node][0] if parent[node] else None
            path.reverse()
            paths[i] = {"root_id": i, "nodes": path, "relations": [parent[j][1] for j in path[1:]]}
            if len(paths) == len(targets):
                break
        for j, rel in sorted(adj.get(i, ())):
            if j not in parent:
                parent[j] = (i, rel)
                queue.append(j)
    return paths


class Evidence:
    """One transaction-local graph. Read-only analysis never migrates older databases."""

    @classmethod
    def read(cls, book, tx):
        # Include bind and tool-table changes. Object versions alone miss those updates.
        if tx.writing:
            return cls(book, tx)
        cursor = api.change_cursor(tx.connection)
        cached = getattr(book, "_evidence_cache", None)
        if cached and cached[0] == cursor:
            return cached[1]
        result = cls(book, tx)
        book._evidence_cache = (cursor, result)
        return result

    def __init__(self, book, tx):
        self.rows = {
            r["id"]: r for r in tx.read("object", project_id=book.pid) if r["layer"] != book.notes
        }
        # Keep legacy links in storage, but never count a note as proof evidence.
        self.links = [
            e
            for e in edges(book, tx)
            if not proof_relation(e["tips"])
            or all(
                e[side + "_kind"] != "object" or e[side + "_id"] in self.rows
                for side in ("source", "target")
            )
        ]
        self.refs = defaultdict(list)
        self.forward = defaultdict(set)
        self.reverse = defaultdict(set)
        self.history = defaultdict(list)
        self.own = {}
        self.legacy = {}
        self.cache = {}
        for e in self.links:
            a, b, r = edge_key(e)
            if not proof_edge(e, self.rows, book.pid):
                continue
            self.refs[a].append((a, b, r))
            self.forward[a].add(b)
            self.reverse[b].add(a)
        for rec in sorted(tool_rows(book, tx, REPLAY), key=lambda r: r["id"]):
            self.history[rec["item_id"]].append(
                {"record_id": rec["id"], "item_id": rec["item_id"], **rec["receipt"]}
            )
        self.review_log = defaultdict(list)
        for rec in sorted(tool_rows(book, tx, REVIEW), key=lambda r: r["id"]):
            self.review_log[rec["item_id"]].append({"id": rec["id"], **rec["review"]})
        self.origins = Origins(book, tx, self.rows)
        self.own = {i: source_key(r["information"]) for i, r in self.rows.items()}
        self.adj = {
            i: sorted((target, rel) for _, target, rel in refs) for i, refs in self.refs.items()
        }
        self.direct = defaultdict(list)
        self.source = {}
        self._assessments = {}
        self.restored = set()
        pins = {
            r["id"]: {tuple(v) for v in r["refs"] if v[0] in self.rows and proof_relation(v[1])}
            for r in tool_rows(book, tx, RELATIONS)
        }
        self.changed_refs = {}
        for i, row in self.rows.items():
            info = row["information"]
            expected = archive(info)
            first = self.origins.first.get(i)
            initial = pins.get(i)
            if initial is None and info.get("sync"):
                initial = self.origins.initial.get(i, set())
            outgoing = set(self.adj.get(i, ()))
            self.source[i] = "missing"
            if expected and info["kind"] == "lean":
                self.source[i] = "match" if self.own[i][0] == expected else "changed"
            elif expected:
                matched = any(
                    self.own[j][0] == expected
                    for j, r in outgoing
                    if GROUPS[r] == "evidence" and self.own[j][1] == "lean"
                )
                self.source[i] = "match" if matched else "changed"
            if self.source[i] == "changed":
                self.direct[i].append("archive_mismatch")
            if first:
                if first[:3] != self.own[i]:
                    self.direct[i].append(
                        "content_changed" if first[0] != self.own[i][0] else "context_changed"
                    )
                if first[3] and first[3] != expected:
                    self.direct[i].append("archive_replaced")
                if initial is not None and outgoing != initial:
                    self.changed_refs[i] = {
                        "added": sorted(outgoing - initial),
                        "removed": sorted(initial - outgoing),
                    }
                    self.direct[i].append("relations_changed")
                if (
                    (
                        i in self.origins.touched
                        or (
                            info.get("sync")
                            and self.origins.last_change.get(i, 0)
                            > self.origins.adopted_at.get(i, 0)
                        )
                    )
                    and not self.direct[i]
                    and first == signal(info)
                ):
                    self.restored.add(i)
            elif info.get("unbound_review"):
                self.direct[i].append("missing_baseline")
            if not self.direct[i] and self.source[i] == "match":
                self.legacy[i] = "snapshot"
        self.legacy_direct = {i: reasons.copy() for i, reasons in self.direct.items() if reasons}
        # Replays attest to an exact transitive snapshot, never to a local edit flag.
        for i in self.rows:
            if self.history[i]:
                last = self.history[i][-1]
                snap = self.snapshot(i)
                self.direct[i] = []
                if last["source_sha256"] != snap["source_sha256"]:
                    self.direct[i].append("content_changed")
                if (
                    last["snapshot"] != snap["snapshot"]
                    and last["dependency_sha256"] == snap["dependency_sha256"]
                    and not self.direct[i]
                ):
                    self.direct[i].append("context_changed")
                if last["snapshot"] == snap["snapshot"] and last["result"] == "failed":
                    self.direct[i].append("replay_failed")

    def snapshot(self, i):
        if i not in self.rows:
            raise ValueError("核验目标必须是工作簿内的正文或源码对象")
        if i not in self.cache:
            affected = closure(i, self.forward)
            dep = digest(
                {
                    "sources": [(j, self.own[j]) for j in sorted(affected - {i})],
                    "links": sorted(edge for j in affected for edge in self.refs[j]),
                    "upstream_reports": [
                        (
                            j,
                            self.history[j][-1]["result"],
                            self.history[j][-1]["toolchain"],
                            self.history[j][-1]["report_sha256"],
                        )
                        for j in sorted(affected - {i})
                        if self.history[j]
                    ],
                }
            )
            self.cache[i] = {
                "source_sha256": self.own[i][0],
                "dependency_sha256": dep,
                "snapshot": digest([i, self.own[i], dep]),
                "dependency_count": len(affected) - 1,
            }
        return self.cache[i]

    def assess(self, i):
        if i in self._assessments:
            return self._assessments[i]
        snap = self.snapshot(i)
        latest = self.history[i][-1] if self.history[i] else None
        linked = closure(i, self.forward) - {i}
        roots = {j for j in linked | {i} if self.direct[j]}
        if not latest:
            roots.update(j for j in linked if self.legacy_direct.get(j))
        missing = []
        for j in sorted(linked):
            if self.history[j]:
                receipt = self.history[j][-1]
                if receipt["snapshot"] != self.snapshot(j)["snapshot"] and not any(
                    self.direct[k] for k in closure(j, self.forward)
                ):
                    roots.add(j)
            elif self.source[j] == "missing":
                missing.append(j)
        if latest:
            same = latest["snapshot"] == snap["snapshot"]
            dep_changed = latest["dependency_sha256"] != snap["dependency_sha256"]
            state = latest["result"] if same else "stale"
            if same:
                roots = {i} if state == "failed" else set()
            elif not roots:
                roots = {i}
            replay = state
        else:
            replay = "missing"
            dep_changed = bool(roots - {i}) or "relations_changed" in self.direct[i]
            state = "stale" if roots else self.legacy.get(i, "unverified")
            if state == "snapshot" and missing:
                state = "incomplete"
        src = self.source[i]
        if latest and self.own[i][1] == "lean":
            src = "match" if latest["source_sha256"] == snap["source_sha256"] else "changed"
        elif "content_changed" in self.direct[i] and src == "missing":
            src = "changed"
        dep = (
            "changed"
            if dep_changed
            else "none"
            if not linked
            else "incomplete"
            if missing and not latest
            else "match"
        )
        decision = self.review_log[i][-1] if self.review_log[i] else None
        current = (
            decision
            and decision["snapshot"] == snap["snapshot"]
            and decision.get("receipt_id") == (latest["record_id"] if latest else None)
            and decision.get("basis") == self.review_basis(i)
        )
        manual = (
            decision["decision"]
            if current
            else ("pending" if state in {"stale", "failed", "incomplete"} or decision else "none")
        )
        result = {
            "status": state,
            "source_status": src,
            "dependency_status": dep,
            "replay_status": replay,
            "manual_status": manual,
            "missing_dependencies": missing,
            "restored": i in self.restored and not roots,
            "restored_upstream": sorted(linked & self.restored) if not roots else [],
            "root_ids": sorted(roots),
        }
        self._assessments[i] = result
        return result

    def review_basis(self, i):
        return digest(
            [(j, archive(self.rows[j]["information"])) for j in sorted(closure(i, self.forward))]
        )

    def state(self, i):
        return self.assess(i)["status"] if i in self.rows else "unverified"

    def attach(self, view):
        i = view["id"]
        if i in self.rows:
            view["verification"] = self.state(i)
            view["review"] = self.assess(i)["manual_status"]
            tags = current_tags(self.rows[i]["information"], view["verification"])
            if tags != view["tags"]:
                view["original_tags"] = view["tags"]
                view["tags"] = tags
            if view["verification"] in {"failed", "stale"} and "metadata" in view:
                obsolete = {
                    k: v
                    for k, v in view["metadata"].items()
                    if k in {"audit", "verified", "verification", "report_sha256"}
                }
                if obsolete:
                    view["archived_metadata"] = obsolete
                    view["metadata"] = {
                        k: v for k, v in view["metadata"].items() if k not in obsolete
                    }
        return view

    def describe(self, i, toolchain=None, report_sha256=None):
        snap = self.snapshot(i)
        history = self.history[i]
        latest = history[-1] if history else None
        data = dict(self.assess(i))
        reasons = list(self.direct[i])
        if latest:
            for k in ("source_sha256", "dependency_sha256", "snapshot"):
                if latest[k] != snap[k]:
                    reasons.append(k)
            if toolchain is not None and latest["toolchain"] != toolchain:
                reasons.append("toolchain")
            if report_sha256 is not None and latest["report_sha256"] != report_sha256.lower():
                reasons.append("report_sha256")
            if "toolchain" in reasons or "report_sha256" in reasons:
                data.update(status="stale", replay_status="stale", manual_status="pending")
        if data["dependency_status"] == "incomplete":
            reasons.append("missing_dependencies")
        if set(data["root_ids"]) - {i}:
            reasons.append("upstream_changed")
        if data["restored"]:
            reasons.append("restored")
        paths = routes(i, self.adj, set(data["root_ids"])) if data["root_ids"] else {}
        for j, path in paths.items():
            path["reasons"] = self.direct[j] or self.legacy_direct.get(j) or ["dependency_sha256"]
            path["labels"] = [self.rows[n]["name"] for n in path["nodes"]]
        return {
            "item_id": i,
            **identity(self.rows[i]),
            **data,
            **snap,
            "archived_sha256": archive(self.rows[i]["information"]),
            "review_basis": self.review_basis(i),
            "review_token": digest(
                [
                    snap["snapshot"],
                    self.review_basis(i),
                    latest["record_id"] if latest else None,
                    self.review_log[i][-1]["id"] if self.review_log[i] else None,
                ]
            ),
            "relation_changes": self.changed_refs.get(i, {"added": [], "removed": []}),
            "archive_matches": self.own[i][0] == archive(self.rows[i]["information"])
            if archive(self.rows[i]["information"])
            and self.rows[i]["information"]["kind"] == "lean"
            else None,
            "review_history": list(reversed(self.review_log[i])),
            "paths": list(paths.values()),
            "reasons": reasons,
            "dependencies": sorted(self.forward[i]),
            "downstream": sorted(closure(i, self.reverse) - {i}),
            "latest": latest,
            "history": list(reversed(history)),
        }


class Research:
    def __init__(self, book):
        self.book = book

    def verification_status(
        self, item_id: int, toolchain: str | None = None, report_sha256: str | None = None
    ) -> dict[str, Any]:
        """读源码、依赖、Lean 重放和人工复核状态，返回缺失依据、恢复原因、最短影响路径及历史。snapshot 字段是版本标识，status=snapshot 只表示指纹匹配。"""
        with self.book._session() as tx:
            return Evidence.read(self.book, tx).describe(item_id, toolchain, report_sha256)

    def record_verification(
        self,
        item_id: int,
        expected_snapshot: str,
        toolchain: str,
        report_ref: str,
        report_sha256: str,
        result: Literal["passed", "failed"],
    ) -> dict[str, Any]:
        """仅登记外部重放真实结果，不运行 Lean。重放前用 verification_status 取 snapshot，重放后提交报告位置、SHA-256、工具链和结果。"""
        if (
            not toolchain.strip()
            or not report_ref.strip()
            or not re.fullmatch("[0-9a-fA-F]{64}", report_sha256)
        ):
            raise ValueError("请提供工具链、报告位置和 64 位十六进制报告摘要")
        if result not in ("passed", "failed"):
            raise ValueError("结果必须为 passed 或 failed")
        setup(self.book, REPLAY)
        with self.book._session(write=True) as tx:
            snap = Evidence(self.book, tx).snapshot(item_id)
            if expected_snapshot != snap["snapshot"]:
                raise ValueError("重放期间源码或依赖已变化，请重新核验")
            receipt = {
                **snap,
                "toolchain": toolchain.strip(),
                "report_ref": report_ref.strip(),
                "report_sha256": report_sha256.lower(),
                "result": result,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
            row = tx.create(
                REPLAY, {"item_id": item_id, "receipt": receipt}, project_id=self.book.pid
            )
            return {"record_id": row["id"], "item_id": item_id, **receipt}

    def research_report(
        self, layer_id: int | None = None, recursive: bool = True
    ) -> dict[str, Any]:
        """统计范围内正文与 Lean 模块、证据状态和待办。按 link_id 去重，内部联系和跨范围联系分开统计。含对象编号与核验入口。"""
        with self.book._session() as tx:
            graph = Evidence.read(self.book, tx)
            if layer_id is None:
                scope = {r["id"] for r in tx.read("layer", project_id=self.book.pid)} - {
                    self.book.notes
                }
            else:
                self.book._get(tx, layer_id, "layer")
                scope = {layer_id}
                if recursive:
                    parents = defaultdict(set)
                    for layer in tx.read("layer", project_id=self.book.pid):
                        parents[layer["father"]].add(layer["id"])
                    scope = closure(layer_id, parents)
            objs = {i for i, r in graph.rows.items() if r["layer"] in scope}
            inside = scope | objs
            totals = Counter()
            relations = Counter()
            external = Counter()
            entrances = defaultdict(list)
            counted = set()
            for edge in graph.links:
                a, b, r = edge_key(edge)
                if edge["id"] in counted or not ({a, b} & inside):
                    continue
                counted.add(edge["id"])
                if a in inside and b in inside:
                    relations[r] += 1
                    totals[GROUPS.get(r, "other")] += 1
                else:
                    external[r] += 1
                if a in objs and GROUPS.get(r) == "evidence":
                    entrances[a].append(b)
            states = defaultdict(list)
            for i in sorted(objs):
                states[graph.state(i)].append(i)
            notes = tx.read("object", project_id=self.book.pid, filters={"layer": self.book.notes})
            targets = {
                e["source_id"]: e["target_id"]
                for e in tx.read(
                    "bind", filters={"source_project_id": self.book.pid, "tips": "annotates"}
                )
            }

            def belongs(n):
                seen = set()
                while n in targets and n not in seen:
                    seen.add(n)
                    n = targets[n]
                return n in inside

            return {
                "layer_count": len(scope),
                "object_count": len(objs),
                "names": {str(i): graph.rows[i]["name"] for i in sorted(objs)},
                "by_kind": dict(Counter(graph.rows[i]["information"]["kind"] for i in objs)),
                "manual_states": dict(Counter(graph.assess(i)["manual_status"] for i in objs)),
                "states": {k: len(v) for k, v in states.items()},
                "state_ids": dict(states),
                "internal_links": sum(relations.values()),
                "by_group": dict(totals),
                "by_relation": dict(relations),
                "cross_scope": dict(external),
                "evidence_targets": {str(i): v for i, v in entrances.items()},
                "open_notes": sum(
                    not n["information"]["resolved"] and belongs(n["id"]) for n in notes
                ),
                "cursor": api.change_cursor(tx.connection),
            }
