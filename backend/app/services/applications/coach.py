"""SOP and essay coach: rubric, rule checks and the validator that keeps model output to
sentence-anchored comments and questions.

The coach never returns essay text. Any suggestion longer than MAX_SUGGESTION_WORDS, or one that
proposes replacement wording, is replaced by a question, and the response is rebuilt from
whitelisted fields so extra model keys (a "model_answer", a rewrite) are dropped.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import ai_gate
from app.services.applications.text import Sentence, count_words
from app.services.interview_service import MODEL_NAME, InterviewService
from app.services.llm_client import anthropic_client

RUBRIC_VERSION = "sop-2026-10"
FEATURE = "sop_coach"
# Ledger marker for the one lifetime free pass; survives document deletion.
TRIAL_REFERENCE = "sop_coach:free_trial"
MAX_SUGGESTION_WORDS = 25
MAX_TOKENS = 2500
MAX_SENTENCES = 250
MAX_COMMENTS = 40
MAX_QUESTIONS = 8

CRITERIA = (
    "motivation",
    "preparation",
    "research_experience",
    "fit",
    "goals",
    "specificity",
    "esl_clarity",
    "cliche",
    "word_limit",
)
LEVELS = ("strong", "developing", "missing")

_CRITERION_ALIASES = {
    "research": "research_experience",
    "experience": "research_experience",
    "esl": "esl_clarity",
    "clarity": "esl_clarity",
    "cliches": "cliche",
    "clich\u00e9": "cliche",
    "wordlimit": "word_limit",
    "length": "word_limit",
}

CRITERION_QUESTIONS = {
    "motivation": (
        "What real problem or moment made you choose this field, and how can you show it?"
    ),
    "preparation": "Which courses, skills or results best prove you are ready for this program?",
    "research_experience": (
        "What exactly did you do in this project, which decision was yours, and what happened?"
    ),
    "fit": (
        "Which professors, papers or methods here connect to your work, and why those specifically?"
    ),
    "goals": "What do you want to do after this degree, and how does this program get you there?",
    "specificity": (
        "Which concrete detail (a name, number, method or result) would make this sentence "
        "yours alone?"
    ),
    "esl_clarity": "Can you say this in a shorter sentence with one idea, in your own words?",
    "cliche": "What would this sentence say if you kept only your own specific experience?",
    "word_limit": "Which sentences repeat your CV and could be cut to meet the limit?",
}

# (code, pattern, opening_only). Codes are translated by the frontend; text is the fallback.
CLICHES: tuple[tuple[str, re.Pattern[str], bool, str], ...] = (
    (
        "childhood_opening",
        re.compile(
            r"\b(?:ever since|since) I was (?:a |an )?(?:very )?(?:young|little|small|child|"
            r"kid|boy|girl)\b|\bfrom (?:a|an) (?:very )?(?:young|early) age\b|"
            r"\bsince (?:my )?childhood\b",
            re.IGNORECASE,
        ),
        False,
        "Childhood origin stories are very common and rarely tell the committee something new.",
    ),
    (
        "autobiographical_opening",
        re.compile(
            r"^(?:I was born|My name is|Growing up|Born (?:and raised )?in|As a child|When I was)",
            re.IGNORECASE,
        ),
        True,
        "This opens with autobiography. Committees read the first lines for your question or goal.",
    ),
    (
        "ranking_praise",
        re.compile(
            r"\b(?:prestigious|world[- ](?:class|renowned|famous)|top[- ]ranked|highly[- ]ranked|"
            r"ranked (?:#|No\.?\s?|number )\d+|one of the (?:best|top|leading|most famous) "
            r"(?:universities|schools|programs|institutions))",
            re.IGNORECASE,
        ),
        False,
        "Praise of rankings says nothing about fit. What in this program matters to your work?",
    ),
    (
        "vague_passion",
        re.compile(
            r"\b(?:I have always been passionate|my (?:passion|dream) (?:for|is|has always been)|"
            r"I am (?:deeply |very )?passionate about|dream school|burning desire)\b",
            re.IGNORECASE,
        ),
        False,
        "Stated passion is vague. Show it through what you did and what you plan next.",
    ),
    (
        "flattery",
        re.compile(
            r"\b(?:it (?:would be|is) (?:a|my) (?:great )?hono(?:u)?r|"
            r"I would be (?:deeply )?hono(?:u)?red|humbly)\b",
            re.IGNORECASE,
        ),
        False,
        "Flattering phrases take space without adding evidence about you.",
    ),
    (
        "generic_traits",
        re.compile(
            r"\b(?:hard[- ]working|fast learner|quick learner|team player|detail[- ]oriented)\b",
            re.IGNORECASE,
        ),
        False,
        "Generic traits are easy to claim. Which result or episode proves it?",
    ),
)

_REWRITE_MARKERS = re.compile(
    r"\b(?:rewrite|re-write|rephrase|reword|instead,? (?:write|say|use)|"
    r"change (?:it|this|that) to|could read|replace (?:it|this|that) with|try something like|"
    r"for example,? write)\b",
    re.IGNORECASE,
)
_QUOTED = re.compile(r"[\"\u201c\u201d]([^\"\u201c\u201d]+)[\"\u201c\u201d]")
_SPACE = re.compile(r"\s+")

COACH_SYSTEM = (
    "You are an admissions writing coach for university and graduate applications. You give "
    "feedback only: comments and questions anchored to numbered sentences. You never write, "
    "rewrite or complete any part of the essay, never propose replacement wording, never quote "
    "new sentences and never give a model answer. Each comment or question has at most 25 "
    "words. Reply in strict JSON only. Do not use em dashes."
)

_RUBRIC_GUIDE = (
    "- motivation: a real problem or moment behind the goal, shown rather than stated\n"
    "- preparation: courses, skills and results that show readiness\n"
    "- research_experience: the student's own contribution, decisions and results\n"
    "- fit: named professors, papers, methods or resources in this program, and why\n"
    "- goals: a concrete plan after the degree\n"
    "- specificity: names, numbers and methods instead of general claims\n"
    "- esl_clarity: sentences that are hard to follow or sound translated\n"
    "- cliche: generic phrases such as childhood openings, praise of rankings, vague passion\n"
    "- word_limit: length against the limit and parts that repeat the CV"
)


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text).strip().casefold()


def _clean(value: Any, limit: int = 600) -> str:
    return _SPACE.sub(" ", str(value or "")).strip()[:limit]


def normalize_criterion(value: Any) -> str:
    key = str(value or "").strip().casefold().replace(" ", "_").replace("-", "_")
    key = _CRITERION_ALIASES.get(key, key)
    return key if key in CRITERIA else "specificity"


def is_rewrite(text: str, body: str) -> bool:
    """True when ``text`` proposes wording: a rewrite marker or a quoted span of six or more
    words that is not already in the student's own text."""
    if _REWRITE_MARKERS.search(text):
        return True
    body_norm = _norm(body)
    for quoted in _QUOTED.findall(text):
        if count_words(quoted) >= 6 and _norm(quoted) not in body_norm:
            return True
    return False


