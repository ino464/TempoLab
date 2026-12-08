"""Turns the books listed in data/sources.json into citable passages.

Run from services/analyzer:  uv run python -m app.coaching.ingest

Each source becomes data/library/<source id>.jsonl, one passage per line.
Only self-contained prose is kept: paragraphs that quote moves (in old
descriptive notation or modern algebraic) or lean on a diagram are skipped,
because the coach must not repeat moves the engine didn't give it.
"""

import hashlib
import html
import json
import posixpath
import re
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SOURCES_PATH = DATA_DIR / "sources.json"
LIBRARY_DIR = DATA_DIR / "library"

MIN_WORDS, MAX_WORDS = 25, 160

# "P - K 4", "Kt x B", "Q - K R 5", "R-Q sq" (descriptive) and "Nf3", "exd5",
# "O-O", "12. e4" (algebraic).
_MOVES = re.compile(
    r"\b(?:P|Kt|K|Q|R|B)\s?[-x×]\s?(?:K|Q|R|B|Kt|P|sq)\b"
    r"|\b[KQRBN][a-h]?[1-8]?x?[a-h][1-8]\b"
    r"|\b[a-h]x[a-h][1-8]\b"
    r"|\bO[-—]O(?:[-—]O)?\b"
    # Descriptive squares and pieces: "Q 4", "QKt3", "K. R.", "Q's sq", "QBP"
    r"|\b(?:Q|K)\.?\s?(?:R|Kt|B)?\.?\s?[1-8]\b"
    r"|\b(?:Q|K)?(?:R|Kt|B)\s?[1-8]\b"
    r"|\b[QK]'s\s+(?:sq|R|Kt|B)"
    r"|\b(?:Q|K)\.\s?(?:R|Kt|B)\."
    r"|\b(?:Q|K)(?:R|Kt|B)?P\b"
    r"|\bsq\.?\b"
    r"|\b\d+\.\s?(?:\.\.\.)?\s?[a-h][1-8]\b"
)
_NEEDS_PICTURE = re.compile(
    r"\b(?:diagram|fig\.|figure|example \d|position \d|following position"
    r"|(?:this|these|that|his|the last|the next|the preceding) (?:moves?|game)"
    r"|the (?:sacrifice|sequel|text move)|moves? \d+|notice that"
    r"|(?:at|on the|to the) (?:right|left)|shown (?:here|below|above)"
    r"|this position|above position|the position here)\b",
    re.IGNORECASE,
)
# Notes on a specific move of a game ("Practically forced.", "A bad move, ...")
# rather than general principles.
_MOVE_COMMENT = re.compile(
    r"^(?:\[\w+\]|practically|forced|a (?:bad|good|weak|strong|fine|better)"
    r"|(?:the )?(?:best|only|right|wrong) move|this move|now\b|here\b|if now"
    r"|otherwise|threatening|better (?:was|is|would)|white|black|he |his )",
    re.IGNORECASE,
)
_BOILERPLATE = re.compile(
    r"project gutenberg|gutenberg\.org|this ebook|e-?text|transcriber"
    r"|wikibooks|wikipedia|creative commons|edit this|retrieved from",
    re.IGNORECASE,
)


