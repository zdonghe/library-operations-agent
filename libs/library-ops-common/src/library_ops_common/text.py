"""Deterministic text utilities and a small Okapi BM25 implementation."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence

_TOKEN_PATTERN = re.compile(r"[a-z0-9]+", re.IGNORECASE)

STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "should",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "under",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


_DERIVATIONAL_SUFFIXES = (
    "ments",
    "ment",
    "ances",
    "ance",
    "ences",
    "ence",
    "ures",
    "ure",
    "ings",
    "ing",
    "ions",
    "ion",
    "ers",
    "er",
    "als",
    "al",
    "ed",
)


def stem(token: str) -> str:
    """Apply conservative, deterministic suffix folding for lexical retrieval.

    This is a small rule set, not a linguistic stemmer: plurals are folded,
    then one common derivational suffix is removed, and a trailing ``e`` is
    dropped. It keeps variants such as fine/fines, waived/waiver/waiving,
    closed/closure, and assessed/assessment in the same lexical bucket.
    """

    if len(token) <= 3:
        return token

    if token.endswith("ies") and len(token) > 4:
        token = token[:-3] + "y"
    elif token.endswith("sses"):
        token = token[:-2]
    elif token.endswith("s") and not token.endswith(("ss", "us", "is")):
        token = token[:-1]

    for suffix in _DERIVATIONAL_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            token = token[: -len(suffix)]
            break

    if token.endswith("e") and len(token) > 3:
        token = token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer with stop-word removal and suffix folding."""

    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(text):
        token = match.group(0).lower()
        if token in STOP_WORDS:
            continue
        tokens.append(stem(token))
    return tokens


class BM25Index:
    """Okapi BM25 over a fixed list of documents (one document per policy section)."""

    def __init__(self, documents: Sequence[str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._term_frequencies: list[Counter[str]] = []
        self._lengths: list[int] = []
        document_frequency: Counter[str] = Counter()

        for document in documents:
            tokens = tokenize(document)
            counts = Counter(tokens)
            self._term_frequencies.append(counts)
            self._lengths.append(len(tokens))
            for term in counts:
                document_frequency[term] += 1

        self._document_count = len(documents)
        self._average_length = (sum(self._lengths) / self._document_count) if self._document_count else 0.0
        self._idf: dict[str, float] = {
            term: math.log(1.0 + (self._document_count - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }

    def score_all(self, query: str) -> list[float]:
        """Return one BM25 score per indexed document in input order."""

        terms = tokenize(query)
        if not terms or self._document_count == 0:
            return [0.0] * self._document_count

        scores = [0.0] * self._document_count
        for term in set(terms):
            idf = self._idf.get(term)
            if idf is None:
                continue
            for index, counts in enumerate(self._term_frequencies):
                frequency = counts.get(term, 0)
                if frequency == 0:
                    continue
                length = self._lengths[index]
                denominator = frequency + self._k1 * (1.0 - self._b + self._b * length / self._average_length)
                scores[index] += idf * (frequency * (self._k1 + 1.0)) / denominator
        return scores


def unique_in_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
