"""Part 6 — GraphRAG: answer by walking the knowledge graph, not by ranking chunks.

    seeds     entities/symbols named in the question  +  pages BM25 likes best
    expand    breadth-first walk up to `hops`, skipping structural edges and hub nodes
    textualize  typed facts  "head -[REL]-> tail  (source; evidence)"  + best chunk per reached page

Global/community summaries (Edge et al., 2024) are a stretch goal; this is the *local* variant.

    python -m kb.graph_rag "Can I use the 3D view together with map mode?"
    python -m kb.graph_rag --related "map mode"
"""
from __future__ import annotations

import argparse
import re
from collections import Counter, deque
from functools import lru_cache
from itertools import chain

from . import llm
from .flat_rag import generate
from .graph_build import canon, load
from .retriever import get_retriever, tokenize

SKIP_RELATIONS = {"IN_SECTION", "NEXT", "MEMBER_OF"}   # structural: they connect everything to everything
HUB_DEGREE = 40                                        # do not expand *through* nodes busier than this
MAX_FACTS = 40
MAX_PAGES = 6


@lru_cache(maxsize=1)
def graph():
    return load()


def _label(g, n: str) -> str:
    return g.nodes[n].get("label", n)


# --------------------------------------------------------------------------- seeds
def seeds(question: str, g=None, k_pages: int = 3) -> list[str]:
    """Return seed node ids for the question, most specific first, no duplicates:
      1. every Symbol / Entity node whose canonical label occurs in the question
         (match whole words; for single-word labels require length >= 4 to avoid noise),
      2. the pages of the top-`k_pages` BM25 chunks for the question ("page:<slug>").
    """
    g = g or graph()
    q = canon(question)
    labels: list[tuple[str, str]] = []

    for node_id, d in g.nodes(data=True):
        if d.get("type") in {"Page", "Section", "Object"}:
            continue
        c_label = canon(d.get("label", ""))
        if c_label:
            labels.append((c_label, node_id))

    # Nhãn dài trước để "map mode" khớp trước "map"
    labels.sort(key=lambda x: len(x[0]), reverse=True)

    result: list[str] = []
    seen: set[str] = set()

    for label, node_id in labels:
        if " " not in label and len(label) < 4:
            continue
        if re.search(r"\b" + re.escape(label) + r"\b", q):
            if node_id not in seen:
                result.append(node_id)
                seen.add(node_id)

    for chunk in get_retriever().search(question, k_pages):
        p_node = f"page:{chunk.get('slug', '')}"
        if p_node in g and p_node not in seen:
            result.append(p_node)
            seen.add(p_node)

    return result


# --------------------------------------------------------------------------- expand
def expand(g, start: list[str], hops: int = 2) -> tuple[set[str], list[tuple]]:
    """Breadth-first walk from the seeds over edges in BOTH directions (g.out_edges and
    g.in_edges), up to `hops` steps. Ignore edges whose relation is in SKIP_RELATIONS.
    A node with total degree > HUB_DEGREE may be reached but is not expanded further
    (seeds are always expanded). Returns (visited nodes, list of traversed edges as
    (u, v, data) tuples, each edge once)."""
    start_set = set(start)
    visited = set(n for n in start if n in g)
    seen_edges: set[tuple] = set()
    out: list[tuple] = []

    queue = deque((n, 0) for n in start if n in g)
    while queue:
        n, depth = queue.popleft()
        if depth >= hops:
            continue
        # Hub cut-off: reached but not expanded (seeds are always expanded)
        if n not in start_set and g.degree(n) > HUB_DEGREE:
            continue

        for u, v, k, d in chain(g.out_edges(n, keys=True, data=True), g.in_edges(n, keys=True, data=True)):
            if d.get("relation") in SKIP_RELATIONS:
                continue
            if (u, v, k) not in seen_edges:
                seen_edges.add((u, v, k))
                out.append((u, v, d))
            nb = v if u == n else u
            if nb not in visited:
                visited.add(nb)
                queue.append((nb, depth + 1))

    return visited, out


# --------------------------------------------------------------------------- textualize
def _edge_score(d: dict, question_tokens: set[str], g, u, v) -> float:
    """Prefer semantic (llm) edges and edges whose endpoints share words with the question."""
    words = set(tokenize(_label(g, u) + " " + _label(g, v)))
    return {"llm": 3.0, "derived": 1.0}.get(d.get("layer"), 0.5) + len(words & question_tokens)


