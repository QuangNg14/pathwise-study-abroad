"""Seed the AI@Work course track (slug "ai-work") from backend/data/ai_work.

Idempotent upserts: the track by slug, modules by (track_id, slug), lessons by (module_id,
slug), and labs (practice_problems with a rubric_id) by a stable id derived from the lab key.
Lessons and labs inherit is_free from their module. New lessons and labs land pending; approved
ones are never overwritten (reset them with scripts/review_content.py to refresh).

    uv run python scripts/seed_ai_work_track.py --dry-run   # validate and print, no database
    uv run python scripts/seed_ai_work_track.py             # upsert into DATABASE_URL_DIRECT
"""

import argparse
import asyncio
import json
import os
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.grading import current_rubric

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "ai_work"
LAB_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://pathwiseprep.com/learn/ai-work/labs")
DIFFICULTIES = {"easy", "medium", "hard"}
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")
# Copy rules: no em dashes and no emoji in learner-facing content.
FORBIDDEN = re.compile("[\u2014\U0001f300-\U0001faff\u2600-\u27bf]")


@dataclass
class Lesson:
    slug: str
    title: str
    minutes: int
    content: str


@dataclass
class Module:
    slug: str
    title: str
    description: str
    is_free: bool
    lessons: list[Lesson] = field(default_factory=list)

    @property
    def minutes(self) -> int:
        return sum(lesson.minutes for lesson in self.lessons)


@dataclass
class Lab:
    key: str
    module: str
    title: str
    description: str
    difficulty: str
    rubric_id: str
    hints: list[str]
    is_free: bool

    @property
    def id(self) -> uuid.UUID:
        return lab_id(self.key)


@dataclass
class Course:
    track: dict
    modules: list[Module]
    labs: list[Lab]


def lab_id(key: str) -> uuid.UUID:
    return uuid.uuid5(LAB_NAMESPACE, key)


def _read(data_dir: Path, rel: str) -> str:
    path = (data_dir / rel).resolve()
    if data_dir.resolve() not in path.parents:
        raise ValueError(f"{rel}: outside the content directory")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"{rel}: empty")
    return text


def _check_copy(where: str, *texts: str) -> None:
    for text in texts:
        if FORBIDDEN.search(text):
            raise ValueError(f"{where}: em dash or emoji in content")


def load_course(data_dir: Path = DATA_DIR) -> Course:
    """Read and validate the course content; raises ValueError on any problem."""
    raw = json.loads((data_dir / "course.json").read_text(encoding="utf-8"))
    track = raw["track"]
    if track["slug"] != "ai-work" or track["career_track"] != "ai_work":
        raise ValueError("track must be slug 'ai-work' with career_track 'ai_work'")
    _check_copy("track", track["title"], track["description"])

    modules: list[Module] = []
    lesson_slugs: set[str] = set()
    for m in raw["modules"]:
        if not SLUG.match(m["slug"]):
            raise ValueError(f"module {m['slug']!r}: invalid slug")
        module = Module(m["slug"], m["title"], m["description"], bool(m["is_free"]))
        _check_copy(module.slug, module.title, module.description)
        for item in m["lessons"]:
            slug = item["slug"]
            if not SLUG.match(slug) or slug in lesson_slugs:
                raise ValueError(f"lesson {slug!r}: invalid or duplicate slug")
            lesson_slugs.add(slug)
            content = _read(data_dir, item["file"])
            _check_copy(slug, item["title"], content)
            module.lessons.append(Lesson(slug, item["title"], int(item["minutes"]), content))
        if not module.lessons:
            raise ValueError(f"module {module.slug!r}: no lessons")
        modules.append(module)
    if len({m.slug for m in modules}) != len(modules):
        raise ValueError("duplicate module slug")

    by_slug = {m.slug: m for m in modules}
    labs: list[Lab] = []
    for item in raw["labs"]:
        module = by_slug.get(item["module"])
        if module is None:
            raise ValueError(f"lab {item['key']!r}: unknown module {item['module']!r}")
        if current_rubric(item["rubric_id"]) is None:
            raise ValueError(f"lab {item['key']!r}: unknown rubric {item['rubric_id']!r}")
        if item["difficulty"] not in DIFFICULTIES:
            raise ValueError(f"lab {item['key']!r}: invalid difficulty")
        description = _read(data_dir, item["file"])
        hints = [str(h) for h in item.get("hints", [])]
        _check_copy(item["key"], item["title"], description, *hints)
        labs.append(
            Lab(
                key=item["key"],
                module=module.slug,
                title=item["title"],
                description=description,
                difficulty=item["difficulty"],
                rubric_id=item["rubric_id"],
                hints=hints,
                is_free=module.is_free,
            )
        )
    if len({lab.key for lab in labs}) != len(labs):
        raise ValueError("duplicate lab key")
    return Course(track=track, modules=modules, labs=labs)


