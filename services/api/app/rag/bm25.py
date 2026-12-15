"""BM25 over Vietnamese syllables plus syllable bigrams (ADR-06).

Glued words such as chỉsố do not match chỉ số.
"""

import math
import re
import unicodedata
from collections import Counter, OrderedDict
from collections.abc import Callable, Sequence
from threading import Lock
from uuid import UUID


def tokenize(text: str) -> list[str]:
    return re.findall(
        r"->|\+\+|--|==|!=|<=|>=|&&|\|\||<<|>>|%[dfsc]|\w+",
        unicodedata.normalize("NFC", text).casefold(),
    )


def terms(text: str) -> list[str]:
    """Syllable unigrams followed by adjacent syllable bigrams."""
    tokens = tokenize(text)
    return tokens + [f"{a} {b}" for a, b in zip(tokens, tokens[1:], strict=False)]


class BM25Index:
    def __init__(self, texts: Sequence[str]) -> None:
        self.metadata: dict[UUID, tuple[UUID, int, UUID, int, int]] = {}
        self.documents = [Counter(terms(text)) for text in texts]
        self.lengths = [sum(doc.values()) for doc in self.documents]
        self.average = sum(self.lengths) / len(texts) if texts else 0.0
        self.df = Counter(token for doc in self.documents for token in doc)

    def search(self, query: str, n: int) -> list[tuple[int, float]]:
        scores = []
        tokens = terms(query)
        for i, doc in enumerate(self.documents):
            score = 0.0
            for token in tokens:
                tf = doc[token]
                if not tf:
                    continue
                idf = math.log(
                    1 + (len(self.documents) - self.df[token] + 0.5) / (self.df[token] + 0.5)
                )
                score += (
                    idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * self.lengths[i] / self.average))
                )
            if score > 0:
                scores.append((i, score))
        return sorted(scores, key=lambda pair: (-pair[1], pair[0]))[:n]


CacheKey = tuple[UUID, int, str]
CacheEntry = tuple[BM25Index, list[UUID]]


class BM25Cache:
    def __init__(self) -> None:
        self.entries: OrderedDict[CacheKey, CacheEntry] = OrderedDict()
        self.lock = Lock()

    def get(
        self,
        key: CacheKey,
        build: Callable[[], CacheEntry],
        still_valid: Callable[[], bool] = lambda: True,
    ) -> CacheEntry:
        """Return the cached entry, building it on a miss.

        A freshly built entry is stored only if ``still_valid()`` holds afterwards,
        so a membership change during the build cannot poison the shared key.
        """
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
            entry = build()
            if still_valid():
                self.entries[key] = entry
                while len(self.entries) > 32:
                    self.entries.popitem(last=False)
            return entry


cache = BM25Cache()