class _Paragraphs(HTMLParser):
    """Collects the text of each <p> element, in document order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[str] = []
        self._depth = 0
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "sup", "table"):
            self._skip += 1
        if tag == "p":
            self._depth += 1
            self._parts = []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "sup", "table") and self._skip:
            self._skip -= 1
        if tag == "p" and self._depth:
            self._depth -= 1
            self.paragraphs.append(" ".join("".join(self._parts).split()))

    def handle_data(self, data):
        if self._depth and not self._skip:
            self._parts.append(data)


def paragraphs_from_html(markup: str) -> list[str]:
    parser = _Paragraphs()
    parser.feed(markup)
    return [html.unescape(p) for p in parser.paragraphs if p]


def paragraphs_from_epub(path: Path) -> list[str]:
    """Paragraphs from every chapter, in reading (spine) order."""
    with zipfile.ZipFile(path) as epub:
        container = epub.read("META-INF/container.xml").decode("utf-8")
        opf_path = re.search(r'full-path="([^"]+)"', container).group(1)
        opf = epub.read(opf_path).decode("utf-8")
        base = posixpath.dirname(opf_path)
        manifest = dict(
            re.findall(r'<item\b[^>]*\bid="([^"]+)"[^>]*\bhref="([^"]+)"', opf)
        )
        manifest |= {
            item_id: href
            for href, item_id in re.findall(
                r'<item\b[^>]*\bhref="([^"]+)"[^>]*\bid="([^"]+)"', opf
            )
        }
        paragraphs = []
        for item_id in re.findall(r'<itemref\b[^>]*\bidref="([^"]+)"', opf):
            href = manifest.get(item_id)
            if not href or not re.search(r"\.x?html?$", href):
                continue
            markup = epub.read(posixpath.join(base, href)).decode("utf-8", "ignore")
            paragraphs.extend(paragraphs_from_html(markup))
        return paragraphs


def paragraphs_from_html_dir(path: Path, exclude: str | None = None) -> list[str]:
    """Paragraphs from every saved page whose file name doesn't match `exclude`."""
    skip = re.compile(exclude) if exclude else None
    paragraphs = []
    for page in sorted(path.glob("*.html")):
        if skip and skip.search(page.stem):
            continue
        paragraphs.extend(paragraphs_from_html(page.read_text(encoding="utf-8")))
    return paragraphs


def keep(paragraph: str) -> bool:
    words = len(paragraph.split())
    return (
        MIN_WORDS <= words <= MAX_WORDS
        and paragraph.rstrip().endswith((".", "!", "?", '"', "”"))
        and not _MOVES.search(paragraph)
        and not _NEEDS_PICTURE.search(paragraph)
        and not _MOVE_COMMENT.search(paragraph)
        and not _BOILERPLATE.search(paragraph)
        and not paragraph.isupper()
    )


def passage_id(source_id: str, text: str) -> str:
    """Stable ID: the same text always gets the same ID, whatever its position."""
    digest = hashlib.sha1(" ".join(text.split()).lower().encode("utf-8"))
    return f"{source_id}-{digest.hexdigest()[:8]}"


def ingest_source(source: dict, data_dir: Path = DATA_DIR) -> list[dict]:
    if not source.get("license"):
        raise ValueError(f"{source['id']}: refusing a source with no license")
    path = data_dir / source["file"]
    if source["format"] == "epub":
        paragraphs = paragraphs_from_epub(path)
    else:
        paragraphs = paragraphs_from_html_dir(path, source.get("exclude"))
    credit = f"{source['author']}, {source['title']} ({source['year']})"
    seen = set()
    passages = []
    for paragraph in paragraphs:
        if not keep(paragraph):
            continue
        pid = passage_id(source["id"], paragraph)
        if pid in seen:
            continue
        seen.add(pid)
        passages.append(
            {
                "id": pid,
                "text": paragraph,
                "source": credit,
                "source_id": source["id"],
                "license": source["license"],
                "themes": [],
            }
        )
    return passages


def main(data_dir: Path = DATA_DIR) -> None:
    sources = json.loads((data_dir / "sources.json").read_text(encoding="utf-8"))
    library_dir = data_dir / "library"
    library_dir.mkdir(exist_ok=True)
    for source in sources:
        if not (data_dir / source["file"]).exists():
            print(f"skip {source['id']}: {source['file']} not found")
            continue
        passages = ingest_source(source, data_dir)
        out = library_dir / f"{source['id']}.jsonl"
        with out.open("w", encoding="utf-8", newline="\n") as file:
            for passage in passages:
                file.write(json.dumps(passage, ensure_ascii=False) + "\n")
        print(f"{source['id']}: {len(passages)} passages -> {out.name}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DATA_DIR)