def is_valid_question(text: str, body: str) -> bool:
    return (
        bool(text)
        and text.endswith("?")
        and count_words(text) <= MAX_SUGGESTION_WORDS
        and not is_rewrite(text, body)
    )


def safe_suggestion(
    text: str, question: str, criterion: str, body: str
) -> tuple[str, str, str | None]:
    """(kind, text, code) with long or rewriting suggestions turned into a question."""
    if text and count_words(text) <= MAX_SUGGESTION_WORDS and not is_rewrite(text, body):
        return ("question" if text.endswith("?") else "comment"), text, None
    if is_valid_question(question, body):
        return "question", question, None
    return "question", CRITERION_QUESTIONS[criterion], f"question.{criterion}"


def _anchor(sentence: Sentence | None) -> dict[str, Any] | None:
    if sentence is None:
        return None
    return {"start": sentence.start, "end": sentence.end, "quote": sentence.text[:500]}


def validate_coach_output(data: Any, sentences: list[Sentence], body: str) -> dict[str, list]:
    """Rebuild the model reply from whitelisted fields; raises ValueError when nothing is left."""
    if not isinstance(data, dict):
        raise ValueError("coach output is not an object")

    comments: list[dict[str, Any]] = []
    for raw in data.get("comments") or []:
        if not isinstance(raw, dict) or len(comments) >= MAX_COMMENTS:
            continue
        criterion = normalize_criterion(raw.get("criterion"))
        text = _clean(raw.get("text"))
        if not text:
            continue
        kind, text, code = safe_suggestion(text, _clean(raw.get("question")), criterion, body)
        try:
            number = int(raw.get("sentence") or 0)
        except (TypeError, ValueError):
            number = 0
        sentence = sentences[number - 1] if 1 <= number <= len(sentences) else None
        comments.append(
            {
                "sentence_index": sentence.index if sentence else None,
                "anchor": _anchor(sentence),
                "criterion": criterion,
                "kind": kind,
                "text": text,
                "code": code,
                "vars": None,
                "source": "ai",
            }
        )

    rubric: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in data.get("rubric") or []:
        if not isinstance(raw, dict):
            continue
        criterion = normalize_criterion(raw.get("criterion"))
        if criterion in seen:
            continue
        seen.add(criterion)
        level = str(raw.get("level") or "").strip().casefold()
        note = _clean(raw.get("note"))
        _, note, code = safe_suggestion(note, "", criterion, body) if note else ("", "", None)
        rubric.append(
            {
                "criterion": criterion,
                "level": level if level in LEVELS else "developing",
                "note": note,
                "code": code,
            }
        )

    questions: list[str] = []
    for raw in data.get("questions") or []:
        text = _clean(raw, 300)
        if is_valid_question(text, body) and text not in questions:
            questions.append(text)
        if len(questions) >= MAX_QUESTIONS:
            break

    if not comments and not rubric:
        raise ValueError("no usable comments in coach output")
    return {"comments": comments, "rubric": rubric, "questions": questions}


