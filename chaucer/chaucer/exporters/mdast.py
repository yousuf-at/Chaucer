"""Tiny Markdown → block/inline tree used by the Word and Payload exporters."""
from __future__ import annotations

from markdown_it import MarkdownIt

_md = MarkdownIt("commonmark").enable("table").enable("strikethrough")


def _inlines(children) -> list[dict]:
    out, bold, italic, strike, link = [], 0, 0, 0, None
    for t in children or []:
        if t.type == "text":
            if t.content:
                out.append({"t": "text", "text": t.content, "bold": bold > 0, "italic": italic > 0,
                            "strike": strike > 0, "code": False, "link": link})
        elif t.type == "code_inline":
            out.append({"t": "text", "text": t.content, "bold": False, "italic": False, "strike": False,
                        "code": True, "link": link})
        elif t.type in ("softbreak", "hardbreak"):
            out.append({"t": "text", "text": " " if t.type == "softbreak" else "\n", "bold": False,
                        "italic": False, "strike": False, "code": False, "link": link})
        elif t.type == "strong_open":
            bold += 1
        elif t.type == "strong_close":
            bold -= 1
        elif t.type == "em_open":
            italic += 1
        elif t.type == "em_close":
            italic -= 1
        elif t.type == "s_open":
            strike += 1
        elif t.type == "s_close":
            strike -= 1
        elif t.type == "link_open":
            link = t.attrGet("href")
        elif t.type == "link_close":
            link = None
        elif t.type == "image":
            out.append({"t": "image", "src": t.attrGet("src"), "alt": t.content or ""})
        elif t.type == "html_inline":
            continue
    return out


def parse(md: str) -> list[dict]:
    tokens = _md.parse(md)
    pos = 0

    def block_list(stop: str | None) -> list[dict]:
        nonlocal pos
        blocks = []
        while pos < len(tokens):
            t = tokens[pos]
            if stop and t.type == stop:
                pos += 1
                return blocks
            if t.type == "heading_open":
                inl = _inlines(tokens[pos + 1].children)
                blocks.append({"type": "heading", "level": int(t.tag[1]), "inlines": inl})
                pos += 3
            elif t.type == "paragraph_open":
                inl = _inlines(tokens[pos + 1].children)
                imgs = [i for i in inl if i["t"] == "image"]
                texty = [i for i in inl if i["t"] == "text" and i["text"].strip()]
                if imgs and not texty:
                    for i in imgs:
                        blocks.append({"type": "image", "src": i["src"], "alt": i["alt"]})
                else:
                    blocks.append({"type": "paragraph", "inlines": [i for i in inl if i["t"] == "text"]})
                    blocks += [{"type": "image", "src": i["src"], "alt": i["alt"]} for i in imgs]
                pos += 3
            elif t.type in ("bullet_list_open", "ordered_list_open"):
                ordered = t.type == "ordered_list_open"
                start = int(t.attrGet("start") or 1)
                close = t.type.replace("_open", "_close")
                pos += 1
                items = []
                while tokens[pos].type != close:
                    if tokens[pos].type == "list_item_open":
                        pos += 1
                        items.append(block_list("list_item_close"))
                    else:
                        pos += 1
                pos += 1
                blocks.append({"type": "list", "ordered": ordered, "start": start, "items": items})
            elif t.type == "blockquote_open":
                pos += 1
                blocks.append({"type": "quote", "blocks": block_list("blockquote_close")})
            elif t.type in ("fence", "code_block"):
                blocks.append({"type": "code", "text": t.content.rstrip("\n"), "lang": t.info.strip()})
                pos += 1
            elif t.type == "hr":
                blocks.append({"type": "hr"})
                pos += 1
            elif t.type == "table_open":
                rows, row = [], None
                pos += 1
                while tokens[pos].type != "table_close":
                    tt = tokens[pos]
                    if tt.type == "tr_open":
                        row = []
                    elif tt.type == "tr_close":
                        rows.append(row)
                    elif tt.type == "inline" and row is not None:
                        row.append(_inlines(tt.children))
                    pos += 1
                pos += 1
                blocks.append({"type": "table", "rows": rows})
            else:
                pos += 1
        return blocks

    return block_list(None)


def plain(inlines: list[dict]) -> str:
    return "".join(i.get("text", "") for i in inlines)
