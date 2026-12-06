"""Balanced keyword extraction for book-cover OCR detections.

Input detections use: (x1, y1, x2, y2, text, confidence).
Libraries: scipy (already installed with EasyOCR) for grouping, stdlib for the rest.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from statistics import median

from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

MIN_CONFIDENCE = 0.25
MAX_TITLE_WORDS = 12
MAX_QUERY_WORDS = 24

# Publishing info, not book content. Penalized rather than deleted.
# Whole-word match, except URL starters ("www.", "http") which are prefixes.
BOILERPLATE = re.compile(
    r"(?<![a-z0-9])(?:(?:nha xuat ban|nxb|tai ban|bo giao duc|bo mon|dai hoc quoc gia"
    r"|nhan dan|thanh nien|kim dong|copyright|isbn|hotline)(?![a-z0-9])|www\.|http)"
)
AUTHOR_LABELS = (
    ("chu", "bien"), ("dong", "chu", "bien"), ("tac", "gia"),
    ("bien", "soan"), ("bien", "dich"), ("dich", "gia"),
    ("author",), ("authors",), ("by",), ("written", "by"),
    ("edited", "by"), ("editor",),
)
ATTACHED_LABELS = ("chu bien", "tac gia", "dich gia", "bien soan", "author:", "by ")
NOT_A_NAME = {
    "the", "with", "and", "for", "from", "answers", "answer", "audio",
    "practice", "tests", "vocabulary", "grammar", "academic", "student",
    "students", "danh", "cho", "sinh", "vien", "khoa", "hoc", "ly",
    "trac", "nghiem", "giai", "phau", "so", "do", "tu", "duy",
}
SUBTITLE_STARTERS = ("with ", "authentic ", "practice tests", "danh cho ", "tang ", "new edition")

HONORIFIC = re.compile(r"^(?:gs|pgs|ts|bs|ths|cki|ckii|dr|prof|msc|phd)\.?$", re.I)
# (?![A-Za-zÀ-ỹ]) = the title must end there, so "Drive"/"Tsunami"/"Professional" survive.
HONORIFIC_PREFIX = re.compile(
    r"(?i)^(?:(?:pgs|gs|ts|bs|ths|cki|ckii|dr|prof)\.?)+(?![A-Za-zÀ-ỹ])\s*:?\s*"
)
NOISE_ONLY = re.compile(r"^[^\wÀ-ỹ]+$", re.UNICODE)
SHORT_WORDS_OK = {"a", "an", "of", "to", "in", "on", "by", "y"}
CODE_LIKE = re.compile(
    r"(?:[A-Za-z]{1,3}\d{1,4}|\d{1,4}[A-Za-z]{1,3}|[A-Za-z0-9]+(?:[&+\-][A-Za-z0-9]+)+)"
)


# ---------- text helpers ----------

def strip_accents(value: str) -> str:
    value = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    return "".join(ch for ch in value if unicodedata.category(ch) != "Mn")


def normalize_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", strip_accents(value)).strip()


def _clean_token(token: str) -> str:
    token = unicodedata.normalize("NFC", token)
    token = re.sub(r"[^\w&+.'’\-À-ỹ]", "", token, flags=re.UNICODE)
    return token.strip(".‐‑–—'’&+")


def _token_quality(token: str) -> float:
    """Soft quality score: suspicious OCR tokens survive with a penalty."""
    if not token or NOISE_ONLY.match(token):
        return 0.0
    letters = sum(ch.isalpha() for ch in token)
    digits = sum(ch.isdigit() for ch in token)
    if letters + digits == 0 or len(token) > 30:
        return 0.0
    if re.search(r"(.)\1\1", token, re.I):
        return 0.15
    if letters and digits and not CODE_LIKE.fullmatch(token):
        return 0.45
    if len(token) == 1 and token.isalpha() and token.lower() not in {"a", "i", "y"}:
        return 0.35
    if len(token) <= 2 and token.isalpha() and token.lower() not in SHORT_WORDS_OK:
        return 0.65
    return 1.0


def _remove_author_label(text: str) -> tuple[str, bool]:
    tokens = text.split()
    normalized = [strip_accents(t).strip(".,:;()[]{}") for t in tokens]
    for i in range(len(tokens)):
        for label in AUTHOR_LABELS:
            if tuple(normalized[i:i + len(label)]) == label:
                return " ".join(tokens[i + len(label):]).strip(" :,-"), True
    # OCR sometimes glues the label's punctuation to the next word.
    compact = strip_accents(text)
    for label in ATTACHED_LABELS:
        if compact.startswith(label):
            return text[len(label):].strip(" :,-"), True
    return text, False


# ---------- data model ----------

@dataclass
class Block:
    """One OCR line (members empty) or a group of lines on the same visual row."""
    text: str
    box: tuple[float, float, float, float]
    confidence: float
    quality: float
    labelled_author: bool = False
    members: list[Block] = field(default_factory=list)
    person_name: bool = False
    title_score: float = 0.0
    author_score: float = 0.0
    subtitle_score: float = 0.0

    x = property(lambda self: self.box[0])
    y = property(lambda self: self.box[1])
    width = property(lambda self: max(1.0, self.box[2] - self.box[0]))
    height = property(lambda self: max(1.0, self.box[3] - self.box[1]))
    cx = property(lambda self: (self.box[0] + self.box[2]) / 2)
    cy = property(lambda self: (self.box[1] + self.box[3]) / 2)


def normalize_detection(detection: tuple) -> Block | None:
    x1, y1, x2, y2, original, confidence = detection
    original = str(original).strip()
    if not original:
        return None

    text, labelled = _remove_author_label(original)
    text = HONORIFIC_PREFIX.sub("", text)  # OCR often returns "PGS.TS.BS." as one token

    tokens, qualities = [], []
    for raw in text.split():
        token = _clean_token(raw)
        if not token or HONORIFIC.match(token):
            continue
        quality = _token_quality(token)
        if quality > 0:
            tokens.append(token)
            qualities.append(quality)

    # Don't throw away a line just because one or two tokens look strange.
    if not tokens or sum(qualities) / len(qualities) < 0.30:
        return None

    return Block(
        text=" ".join(tokens),
        box=(float(x1), float(y1), float(x2), float(y2)),
        confidence=max(0.0, min(1.0, float(confidence))),
        quality=sum(qualities) / len(qualities),
        labelled_author=labelled,
    )


# ---------- grouping ----------

def _can_group(a: Block, b: Block, typical_height: float) -> bool:
    """Merge only fragments on the same visual line."""
    overlap = max(0.0, min(a.box[3], b.box[3]) - max(a.box[1], b.box[1]))
    if overlap / max(1.0, min(a.height, b.height)) < 0.48:
        return False
    left, right = sorted((a, b), key=lambda item: item.box[0])
    return right.box[0] - left.box[2] <= max(24.0, 1.1 * typical_height)


def group_detections(items: list[Block]) -> list[Block]:
    """Group nearby lines into blocks (connected components via scipy)."""
    if not items:
        return []
    typical_height = median(item.height for item in items)
    n = len(items)
    edges = [(i, j) for i in range(n) for j in range(i + 1, n)
             if _can_group(items[i], items[j], typical_height)]
    rows, cols = zip(*edges) if edges else ((), ())
    graph = coo_matrix(([1] * len(edges), (rows, cols)), shape=(n, n))
    count, labels = connected_components(graph, directed=False)

    components: list[list[Block]] = [[] for _ in range(count)]
    for item, label in zip(items, labels):
        components[label].append(item)

    row_height = max(8, typical_height * 0.55)
    groups = []
    for members in components:
        members.sort(key=lambda m: (round(m.cy / row_height), m.box[0]))
        groups.append(Block(
            text=" ".join(m.text for m in members),
            box=(min(m.box[0] for m in members), min(m.box[1] for m in members),
                 max(m.box[2] for m in members), max(m.box[3] for m in members)),
            confidence=sum(m.confidence for m in members) / len(members),
            quality=sum(m.quality for m in members) / len(members),
            labelled_author=any(m.labelled_author for m in members),
            members=members,
        ))
    return sorted(groups, key=lambda g: (g.y, g.x))


# ---------- scoring ----------

def _is_person_name(text: str) -> bool:
    words = text.split()
    if not 2 <= len(words) <= 4:
        return False
    if any(ch.isdigit() for word in words for ch in word):
        return False
    if any(strip_accents(word) in NOT_A_NAME for word in words):
        return False
    alpha = [w for w in words if any(ch.isalpha() for ch in w)]
    if len(alpha) < 2:
        return False
    return sum(w[:1].isupper() for w in alpha) >= len(alpha) - 1


def _boilerplate_penalty(text: str) -> float:
    return 0.28 if BOILERPLATE.search(strip_accents(text)) else 0.0


def _title_language_score(text: str) -> float:
    words = text.split()
    if not words:
        return 0.0
    score = 0.55
    if any(ch.isdigit() for word in words for ch in word):
        score += 0.12
    if len(words) >= 2:
        score += 0.12
    if len(words) > 12:
        score -= 0.18
    if re.search(r"\b(?:with|answers|audio|edition|new|tang|danh|danh cho)\b", strip_accents(text)):
        score -= 0.08
    return max(0.0, min(1.0, score))


def _blend(*weighted: tuple[float, float]) -> float:
    return sum(weight * value for weight, value in weighted)


def _score_blocks(blocks: list[Block], image_width: int, image_height: int) -> list[Block]:
    if not blocks:
        return blocks
    # Median is less vulnerable than the maximum to one giant false detection.
    reference = max(1.0, median(b.height for b in blocks))

    for b in blocks:
        prominence = min(1.0, (b.height / reference) ** 0.55 / 2.0)
        center_x = 1.0 - min(1.0, abs(b.cx - image_width / 2) / max(1.0, image_width / 2))
        center_y = 1.0 - min(1.0, abs(b.cy - image_height * 0.48) / max(1.0, image_height * 0.55))
        centrality = 0.55 * center_x + 0.45 * center_y
        b.person_name = _is_person_name(b.text)
        author_evidence = 1.0 if b.labelled_author else (0.72 if b.person_name else 0.0)
        subtitle_evidence = 0.65 if len(b.text.split()) >= 3 and b.height <= reference * 1.8 else 0.25
        penalty = _boilerplate_penalty(b.text)

        b.title_score = max(0.0, _blend(
            (0.34, prominence), (0.18, b.confidence), (0.18, b.quality),
            (0.18, _title_language_score(b.text)), (0.12, centrality)) - penalty)
        b.author_score = max(0.0, _blend(
            (0.52, author_evidence), (0.22, b.confidence), (0.16, b.quality),
            (0.10, 1.0 - prominence)) - penalty)
        b.subtitle_score = max(0.0, _blend(
            (0.25, 1.0 - prominence), (0.25, subtitle_evidence), (0.20, b.confidence),
            (0.18, b.quality), (0.12, centrality)) - penalty)
    return blocks


def _dedupe(blocks: list[Block]) -> list[Block]:
    result, seen = [], set()
    for b in sorted(blocks, key=lambda b: -max(b.title_score, b.author_score, b.subtitle_score)):
        key = normalize_key(b.text)
        if not key:
            continue
        if any(key == old or SequenceMatcher(None, key, old).ratio() >= 0.92 for old in seen):
            continue
        seen.add(key)
        result.append(b)
    return result


def _take_words(texts: list[str], max_words: int) -> list[str]:
    result, used, count = [], set(), 0
    for text in texts:
        key = normalize_key(text)
        if not key or key in used:
            continue
        words = len(text.split())
        if count and count + words > max_words:
            continue
        result.append(text)
        used.add(key)
        count += words
    return result


# ---------- public API ----------

def extract_keywords(detections: list[tuple], image_width: int, image_height: int) -> dict:
    """Return balanced title/author/subtitle keywords from EasyOCR detections."""
    lines = [b for d in detections if float(d[5]) >= MIN_CONFIDENCE
             if (b := normalize_detection(d))]
    blocks = group_detections(lines)
    blocks = _score_blocks(blocks, max(1, image_width), max(1, image_height))
    blocks = _dedupe(blocks)

    def best(score: str, keep) -> list[Block]:
        return sorted((b for b in blocks if keep(b)), key=lambda b: -getattr(b, score))

    # Explicit author labels outrank unlabelled name-like text.
    author_blocks = best("author_score",
                         lambda b: b.author_score >= 0.42 and (b.labelled_author or b.person_name))
    authors = _take_words([b.text for b in author_blocks], 10)

    # Title is chosen independently: strongest 3 lines, restored to reading order.
    title_blocks = best("title_score", lambda b: (
        b.title_score >= 0.38 and not b.person_name and not b.labelled_author
        and not strip_accents(b.text).startswith(SUBTITLE_STARTERS)))[:3]
    title_blocks.sort(key=lambda b: (b.y, b.x))
    title = " ".join(_take_words([b.text for b in title_blocks], MAX_TITLE_WORDS)).strip()

    # Subtitle: concise descriptive phrase not already used as title/author.
    excluded = {normalize_key(title)} | {normalize_key(a) for a in authors}
    excluded.update(normalize_key(b.text) for b in title_blocks)
    subtitle_blocks = best("subtitle_score", lambda b: (
        b.subtitle_score >= 0.42 and not b.person_name and not b.labelled_author
        and normalize_key(b.text) not in excluded))
    subtitle = " ".join(_take_words([b.text for b in subtitle_blocks], 10)[:2]).strip()

    # Query: title first, then authors, then supporting description.
    query_parts = _take_words(([title] if title else []) + authors[:3] + ([subtitle] if subtitle else []),
                              MAX_QUERY_WORDS)
    return {
        "title": title,
        "authors": authors,
        "subtitle": subtitle,
        "extra": " ".join(authors + ([subtitle] if subtitle else [])),
        "keywords": ([title] if title else []) + authors + ([subtitle] if subtitle else []),
        "query": " ".join(query_parts),
        "groups": [
            {"text": b.text, "title_score": round(b.title_score, 3),
             "author_score": round(b.author_score, 3), "subtitle_score": round(b.subtitle_score, 3)}
            for b in blocks
        ],
    }
