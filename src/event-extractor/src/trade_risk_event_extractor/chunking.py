"""Paragraph-aware chunks of an article's extracted text. Pure and deterministic, with no tokenizer dependency.

Tokens are whitespace-separated words, an approximation: subword tokenizers count roughly 1.3 per English word, so a
model-specific pass may re-cut later. Paragraphs are the text's lines (the extractor writes one paragraph per line).

  1. Segments, in order: a paragraph that fits the target whole; otherwise its sentences; a sentence longer than the
     target is cut into windows of target words.
  2. Segments are packed in order while the chunk stays within the target (a chunk always takes at least one new
     segment), so chunk ends fall on paragraph or sentence ends where possible.
  3. Each chunk after the first starts up to `overlap` tokens before the previous one ended, at the first sentence
     start in that window when there is one, else exactly `overlap` tokens back.
  4. A last chunk adding fewer than `min_tail` new tokens is merged into the one before when that stays within
     target + overlap.

Every chunk is the contiguous span text[char_start:char_end]; token offsets index the text's words.
"""

import bisect
import itertools
import re

WORD = re.compile(r"\S+")
PARAGRAPH = re.compile(r"[^\n]+")
SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]]*$")
SENTENCE_START = re.compile(r"^[\"'“‘(\[]?[A-Z0-9]")


def _words(text: str) -> tuple[list[tuple[int, int]], list[int]]:
    """Each word's character span, and the index of the paragraph it is in."""
    spans, para = [], []
    for p, m in enumerate(PARAGRAPH.finditer(text)):
        for w in WORD.finditer(m.group()):
            spans.append((m.start() + w.start(), m.start() + w.end()))
            para.append(p)
    return spans, para


def _sentence_starts(text: str, spans: list[tuple[int, int]], para: list[int]) -> list[int]:
    out = []
    for i, (a, b) in enumerate(spans):
        if i == 0 or para[i] != para[i - 1] or (SENTENCE_END.search(text[spans[i - 1][0]:spans[i - 1][1]])
                                                 and SENTENCE_START.match(text[a:b])):
            out.append(i)
    return out


def _segments(para: list[int], starts: list[int], target: int) -> list[tuple[int, int]]:
    """Word-index ranges [a, b) covering every word once, in order."""
    bounds = [i for i in range(len(para)) if i == 0 or para[i] != para[i - 1]] + [len(para)]
    segs = []
    for a, b in itertools.pairwise(bounds):
        if b - a <= target:
            segs.append((a, b))
            continue
        cuts = [s for s in starts if a <= s < b] + [b]
        for sa, sb in itertools.pairwise(cuts):
            segs += [(k, min(k + target, sb)) for k in range(sa, sb, target)]
    return segs


def chunk(text: str, target: int, overlap: int, min_tail: int) -> list[dict]:
    """Chunks of text: chunk_index, char_start, char_end, token_start, token_end, n_tokens, overlap_tokens,
    paragraph_start, paragraph_end, text."""
    if target < 1 or not 0 <= overlap < target:
        raise ValueError(f"need target >= 1 and 0 <= overlap < target (target={target}, overlap={overlap})")
    spans, para = _words(text)
    if not spans:
        return []
    starts = _sentence_starts(text, spans, para)
    segs = _segments(para, starts, target)
    ranges, i, start = [], 0, 0
    while i < len(segs):
        end = segs[i][1]
        i += 1
        while i < len(segs) and segs[i][1] - start <= target:
            end = segs[i][1]
            i += 1
        ranges.append((start, end))
        if i < len(segs):
            lo = max(end - overlap, start + 1)
            k = bisect.bisect_left(starts, lo)
            start = starts[k] if k < len(starts) and starts[k] < end else lo
    if len(ranges) > 1:
        (ps, pe), (_, le) = ranges[-2], ranges[-1]
        if le - pe < min_tail and le - ps <= target + overlap:
            ranges[-2:] = [(ps, le)]
    out, prev_end = [], None
    for n, (a, b) in enumerate(ranges):
        cs, ce = spans[a][0], spans[b - 1][1]
        out.append({"chunk_index": n, "char_start": cs, "char_end": ce, "token_start": a, "token_end": b,
                    "n_tokens": b - a, "overlap_tokens": max(prev_end - a, 0) if prev_end is not None else 0,
                    "paragraph_start": para[a], "paragraph_end": para[b - 1], "text": text[cs:ce]})
        prev_end = b
    return out


def n_paragraphs(text: str) -> int:
    return sum(1 for _ in PARAGRAPH.finditer(text))
