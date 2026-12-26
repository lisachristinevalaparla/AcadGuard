"""Gate 2: Directed NetworkX supersession graph pruner and override circular injector."""

import json
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from app.config import settings
from app.ingest import get_chroma_collection


class SupersessionGraphPruner:
    """Loads supersession_map.json into a NetworkX DiGraph and prunes superseded clauses."""

    def __init__(self) -> None:
        self.graph: nx.DiGraph = nx.DiGraph()
        self.raw_data: Dict[str, Any] = {"nodes": {}, "edges": []}
        self.version: int = 0
        self.reload()

    def reload(self) -> None:
        """Reload supersession_map.json from disk into the NetworkX DiGraph."""
        self.version += 1
        if not settings.SUPERSESSION_MAP_PATH.exists():
            self.raw_data = {"nodes": {}, "edges": []}
            self.graph = nx.DiGraph()
            return

        with settings.SUPERSESSION_MAP_PATH.open("r", encoding="utf-8") as fh:
            self.raw_data = json.load(fh)

        graph = nx.DiGraph()
        for node_id, attrs in self.raw_data.get("nodes", {}).items():
            graph.add_node(node_id, **attrs)

        for edge in self.raw_data.get("edges", []):
            graph.add_edge(
                edge["source"],
                edge["target"],
                relation=edge.get("relation", "SUPERSEDES"),
                reason=edge.get("reason", ""),
                effective_date=edge.get("effective_date", ""),
            )

        if settings.ENABLE_SYNTHETIC_DEMO:
            demo_circ = {
                "id": "DEMO_CIRC_2026_ATT",
                "title": "[DEMO] R23 Attendance Condonation Override Circular",
                "regulation": "R23",
                "type": "circular",
                "effective_date": "2026-01-15",
                "status": "active",
                "synthetic": True,
            }
            demo_target = {
                "id": "R23_SEC_17",
                "title": "R23 Sec 17: Attendance Requirements",
                "regulation": "R23",
                "type": "regulation",
                "effective_date": "",
                "status": "superseded",
                "synthetic": True,
            }
            graph.add_node("DEMO_CIRC_2026_ATT", **demo_circ)
            if "R23_SEC_17" not in graph:
                graph.add_node("R23_SEC_17", **demo_target)
            else:
                graph.nodes["R23_SEC_17"]["status"] = "superseded"
            graph.add_edge(
                "DEMO_CIRC_2026_ATT",
                "R23_SEC_17",
                relation="SUPERSEDES",
                reason="DEMO controlled experiment: synthetic circular overriding R23_SEC_17.",
                effective_date="2026-01-15",
                synthetic=True,
            )

        self.graph = graph

    def add_supersession(
        self,
        source_clause_id: str,
        target_clause_id: str,
        regulation: str,
        source_title: str,
        reason: str,
        effective_date: str,
    ) -> None:
        """Persist a new SUPERSEDES edge to supersession_map.json and reload the graph."""
        reg_upper = regulation.strip().upper()
        nodes = self.raw_data.setdefault("nodes", {})
        edges = self.raw_data.setdefault("edges", [])

        nodes[source_clause_id] = {
            "id": source_clause_id,
            "title": source_title or source_clause_id,
            "regulation": reg_upper,
            "type": "circular",
            "effective_date": effective_date,
            "status": "active",
        }
        if target_clause_id in nodes:
            nodes[target_clause_id]["status"] = "superseded"
        else:
            nodes[target_clause_id] = {
                "id": target_clause_id,
                "title": target_clause_id,
                "regulation": reg_upper,
                "type": "regulation",
                "effective_date": "",
                "status": "superseded",
            }

        already_exists = any(
            e["source"] == source_clause_id and e["target"] == target_clause_id
            for e in edges
        )
        if not already_exists:
            edges.append(
                {
                    "source": source_clause_id,
                    "target": target_clause_id,
                    "relation": "SUPERSEDES",
                    "reason": reason,
                    "effective_date": effective_date,
                }
            )

        with settings.SUPERSESSION_MAP_PATH.open("w", encoding="utf-8") as fh:
            json.dump(self.raw_data, fh, indent=2)
        self.reload()

    def is_superseded(self, node_id: str) -> bool:
        """Return True if node_id has at least one incoming SUPERSEDES edge."""
        if not node_id or node_id not in self.graph:
            return False
        return any(
            data.get("relation", "SUPERSEDES") == "SUPERSEDES"
            for _, _, data in self.graph.in_edges(node_id, data=True)
        )

    def get_overriding_circulars(
        self, node_id: str, regulation: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Return active overriding circular metadata for a superseded node_id.

        Only treats circulars as active if node['status'] == 'active' and, when
        regulation is provided, node['regulation'] matches.
        """
        if not node_id or node_id not in self.graph:
            return []

        reg_upper = regulation.strip().upper() if regulation else None
        overrides: List[Dict[str, Any]] = []
        visited: Set[str] = {node_id}
        stack: List[Tuple[str, str]] = []

        for src, _, data in self.graph.in_edges(node_id, data=True):
            if data.get("relation", "SUPERSEDES") == "SUPERSEDES":
                stack.append((src, data.get("reason", "")))

        while stack:
            current, edge_reason = stack.pop()
            if current in visited:
                continue
            visited.add(current)

            further_in = [
                (s, d.get("reason", ""))
                for s, _, d in self.graph.in_edges(current, data=True)
                if d.get("relation", "SUPERSEDES") == "SUPERSEDES"
            ]
            if further_in:
                for s, r in further_in:
                    stack.append((s, r or edge_reason))
                continue

            node_attrs = self.graph.nodes[current]
            if node_attrs.get("status") != "active":
                continue
            if reg_upper and node_attrs.get("regulation", "").upper() != reg_upper:
                continue

            overrides.append(
                {
                    "id": current,
                    "title": node_attrs.get("title", current),
                    "regulation": node_attrs.get("regulation", reg_upper or ""),
                    "type": node_attrs.get("type", "circular"),
                    "effective_date": node_attrs.get("effective_date", ""),
                    "status": node_attrs.get("status", "active"),
                    "reason": edge_reason,
                }
            )

        return overrides

    def prune_chunks(
        self,
        chunks: List[Dict[str, Any]],
        regulation: str,
        collection: Any = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Remove superseded clauses and pull in active overriding circulars.

        Returns (kept_chunks, pruned_records, injected_circulars).
        """
        reg_upper = regulation.strip().upper()
        target_collection = collection or get_chroma_collection()

        kept_chunks: List[Dict[str, Any]] = []
        pruned_records: List[Dict[str, Any]] = []
        injected_circulars: List[Dict[str, Any]] = []

        present_section_ids: Set[str] = set()
        seen_pruned_ids: Set[str] = set()
        overrides_to_fetch: Dict[str, Dict[str, Any]] = {}

        for chunk in chunks:
            meta = chunk.get("metadata", {})
            section_id = meta.get("section_id") or meta.get("clause_id") or ""
            active_overrides = (
                self.get_overriding_circulars(section_id, reg_upper)
                if self.is_superseded(section_id)
                else []
            )
            if active_overrides:
                if section_id not in seen_pruned_ids:
                    seen_pruned_ids.add(section_id)
                    pruned_records.append(
                        {
                            "section_id": section_id,
                            "doc_id": meta.get("doc_id", ""),
                            "title": meta.get("title", section_id),
                            "replaced_by": [ov["id"] for ov in active_overrides],
                            "reasons": [
                                ov["reason"]
                                for ov in active_overrides
                                if ov.get("reason")
                            ],
                        }
                    )
                for ov in active_overrides:
                    overrides_to_fetch.setdefault(ov["id"], ov)
            else:
                kept_chunks.append(chunk)
                if section_id:
                    present_section_ids.add(section_id)

        for ov_id in overrides_to_fetch:
            if ov_id in present_section_ids:
                continue
            fetched = target_collection.get(
                where={
                    "$and": [
                        {"regulation": {"$eq": reg_upper}},
                        {"section_id": {"$eq": ov_id}},
                        {"status": {"$eq": "active"}},
                    ]
                }
            )
            docs = fetched.get("documents") or []
            metas = fetched.get("metadatas") or []
            for doc_text, meta in zip(docs, metas):
                injected_circulars.append(
                    {
                        "id": f"injected_{ov_id}",
                        "text": doc_text,
                        "metadata": meta,
                        "score": 0.99,
                    }
                )
                present_section_ids.add(ov_id)
            if (
                not docs
                and settings.ENABLE_SYNTHETIC_DEMO
                and ov_id == "DEMO_CIRC_2026_ATT"
            ):
                injected_circulars.append(
                    {
                        "id": "injected_DEMO_CIRC_2026_ATT",
                        "text": (
                            "[DEMO SYNTHETIC CIRCULAR - NOT OFFICIAL] Temporary R23 attendance "
                            "condonation override: students with 60%-75% attendance on verified "
                            "medical grounds may apply for condonation."
                        ),
                        "metadata": {
                            "regulation": reg_upper,
                            "doc_id": "DEMO_CIRC_2026_ATT",
                            "section_id": "DEMO_CIRC_2026_ATT",
                            "title": "[DEMO] R23 Attendance Condonation Override Circular",
                            "page": 1,
                            "status": "active",
                            "synthetic": True,
                        },
                        "score": 0.99,
                    }
                )
                present_section_ids.add(ov_id)

        return kept_chunks, pruned_records, injected_circulars


graph_pruner = SupersessionGraphPruner()


def reload_graph() -> None:
    """Reload the singleton supersession graph from supersession_map.json."""
    graph_pruner.reload()


def build_audit_log(
    pruned_records: List[Dict[str, Any]],
    injected_circulars: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build structured Gate 2 audit payload from pruning and injection outputs."""
    blocked = [rec["section_id"] for rec in pruned_records]
    injected = [
        ch.get("metadata", {}).get("section_id", "") for ch in injected_circulars
    ]
    reasons = [r for rec in pruned_records for r in rec.get("reasons", [])]
    return {
        "status": "PRUNED_AND_INJECTED" if blocked else "NO_SUPERSESSIONS",
        "blocked_clauses": blocked,
        "injected_circulars": injected,
        "reason": reasons,
    }
