"""Paginate renderer-owned Telegram HTML. Each blank-line block is balanced markup."""

import re
from html import unescape

MAX_MSG_LEN = 3900


def _units(markup):
    plain = unescape(re.sub(r"<[^>]*>", "", markup))
    return len(plain.encode("utf-16-le")) // 2


def _split_text(text):
    chunks = []
    current = ""
    for block in text.split("\n\n"):
        if _units(block) > MAX_MSG_LEN:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long_block(block))
            continue
        combined = current + "\n\n" + block if current else block
        if _units(combined) > MAX_MSG_LEN:
            chunks.append(current)
            current = block
        else:
            current = combined
    if current:
        chunks.append(current)
    return chunks


def _split_long_block(block):
    # Tokenize only our own escaped markup; close and reopen active entities.
    opened, chunks, parts = [], [], []
    size = 0
    for token in re.findall(r"<[^>]+>|&[^;\s]+;|.", block, re.S):
        if token.startswith("<"):
            if token.startswith("</"):
                opened.pop()
            else:
                tag = token[1:-1].split()[0]
                opened.append((token, f"</{tag}>"))
        else:
            width = len(unescape(token).encode("utf-16-le")) // 2
            if size + width > MAX_MSG_LEN:
                chunks.append("".join(parts + [end for _, end in reversed(opened)]))
                parts = [start for start, _ in opened]
                size = 0
            size += width
        parts.append(token)
    if size:
        chunks.append("".join(parts))
    return chunks


def _apply_part_headers(chunks):
    if len(chunks) < 2:
        return chunks
    return [f"{chunk}\n\n<i>{idx}/{len(chunks)}</i>" for idx, chunk in enumerate(chunks, 1)]