def summary(course: Course) -> str:
    lines = [f"track {course.track['slug']} ({course.track['career_track']})"]
    for module in course.modules:
        access = "free" if module.is_free else "pro or pass"
        lines.append(
            f"  module {module.slug}: {len(module.lessons)} lessons, {module.minutes} min, {access}"
        )
    for lab in course.labs:
        access = "free" if lab.is_free else "pro or pass"
        lines.append(f"  lab {lab.key} [{lab.rubric_id}, {lab.difficulty}, {access}] {lab.id}")
    return "\n".join(lines)


async def upsert(conn, course: Course) -> None:
    track = course.track
    track_id = await conn.fetchval(
        """
        INSERT INTO learning_tracks (slug, title, description, icon, "order", career_track, is_active)
        VALUES ($1, $2, $3, $4, $5, 'ai_work', true)
        ON CONFLICT (slug) DO UPDATE SET
          title = EXCLUDED.title, description = EXCLUDED.description, icon = EXCLUDED.icon,
          "order" = EXCLUDED."order", career_track = 'ai_work'
        RETURNING id
        """,
        track["slug"],
        track["title"],
        track["description"],
        track.get("icon"),
        int(track["order"]),
    )
    for mi, module in enumerate(course.modules):
        module_id = await conn.fetchval(
            """
            INSERT INTO learning_modules (track_id, title, slug, description, "order", is_free, estimated_minutes)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (track_id, slug) DO UPDATE SET
              title = EXCLUDED.title, description = EXCLUDED.description, "order" = EXCLUDED."order",
              is_free = EXCLUDED.is_free, estimated_minutes = EXCLUDED.estimated_minutes
            RETURNING id
            """,
            track_id,
            module.title,
            module.slug,
            module.description,
            mi,
            module.is_free,
            module.minutes,
        )
        for li, lesson in enumerate(module.lessons):
            await conn.execute(
                """
                INSERT INTO learning_lessons (module_id, title, slug, content, "order", is_free, estimated_minutes)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                ON CONFLICT (module_id, slug) DO UPDATE SET
                  title = EXCLUDED.title, content = EXCLUDED.content, "order" = EXCLUDED."order",
                  is_free = EXCLUDED.is_free, estimated_minutes = EXCLUDED.estimated_minutes
                WHERE learning_lessons.review_status <> 'approved'
                """,
                module_id,
                lesson.title,
                lesson.slug,
                lesson.content,
                li,
                module.is_free,
                lesson.minutes,
            )
    for lab in course.labs:
        await conn.execute(
            """
            INSERT INTO practice_problems
              (id, track_id, title, description, difficulty, category, hints, is_free,
               content_origin, rubric_id)
            VALUES ($1, $2, $3, $4, $5::difficulty_level, 'ai_lab', $6::jsonb, $7, 'original', $8)
            ON CONFLICT (id) DO UPDATE SET
              track_id = EXCLUDED.track_id, title = EXCLUDED.title,
              description = EXCLUDED.description, difficulty = EXCLUDED.difficulty,
              category = EXCLUDED.category, hints = EXCLUDED.hints, is_free = EXCLUDED.is_free,
              rubric_id = EXCLUDED.rubric_id
            WHERE practice_problems.review_status <> 'approved'
            """,
            lab.id,
            track_id,
            lab.title,
            lab.description,
            lab.difficulty,
            json.dumps(lab.hints, ensure_ascii=False),
            lab.is_free,
            lab.rubric_id,
        )


async def _run(course: Course) -> None:
    import asyncpg
    from dotenv import load_dotenv

    from app.database_ssl import asyncpg_ssl_context

    load_dotenv(".env")
    raw = re.sub(r"^postgresql\+\w+://", "postgresql://", os.environ["DATABASE_URL_DIRECT"])
    parts = urlsplit(raw)
    dsn = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    # DATABASE_SSL=false (local Postgres without TLS) connects in plain text, as the app does.
    use_ssl = os.environ.get("DATABASE_SSL", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }
    ctx = asyncpg_ssl_context(os.environ.get("DATABASE_SSL_ROOT_CERT", "")) if use_ssl else False
    conn = await asyncpg.connect(dsn, ssl=ctx, timeout=60)
    try:
        async with conn.transaction():
            await upsert(conn, course)
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="validate and print, no database")
    args = parser.parse_args(argv)
    course = load_course()
    print(summary(course))
    if args.dry_run:
        print("dry run: nothing written")
        return 0
    asyncio.run(_run(course))
    print("ai-work track seeded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
