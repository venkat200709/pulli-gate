import math
import os
import re
from collections import Counter
from collections.abc import Iterable
from typing import cast

import chromadb
from chromadb.config import Settings

from pulli.intent import IntentSpec
from pulli.library import Control, Library
from pulli.shapes import Frozen

MADE_WITH = f"all-MiniLM-L6-v2 in Chroma {chromadb.__version__}"
LIMIT = 8
FUSION = 60

os.environ["ORT_DISABLE_TELEMETRY"] = "1"


class Match(Frozen):
    control: str
    score: float


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _described(control: Control) -> str:
    return f"{control.title}. {control.summary} {control.when_open} {control.slug.replace('-', ' ')}"


class Index:
    def __init__(self, library: Library) -> None:
        self.library = library
        self._texts = {slug: _words(_described(control)) for slug, control in library.controls.items()}
        client = chromadb.EphemeralClient(Settings(anonymized_telemetry=False))
        self._vectors = client.get_or_create_collection(
            f"controls-{library.version}", configuration={"hnsw": {"space": "cosine"}}
        )
        self._vectors.upsert(
            ids=list(library.controls), documents=[_described(control) for control in library.controls.values()]
        )

    def _by_keyword(self, query: str, allowed: set[str]) -> list[str]:
        texts = {slug: self._texts[slug] for slug in allowed}
        average = sum(map(len, texts.values())) / len(texts)
        seen = Counter(word for words in texts.values() for word in set(words))

        def score(slug: str) -> float:
            counts, size = Counter(texts[slug]), len(texts[slug])
            return sum(
                math.log(1 + (len(texts) - seen[word] + 0.5) / (seen[word] + 0.5))
                * counts[word]
                * 2.2
                / (counts[word] + 1.2 * (0.25 + 0.75 * size / average))
                for word in set(_words(query))
            )

        return sorted(allowed, key=lambda slug: (-score(slug), slug))

    def _by_meaning(self, query: str, allowed: set[str]) -> list[str]:
        found = self._vectors.query(query_texts=[query], ids=sorted(allowed), n_results=len(allowed))
        return found["ids"][0]

    def search(self, query: str, kind: str, benchmark: str, limit: int = LIMIT) -> list[Match]:
        allowed = {control.slug for control in self.library.for_type(kind, benchmark)}
        if not allowed:
            return []
        scores: Counter[str] = Counter()
        for ranking in (self._by_keyword(query, allowed), self._by_meaning(query, allowed)):
            for place, slug in enumerate(ranking):
                scores[slug] += cast(int, 1 / (FUSION + place + 1))
        return [Match(control=slug, score=round(float(score), 5)) for slug, score in scores.most_common(limit)]


def retrieve(index: Index, request: str, intent: IntentSpec, kinds: Iterable[str], benchmark: str) -> tuple[Match, ...]:
    best: dict[str, Match] = {}
    purposes = " ".join(item.purpose for item in intent.resources)
    for kind in sorted(kinds):
        for match in index.search(f"{request} {purposes} {intent.sensitivity}", kind, benchmark):
            best[match.control] = match
    return tuple(sorted(best.values(), key=lambda match: (-match.score, match.control)))
