"""Word counting and sentence splitting shared by versions, the coach and mentor anchors."""

import re
from dataclasses import dataclass

_WORD = re.compile(r"\S+")
_BREAK = re.compile(r"[.!?]+[\"'\u201d\u2019)\]]*(?=\s)|\n")
# A period after these does not end a sentence ("Dr. Smith", "et al. 2020", "J. Smith").
_ABBREV = re.compile(
    r"(?:^|\s)(?:Dr|Prof|Mr|Mrs|Ms|St|vs|etc|e\.g|i\.e|et al|No|Fig|[A-Z])\.$", re.IGNORECASE
)


@dataclass(frozen=True)
class Sentence:
    index: int
    start: int
    end: int
    text: str


def count_words(text: str) -> int:
    return len(_WORD.findall(text))


def split_sentences(text: str) -> list[Sentence]:
    """Sentences with character offsets into ``text``; line breaks always end a sentence."""
    out: list[Sentence] = []
    start = 0
    for m in _BREAK.finditer(text):
        newline = m.group() == "\n"
        end = m.start() if newline else m.end()
        if not newline and _ABBREV.search(text[start:end]):
            continue
        _emit(text, start, end, out)
        start = m.end()
    _emit(text, start, len(text), out)
    return out


def _emit(text: str, start: int, end: int, out: list[Sentence]) -> None:
    chunk = text[start:end]
    stripped = chunk.strip()
    if not stripped:
        return
    begin = start + len(chunk) - len(chunk.lstrip())
    out.append(Sentence(index=len(out), start=begin, end=begin + len(stripped), text=stripped))
