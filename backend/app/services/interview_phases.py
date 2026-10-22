"""Interview phase definitions per track.

Phases are content-only metadata (instructions, time estimates, rubric hints)
kept in code rather than the DB because they evolve with prompt engineering
faster than the schema. The DB stores only `phase_key` to link answers back.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Phase:
    key: str
    label: str
    minutes: int
    instructions: str
    rubric: list[str]
    helper_lesson_slug: str | None = None  # link into the curriculum


# ── Coding patterns (data structures + algorithms) ────────────────────────────

CODING_PHASES: tuple[Phase, ...] = (
    Phase(
        key="clarify",
        label="Clarify Requirements",
        minutes=3,
        instructions=(
            "Restate the problem in your own words. State the inputs, outputs, "
            "constraints, and at least one example you and the interviewer agree on. "
            "Ask any clarifying questions you would in a real interview."
        ),
        rubric=[
            "Restates the problem accurately",
            "Lists explicit input and output types",
            "Calls out one ambiguous edge case",
            "Confirms expected scale (n size, value ranges)",
        ],
    ),
    Phase(
        key="approach",
        label="Plan an Approach",
        minutes=7,
        instructions=(
            "Describe your approach in plain English BEFORE writing code. "
            "Identify the underlying pattern (two pointers, sliding window, hashing, "
            "DP, etc), justify why it works, and give the time + space complexity."
        ),
        rubric=[
            "Names the underlying pattern correctly",
            "Explains why the approach is correct in 2 to 4 sentences",
            "States Big-O time and space",
            "Considers at least one alternative and explains the tradeoff",
        ],
    ),
    Phase(
        key="code",
        label="Write the Solution",
        minutes=20,
        instructions=(
            "Implement your solution in Python (or your preferred language). "
            "Keep it readable: meaningful variable names, small helper functions if "
            "needed, comments for the non-obvious parts."
        ),
        rubric=[
            "Compiles and runs on the stated examples",
            "Matches the approach explained in the previous phase",
            "Uses idiomatic Python (no off-by-one or stray prints)",
            "Handles the obvious edge cases (empty, single, duplicates)",
        ],
    ),
    Phase(
        key="test",
        label="Test & Edge Cases",
        minutes=5,
        instructions=(
            "Walk through your solution with the example inputs, plus at least two "
            "edge cases (empty input, single element, all duplicates, max size). "
            "Show the trace, not just the final answer."
        ),
        rubric=[
            "Walks the algorithm step by step on a small example",
            "Exercises at least two non-trivial edge cases",
            "Catches any bug found and fixes it in place",
        ],
    ),
)

# ── System design ─────────────────────────────────────────────────────────────

SYSTEM_DESIGN_PHASES: tuple[Phase, ...] = (
    Phase(
        key="requirements",
        label="Requirements",
        minutes=5,
        instructions=(
            "List functional requirements (what the system must do), non-functional "
            "requirements (latency, throughput, availability, consistency), and the "
            "capacity assumptions (DAU, QPS, storage growth per year)."
        ),
        rubric=[
            "Functional requirements scoped to a 45-minute interview",
            "At least 3 non-functional requirements with concrete numbers",
            "Capacity estimation back-of-envelope numbers",
        ],
    ),
    Phase(
        key="entities",
        label="Core Entities & API",
        minutes=7,
        instructions=(
            "Define the core entities (User, Post, Order, etc) and the public API. "
            "Show the API as REST or gRPC method signatures with the auth / rate-limit "
            "considerations."
        ),
        rubric=[
            "Entities have the fields needed to satisfy the requirements",
            "API endpoints map cleanly to user actions",
            "Pagination, idempotency, and auth called out where needed",
        ],
    ),
    Phase(
        key="high_level",
        label="High-Level Design",
        minutes=15,
        instructions=(
            "Draw the high-level component diagram in text or ASCII (load balancer, "
            "stateless app servers, primary data store, cache, queue, CDN). For each "
            "component justify why it is needed."
        ),
        rubric=[
            "Components are minimal but sufficient for the requirements",
            "Data flow is clear (write path and read path)",
            "Storage choice is justified (SQL vs NoSQL vs blob)",
        ],
    ),
    Phase(
        key="deep_dives",
        label="Deep Dives",
        minutes=13,
        instructions=(
            "Pick 1 to 3 areas to deep-dive: sharding strategy, hot-key handling, "
            "consistency model, cache invalidation, or failure scenarios. Show "
            "concrete numbers and tradeoffs."
        ),
        rubric=[
            "Identifies the most interesting bottleneck for this design",
            "Proposes a concrete mitigation with numbers",
            "Acknowledges remaining risk and how to monitor it",
        ],
    ),
)


# ── Behavioral ────────────────────────────────────────────────────────────────

BEHAVIORAL_PHASES: tuple[Phase, ...] = (
    Phase(
        key="story",
        label="Tell the Story (STAR)",
        minutes=4,
        instructions=(
            "Tell the story in STAR format: Situation, Task, Action, Result. Aim for "
            "90 to 120 seconds, use 'I' not 'we', and end with a quantified result."
        ),
        rubric=[
            "Situation set in one sentence",
            "Specific actions YOU took, not the team",
            "Result is quantified (percent, dollars, latency, etc)",
            "Story stays under 2 minutes",
        ],
    ),
    Phase(
        key="probe",
        label="Answer Probe Questions",
        minutes=4,
        instructions=(
            "The interviewer will ask 1 to 2 follow-up questions. Answer each in 30 "
            "to 60 seconds. Be specific about the tradeoff you made and the lesson "
            "you took away."
        ),
        rubric=[
            "Answers stay on-topic",
            "Demonstrates ownership of the tradeoff",
            "Closes with what you learned",
        ],
    ),
    Phase(
        key="reflect",
        label="Reflect",
        minutes=2,
        instructions=(
            "Briefly reflect on what you would do differently and what this story "
            "tells the interviewer about your engineering values."
        ),
        rubric=[
            "Names a specific lesson learned",
            "Connects the lesson to engineering values (ownership, bias for action)",
        ],
    ),
)


# ── Graduate admissions (PhD, Master's and scholarship interviews) ───────────

PHD_FACULTY_PHASES: tuple[Phase, ...] = (
    Phase(
        key="research_pitch",
        label="Research Pitch",
        minutes=3,
        instructions=(
            "Give a 60-second pitch of your research interest: the question, why it "
            "matters, what you have already done on it, and what you want to work on next "
            "in this lab."
        ),
        rubric=[
            "States one clear research question, not a broad field",
            "Explains why the question matters in one or two sentences",
            "Connects the question to work you have actually done",
            "Stays within about a minute",
        ],
    ),
    Phase(
        key="project_deep_dive",
        label="Project Deep Dive",
        minutes=8,
        instructions=(
            "Walk through one project in depth: the problem, your specific contribution, "
            "one decision you made and why, something that failed, and what you would do "
            "differently now."
        ),
        rubric=[
            "Separates your own contribution from the team's",
            "Explains the reasoning behind a key technical decision",
            "Describes a failure or dead end honestly and what it taught you",
            "Can go one level deeper on methods when probed",
        ],
    ),
    Phase(
        key="lab_fit",
        label="Why This Lab",
        minutes=5,
        instructions=(
            "Explain why this lab and advisor: refer to one or two of the faculty member's "
            "recent papers by topic, and say how your skills and interests could contribute "
            "to that line of work."
        ),
        rubric=[
            "Names specific recent work rather than the lab's general area",
            "Links your experience to the lab's methods or questions",
            "Shows realistic expectations about what a first-year student does",
        ],
    ),
    Phase(
        key="your_questions",
        label="Your Questions",
        minutes=3,
        instructions=(
            "Ask the questions you would ask the professor: funding and its length, "
            "mentoring style, lab culture, expectations for students, and where past "
            "students went."
        ),
        rubric=[
            "Asks about funding and how long it is guaranteed",
            "Asks about mentoring and lab culture, not only logistics",
            "Questions show you researched the lab beforehand",
        ],
    ),
)

MASTERS_ADMISSIONS_PHASES: tuple[Phase, ...] = (
    Phase(
        key="career_story",
        label="Career Story",
        minutes=4,
        instructions=(
            "Tell your path so far in about two minutes: what you studied or worked on, "
            "the moment your goal became clear, and the career this degree prepares you for."
        ),
        rubric=[
            "Story is chronological and brief",
            "Names a concrete career goal",
            "Explains why a Master's is the right next step now",
        ],
    ),
    Phase(
        key="why_program",
        label="Why This Program",
        minutes=4,
        instructions=(
            "Explain why this program specifically: courses, faculty, projects, internships "
            "or location that matter for your goal. Avoid rankings and general praise."
        ),
        rubric=[
            "Names specific courses, labs or opportunities",
            "Connects each one to the stated goal",
            "Avoids generic praise of rankings or reputation",
        ],
    ),
    Phase(
        key="technical_basics",
        label="Technical Basics",
        minutes=6,
        instructions=(
            "Explain one technical concept or project from your background so a faculty "
            "member outside your specialty could follow it, then answer a follow-up on it."
        ),
        rubric=[
            "Explanation is accurate and clearly structured",
            "Uses an example to make the idea concrete",
            "Handles the follow-up without bluffing",
        ],
    ),
    Phase(
        key="closing_questions",
        label="Your Questions",
        minutes=2,
        instructions=(
            "Ask one or two questions about the program, such as career support, "
            "internship timing or project options."
        ),
        rubric=[
            "Questions are specific to this program",
            "Questions are not answered on the program website",
        ],
    ),
)

SCHOLARSHIP_PANEL_PHASES: tuple[Phase, ...] = (
    Phase(
        key="leadership",
        label="Leadership Evidence",
        minutes=4,
        instructions=(
            "Describe a time you led people or an initiative, in STAR format: the situation, "
            "your task, the actions you personally took, and a measurable result."
        ),
        rubric=[
            "Shows initiative rather than a formal title",
            "Actions are yours, not the group's",
            "Result is concrete and, where possible, measured",
        ],
    ),
    Phase(
        key="study_plan",
        label="Study Plan",
        minutes=4,
        instructions=(
            "Explain your study plan: the program, why that program and country, and how "
            "the courses or research build the skills you need."
        ),
        rubric=[
            "Program choice is specific and justified",
            "Links courses or research to skills needed for the goal",
            "Plan is realistic for the scholarship's duration",
        ],
    ),
    Phase(
        key="impact_plan",
        label="Impact Plan",
        minutes=4,
        instructions=(
            "Describe how you will use the degree after you return: the problem you want "
            "to work on at home, the organisation or role, and the first steps you will take."
        ),
        rubric=[
            "Names a specific problem and who it affects",
            "Describes realistic first steps, not only a long-term vision",
            "Connects the impact to the scholarship's goals",
        ],
    ),
    Phase(
        key="panel_challenge",
        label="Panel Challenge",
        minutes=3,
        instructions=(
            "Answer a challenge question from the panel, for example a trade-off in your plan "
            "or what you would do if your plan failed. Stay calm and concrete."
        ),
        rubric=[
            "Acknowledges the weakness or trade-off directly",
            "Gives a concrete fallback or mitigation",
            "Keeps the answer concise",
        ],
    ),
)


# ── Track to phase mapping ────────────────────────────────────────────────────

PHASES_BY_TRACK: dict[str, tuple[Phase, ...]] = {
    "swe-coding-patterns": CODING_PHASES,
    "swe-coding": CODING_PHASES,
    "swe-system-design": SYSTEM_DESIGN_PHASES,
    "swe-behavioral": BEHAVIORAL_PHASES,
    "pm-behavioral": BEHAVIORAL_PHASES,
    "ds-ml": CODING_PHASES,
    "pathwise-swe-2026": CODING_PHASES,
    "phd-faculty": PHD_FACULTY_PHASES,
    "masters-admissions": MASTERS_ADMISSIONS_PHASES,
    "scholarship-panel": SCHOLARSHIP_PANEL_PHASES,
}


def phases_for_track(track_slug: str) -> tuple[Phase, ...]:
    return PHASES_BY_TRACK.get(track_slug, CODING_PHASES)


# Who the model plays for admissions tracks; other tracks keep the engineering interviewer.
_INTERVIEWERS: dict[str, str] = {
    "phd-faculty": "a professor interviewing a PhD applicant for their research group",
    "masters-admissions": "a graduate admissions committee member interviewing a "
    "Master's applicant",
    "scholarship-panel": "a member of a competitive scholarship selection panel",
}


def interviewer_for_track(track_slug: str) -> str | None:
    return _INTERVIEWERS.get(track_slug)


def find_phase(track_slug: str, phase_key: str) -> Phase | None:
    for phase in phases_for_track(track_slug):
        if phase.key == phase_key:
            return phase
    return None


def next_phase_key(track_slug: str, current_phase_key: str | None) -> str | None:
    phases = phases_for_track(track_slug)
    if current_phase_key is None:
        return phases[0].key if phases else None
    for i, phase in enumerate(phases):
        if phase.key == current_phase_key and i + 1 < len(phases):
            return phases[i + 1].key
    return None
