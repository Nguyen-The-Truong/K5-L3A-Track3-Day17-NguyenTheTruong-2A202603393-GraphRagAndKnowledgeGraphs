"""Part 2a — Chunking.

Two strategies so you can *measure* the difference in the benchmark:

  fixed    - sliding window of N characters (the naive baseline, provided)
  heading  - one chunk per markdown section, prefixed with a breadcrumb
             "Page title > H2 > H3" so a chunk still makes sense out of context (you write it)

Every chunk is a dict:
    {"id": "graph-nexus-features-pdf-export#3", "slug": ..., "title": ..., "section": ...,
     "breadcrumb": "PDF Export > Dependencies", "text": "PDF Export > Dependencies\n\nNone. ..."}
"""
from __future__ import annotations

import re

from .crawl import load_pages

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE = re.compile(r"^\s*(```+|~~~+)")


def fixed_chunks(page: dict, size: int = 1200, overlap: int = 200) -> list[dict]:
    """Naive baseline: cut the page body every `size` characters with `overlap`."""
    body = page["markdown"]
    out, start, i = [], 0, 0
    while start < len(body):
        text = body[start:start + size]
        out.append(_chunk(page, i, page["title"], text))
        i += 1
        start += size - overlap
    return out


def heading_chunks(page: dict, max_chars: int = 2000) -> list[dict]:
    """One chunk per section, text prefixed with its breadcrumb.

    Rules:
      * A heading line (`## Foo`) starts a new section. Lines inside ``` code fences are
        never headings (code comments often start with '#').
      * The breadcrumb is the page title followed by the *current* H2/H3/... path, e.g.
        "Combos > Arrangements > Lens". The H1 is the page title, do not repeat it.
      * Skip sections whose body (without the breadcrumb) is empty.
      * If a section is longer than `max_chars`, split it on blank lines into pieces of at
        most ~max_chars, each piece keeping the same breadcrumb.
      * Chunk text = breadcrumb + "\\n\\n" + body. Use _chunk() to build the dict.
    """
    title = page["title"].strip()
    markdown = page["markdown"]

    chunks: list[dict] = []
    stack: list[tuple[int, str]] = []
    buf: list[str] = []
    fence_marker: str | None = None
    seen_h1 = False

    def flush():
        nonlocal buf
        body = "\n".join(buf).strip()
        buf = []
        if not body:
            return
        # Bỏ qua phần rác trước H1 nếu chỉ gồm các dòng '-' hoặc khoảng trắng
        if not seen_h1 and all(line.strip() in ("", "-") for line in body.splitlines()):
            return

        parts = [title] + [item[1] for item in stack]
        breadcrumb = " > ".join(parts)

        # Trừ độ dài breadcrumb + "\n\n" để tổng độ dài chunk nằm gọn trong max_chars
        body_limit = max(200, max_chars - len(breadcrumb) - 2)
        for piece in _split_long_body(body, body_limit):
            text = f"{breadcrumb}\n\n{piece}"
            chunks.append(_chunk(page, len(chunks), breadcrumb, text))

    for line in markdown.splitlines():
        m_fence = _FENCE.match(line)
        if m_fence:
            marker_char = m_fence.group(1)[0]
            marker_len = len(m_fence.group(1))
            if fence_marker is None:
                fence_marker = marker_char * marker_len
            elif line.lstrip().startswith(fence_marker):
                fence_marker = None
            buf.append(line)
            continue

        if fence_marker is None:
            m_head = _HEADING.match(line)
            if m_head:
                level = len(m_head.group(1))
                heading_text = m_head.group(2).strip()

                if level == 1:
                    flush()
                    seen_h1 = True
                    continue

                flush()
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, heading_text))
                continue

        buf.append(line)

    flush()
    return chunks


def _split_long_body(body: str, limit: int) -> list[str]:
    """Tách body vượt quá limit theo dòng trống, giữ nguyên vẹn các khối code fence."""
    if len(body) <= limit:
        return [body]

    blocks: list[str] = []
    cur_lines: list[str] = []
    fence_marker: str | None = None

    for line in body.splitlines():
        m_fence = _FENCE.match(line)
        if m_fence:
            marker = m_fence.group(1)[0] * len(m_fence.group(1))
            if fence_marker is None:
                fence_marker = marker
            elif line.lstrip().startswith(fence_marker):
                fence_marker = None
            cur_lines.append(line)
            continue

        # Chỉ tách block ở dòng trống khi KHÔNG nằm trong code fence
        if fence_marker is None and not line.strip():
            if cur_lines:
                blocks.append("\n".join(cur_lines).strip())
                cur_lines = []
        else:
            cur_lines.append(line)

    if cur_lines:
        blocks.append("\n".join(cur_lines).strip())

    pieces: list[str] = []
    cur: list[str] = []
    cur_len = 0

    for blk in blocks:
        if not blk:
            continue
        added = len(blk) if not cur else len(blk) + 2
        if cur and cur_len + added > limit:
            pieces.append("\n\n".join(cur))
            cur = [blk]
            cur_len = len(blk)
        else:
            cur.append(blk)
            cur_len += added

    if cur:
        pieces.append("\n\n".join(cur))
    return pieces or [body]


def _chunk(page: dict, i: int, breadcrumb: str, text: str) -> dict:
    return {"id": f"{page['slug']}#{i}", "slug": page["slug"], "title": page["title"],
            "section": page.get("section", ""), "breadcrumb": breadcrumb, "text": text}


def build_chunks(strategy: str = "heading", pages: list[dict] | None = None) -> list[dict]:
    pages = pages if pages is not None else load_pages()
    fn = heading_chunks if strategy == "heading" else fixed_chunks
    return [c for p in pages for c in fn(p)]


if __name__ == "__main__":
    for strategy in ("fixed", "heading"):
        chunks = build_chunks(strategy)
        sizes = sorted(len(c["text"]) for c in chunks)
        print(f"{strategy:8s} {len(chunks):5d} chunks, median {sizes[len(sizes) // 2]} chars, max {sizes[-1]}")
    sample = [c for c in build_chunks("heading") if c["slug"].endswith("pdf-export")][:3]
    for c in sample:
        print("\n---", c["id"], "|", c["breadcrumb"], "\n", c["text"][:300])