def rule_comments(
    sentences: list[Sentence], word_count: int, word_limit: int | None
) -> list[dict[str, Any]]:
    """Deterministic checks: the cliche list and the word limit."""
    out: list[dict[str, Any]] = []
    for sentence in sentences:
        for code, pattern, opening_only, fallback in CLICHES:
            if opening_only and sentence.index > 1:
                continue
            if pattern.search(sentence.text):
                out.append(
                    {
                        "sentence_index": sentence.index,
                        "anchor": _anchor(sentence),
                        "criterion": "cliche",
                        "kind": "comment",
                        "text": fallback,
                        "code": f"cliche.{code}",
                        "vars": None,
                        "source": "rule",
                    }
                )
    if word_limit and word_count > word_limit:
        out.append(
            {
                "sentence_index": None,
                "anchor": None,
                "criterion": "word_limit",
                "kind": "comment",
                "text": f"This draft has {word_count} words; the limit is {word_limit}.",
                "code": "over_limit",
                "vars": {"count": word_count, "limit": word_limit},
                "source": "rule",
            }
        )
    return out


def coach_prompt(
    *,
    kind: str,
    program: str | None,
    prompt_text: str | None,
    word_limit: int | None,
    sentences: list[Sentence],
    language: str,
) -> str:
    numbered = "\n".join(f"[{s.index + 1}] {s.text}" for s in sentences[:MAX_SENTENCES])
    lang = "Vietnamese" if language == "vi" else "English"
    return (
        f"DOCUMENT TYPE: {kind}\n"
        f"TARGET PROGRAM: {program or 'not set'}\n"
        f"ESSAY PROMPT: {(prompt_text or 'none')[:2000]}\n"
        f"WORD LIMIT: {word_limit or 'none'}\n\n"
        f"RUBRIC (criterion keys):\n{_RUBRIC_GUIDE}\n\n"
        f"ESSAY (numbered sentences):\n{numbered}\n\n"
        f"Write every comment, note and question in {lang}.\n"
        "Reply with JSON of this exact shape:\n"
        '{"comments": [{"sentence": <sentence number>, "criterion": "<criterion key>", '
        '"kind": "comment|question", "text": "<at most 25 words>", '
        '"question": "<the same point as a question to the student, at most 25 words>"}],\n'
        ' "rubric": [{"criterion": "<criterion key>", "level": "strong|developing|missing", '
        '"note": "<at most 25 words>"}],\n'
        ' "questions": ["<a question the student should answer in the next draft>"]}\n'
        "At most 20 comments and 6 questions. Do not include any other keys."
    )


async def call_model(db: AsyncSession, prompt: str) -> Any:
    resp = await anthropic_client().messages.create(
        model=MODEL_NAME,
        max_tokens=MAX_TOKENS,
        system=COACH_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    await ai_gate.track_anthropic_usage(db, resp)
    return InterviewService._extract_json(InterviewService._extract_text(resp))