def textualize(g, question: str, nodes: set[str], edges: list[tuple]) -> tuple[str, list[str]]:
    """Turn the subgraph into LLM context. Returns (context text, page slugs used).

    * Facts: keep llm-layer and RELATED/LINKS_TO/MENTIONS edges, rank them with _edge_score,
      keep the top MAX_FACTS, one line each:
          Chart.layout -[REQUIRES]-> chart.load   [graph-nexus-api-chart-layout] "evidence..."
      (llm edges carry an evidence quote; other edges just the source slug).
    * Passages: for the reached pages (page:<slug> nodes), rank them by how many kept facts
      cite them, keep MAX_PAGES, and add the best BM25 chunk *from that page* for the question.
      Format passages as "[slug] text" so generate() can cite them.
    """
    qtok = set(tokenize(question))
    scored_facts = []
    for u, v, d in edges:
        if d.get("layer") == "llm" or d.get("relation") in {"RELATED", "LINKS_TO", "MENTIONS"}:
            scored_facts.append((_edge_score(d, qtok, g, u, v), u, v, d))

    scored_facts.sort(key=lambda x: x[0], reverse=True)
    top_facts = scored_facts[:MAX_FACTS]

    fact_lines: list[str] = []
    page_counts: Counter = Counter()

    for _, u, v, d in top_facts:
        rel = d.get("relation", "")
        src = d.get("source", "")
        ev = d.get("evidence", "")
        line = f"{_label(g, u)} -[{rel}]-> {_label(g, v)}   [{src}]"
        if ev:
            line += f' "{ev}"'
        fact_lines.append(line)

        if src and f"page:{src}" in g:
            page_counts[src] += 1

    top_slugs = [slug for slug, _ in page_counts.most_common(MAX_PAGES)]

    best_chunk_by_slug: dict[str, str] = {}
    for ch in get_retriever().search(question, 50):
        s = ch.get("slug", "")
        if s and s not in best_chunk_by_slug:
            best_chunk_by_slug[s] = ch.get("text", "")

    passages = [f"[{slug}] {best_chunk_by_slug[slug]}" for slug in top_slugs if slug in best_chunk_by_slug]

    context_parts = []
    if fact_lines:
        context_parts.append("\n".join(fact_lines))
    if passages:
        context_parts.append("\n\n".join(passages))

    return "\n\n".join(context_parts), top_slugs


# --------------------------------------------------------------------------- answer
def answer(question: str, hops: int = 2, hybrid: bool = False) -> dict:
    """GraphRAG answer. hybrid=True also appends the flat-RAG top-4 chunks (graph + text)."""
    g = graph()
    start = seeds(question, g)
    nodes, edges = expand(g, start, hops)
    context, pages = textualize(g, question, nodes, edges)
    if hybrid:
        extra = [c for c in get_retriever().search(question, 4) if c["slug"] not in pages]
        context += "\n\n" + "\n\n".join(f"[{c['slug']}] {c['text']}" for c in extra)
        pages += list(dict.fromkeys(c["slug"] for c in extra))
    return {"answer": generate(question, context), "pages": pages, "seeds": start[:10],
            "subgraph": {"nodes": len(nodes), "edges": len(edges)},
            "context_tokens": llm.approx_tokens(context)}


def related(entity: str, g=None) -> list[str]:
    """Every semantic (llm-layer) edge touching an entity, for exploration in class."""
    g = g or graph()
    key = canon(entity)
    nodes = [n for n, d in g.nodes(data=True) if canon(d.get("label", "")) == key]
    out = []
    for n in nodes:
        for u, v, d in list(g.out_edges(n, data=True)) + list(g.in_edges(n, data=True)):
            if d.get("layer") == "llm":
                out.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}  [{d['source']}]")
    return sorted(set(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--related")
    ap.add_argument("--hybrid", action="store_true")
    args = ap.parse_args()
    if args.related:
        print("\n".join(related(args.related)) or "(no semantic edges: did you build with the LLM layer?)")
    else:
        q = " ".join(args.question) or "Can I use the 3D view together with map mode?"
        out = answer(q, hybrid=args.hybrid)
        print(out["answer"], "\n\npages:", ", ".join(out["pages"]))
        print("seeds:", out["seeds"], "| subgraph:", out["subgraph"])
