"""Picks the few library passages most worth citing for one position.

Scoring is BM25, the classic keyword-search formula: it needs no model or API,
is easy to test, and works well for a library of a few thousand passages.
If you later switch to embeddings, only `_relevance` has to change.

The query comes from the position's themes (app.coaching.query) plus words
for the move's label, so a brilliant sacrifice looks for passages about
sacrifices and initiative rather than about pieces left hanging.

On top of relevance, three variety rules keep citations from feeling repetitive:
- MMR: each next pick must be relevant *and* unlike the passages already picked.
- At most one passage per source in a single note.
- Passages the player saw recently are pushed down, so lessons rotate.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache

from app.classify import MoveLabel
from app.coaching.library import load_library
from app.coaching.query import position_themes
from app.coaching.schemas import CoachingInput, Passage, Theme

# Words a passage on each theme tends to use. These turn the code-derived
# themes into a keyword query.
THEME_TERMS: dict[Theme, str] = {
    "tactics": "tactic combination fork pin skewer threat attack capture",
    "hanging_piece": "undefended unprotected piece defend protect capture loose free",
    "king_safety": "king safety castle castling exposed attack shelter pawns",
    "development": "develop development opening pieces knights bishops tempo centre",
    "pawn_structure": "pawn pawns structure weakness doubled isolated passed advance",
    "piece_activity": "active activity mobility rook file outpost knight bishop",
    "endgame_technique": "endgame ending king pawn opposition promote passed rook",
    "missed_mate": "mate checkmate attack king checks look",
    "allowed_mate": "mate checkmate king defend escape back rank threat",
    "other": "plan position strategy",
}
# Words for each move label, added to the query.
LABEL_TERMS: dict[MoveLabel, str] = {
    "blunder": "blunder error careless oversight overlook threat lose",
    "mistake": "mistake error weaken weakness careless plan",
    "good": "plan idea improve develop position strategy",
    "great": "only move precise exact forced accurate defence resource",
    "brilliant": "sacrifice sacrifices initiative attack combination compensation",
}
# Themes that describe what goes wrong after a move. On a move that wasn't a
# mistake they mostly mean a deliberate sacrifice, so they would fetch the
# wrong passages ("protect your pieces" for a brilliant move).
MISTAKE_ONLY_THEMES: frozenset[Theme] = frozenset({"hanging_piece", "allowed_mate"})
GOOD_LABELS: frozenset[MoveLabel] = frozenset({"good", "great", "brilliant"})

THEME_BONUS = 3.0  # added to the score of hand-tagged passages sharing a theme
RECENT_PENALTY = 0.25  # recently seen passages keep only this share of their score
MMR_LAMBDA = 0.7  # 1.0 = pure relevance, 0.0 = pure variety

_STOPWORDS = frozenset(
    re.findall(
        r"[a-z]+",
        """a an and are as at be but by for from has have he his in is it its of on
        or she so that the their them then there they this to was were which while
        who will with you your can not no if into one all any more than""",
    )
)


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z]+", text.lower())
    # Crude stemming ("pawns" -> "pawn", "castling" -> "castl") is enough here.
    return [_stem(word) for word in words if word not in _STOPWORDS and len(word) > 2]


def _stem(word: str) -> str:
    for suffix in ("ing", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


@dataclass
class _Index:
    passages: tuple[Passage, ...]
    tokens: list[Counter]
    lengths: list[int]
    average_length: float
    document_frequency: Counter

    @classmethod
    def build(cls, passages: Sequence[Passage]) -> "_Index":
        tokens = [Counter(tokenize(passage.text)) for passage in passages]
        lengths = [sum(counts.values()) for counts in tokens]
        frequency = Counter(term for counts in tokens for term in counts)
        return cls(
            tuple(passages),
            tokens,
            lengths,
            sum(lengths) / max(len(lengths), 1),
            frequency,
        )

    def bm25(self, index: int, query: Iterable[str], k1=1.5, b=0.75) -> float:
        counts, length, n = self.tokens[index], self.lengths[index], len(self.passages)
        score = 0.0
        for term in set(query):
            tf = counts.get(term, 0)
            if not tf:
                continue
            df = self.document_frequency[term]
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += (
                idf
                * tf
                * (k1 + 1)
                / (tf + k1 * (1 - b + b * length / self.average_length))
            )
        return score


@cache
def _library_index() -> _Index:
    return _Index.build(load_library())


def query_themes(themes: set[Theme], label: MoveLabel | None = None) -> set[Theme]:
    """The themes to search for; moves that weren't mistakes drop mistake themes."""
    if label in GOOD_LABELS:
        themes = (themes - MISTAKE_ONLY_THEMES) or {"other"}
    return themes


def query_terms(themes: set[Theme], label: MoveLabel | None = None) -> list[str]:
    words = [THEME_TERMS[theme] for theme in sorted(query_themes(themes, label))]
    if label is not None:
        words.append(LABEL_TERMS[label])
    return tokenize(" ".join(words))


def retrieve(
    position: CoachingInput,
    k: int = 3,
    recent_ids: Iterable[str] = (),
    passages: tuple[Passage, ...] | None = None,
    label: MoveLabel | None = None,
) -> list[Passage]:
    """The k passages to cite for this position, varied in source and content."""
    themes = position_themes(position)
    return retrieve_for_themes(themes, k, recent_ids, passages, label)


def retrieve_for_themes(
    themes: set[Theme],
    k: int = 3,
    recent_ids: Iterable[str] = (),
    passages: tuple[Passage, ...] | None = None,
    label: MoveLabel | None = None,
) -> list[Passage]:
    if passages is None:
        passages, index = load_library(), _library_index()
    else:
        index = _Index.build(passages)
    query = query_terms(themes, label)
    themes = query_themes(themes, label)  # the theme bonus follows the query
    recent = set(recent_ids)

    scores = []
    for i, passage in enumerate(passages):
        score = index.bm25(i, query)
        if themes & set(passage.themes):
            score += THEME_BONUS
        if passage.id in recent:
            score *= RECENT_PENALTY
        scores.append(score)

    top = max(scores, default=0.0)
    if top <= 0:
        return []
    candidates = [i for i, score in enumerate(scores) if score > 0]

    chosen: list[int] = []
    used_sources: set[str | None] = set()
    while candidates and len(chosen) < k:

        def mmr(i: int) -> float:
            similarity = max(
                (_overlap(index.tokens[i], index.tokens[j]) for j in chosen),
                default=0.0,
            )
            return MMR_LAMBDA * scores[i] / top - (1 - MMR_LAMBDA) * similarity

        best = max(candidates, key=mmr)
        candidates.remove(best)
        source = passages[best].source
        if source in used_sources:
            continue
        chosen.append(best)
        used_sources.add(source)
    return [passages[i] for i in chosen]


def _overlap(a: Counter, b: Counter) -> float:
    """Jaccard similarity of two passages' word sets (0 = unrelated, 1 = same)."""
    words_a, words_b = set(a), set(b)
    union = words_a | words_b
    return len(words_a & words_b) / len(union) if union else 0.0
