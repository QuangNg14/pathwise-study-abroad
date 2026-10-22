"""Recommended resources and resource link health

Revision: 039
Create Date: 2026-10-15

Adds to resources:
* stage: where a recommended resource fits in a prep plan (foundations, practice, mock,
  community).
* is_affiliate: the URL is an affiliate link and must be labeled and marked rel="sponsored".
* last_verified_at: the last time the link checker reached the URL.
* hidden_at / hidden_reason: a hidden row is not served. The link checker hides rows whose URL
  is dead (hidden_reason = 'dead_link') and shows them again once the URL recovers.

Seeds the outbound "Recommended resources" list (resource_type = 'recommended'); career_tracks
holds the profession. Existing slugs are left untouched, so a re-run keeps later edits.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "039"
down_revision: str | None = "038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_COLUMNS = """
ALTER TABLE resources
    ADD COLUMN IF NOT EXISTS stage VARCHAR(40) NULL,
    ADD COLUMN IF NOT EXISTS is_affiliate BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS last_verified_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS hidden_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS hidden_reason VARCHAR(40) NULL
"""
DROP_COLUMNS = """
ALTER TABLE resources
    DROP COLUMN IF EXISTS hidden_reason,
    DROP COLUMN IF EXISTS hidden_at,
    DROP COLUMN IF EXISTS last_verified_at,
    DROP COLUMN IF EXISTS is_affiliate,
    DROP COLUMN IF EXISTS stage
"""
INSERT_RECOMMENDED = """
INSERT INTO resources (
    slug, resource_type, title, organization, description, career_tracks, url, stage,
    tags, is_remote, is_cap_exempt, sponsors_h1b, is_affiliate
)
VALUES (
    :slug, 'recommended', :title, :title, :description,
    CAST(:career_tracks AS jsonb), :url, :stage, CAST(:tags AS jsonb), false, false, false, false
)
ON CONFLICT (slug) DO NOTHING
"""
DELETE_RECOMMENDED = "DELETE FROM resources WHERE resource_type = 'recommended'"

# (profession, stage, slug, title, url, description, tags)
RECOMMENDED: list[tuple[str, str, str, str, str, str, list[str]]] = [
    (
        "tech", "foundations", "rec-tech-neetcode", "NeetCode", "https://neetcode.io/",
        "A topic-by-topic roadmap of data structures and algorithms with video walkthroughs. "
        "Use it to set a study order before you start practicing in volume.",
        [],
    ),
    (
        "tech", "foundations", "rec-tech-geeksforgeeks", "GeeksforGeeks",
        "https://www.geeksforgeeks.org/",
        "Free written explanations of data structures, algorithms and CS fundamentals. A "
        "quick reference when a concept does not click.",
        [],
    ),
    (
        "tech", "practice", "rec-tech-leetcode", "LeetCode", "https://leetcode.com/",
        "The largest public bank of coding problems, plus timed contests. Company-tagged "
        "lists need a paid plan; the free set is enough for most candidates.",
        [],
    ),
    (
        "tech", "practice", "rec-tech-datalemur", "DataLemur", "https://datalemur.com/",
        "SQL, statistics and product-sense questions aimed at data analyst and data "
        "scientist interviews.",
        ["data"],
    ),
    (
        "tech", "practice", "rec-tech-stratascratch", "StrataScratch",
        "https://www.stratascratch.com/",
        "SQL and Python questions for data roles that run in the browser, with a free "
        "starter set.",
        ["data"],
    ),
    (
        "tech", "practice", "rec-tech-hellointerview", "Hello Interview",
        "https://www.hellointerview.com/",
        "System design and object-oriented design walkthroughs for mid-level and senior "
        "engineering loops.",
        ["system-design"],
    ),
    (
        "tech", "mock", "rec-tech-aced", "Aced", "https://www.aced.io/",
        "Peer mock interviews and courses for software, product and data roles. The free "
        "tier includes a few peer sessions a month.",
        [],
    ),
    (
        "tech", "mock", "rec-tech-interviewing-io", "interviewing.io", "https://interviewing.io/",
        "Anonymous mock interviews with working engineers. Best once you have the basics "
        "down and want realistic pressure.",
        [],
    ),
    (
        "tech", "community", "rec-tech-blind", "Blind", "https://www.teamblind.com/",
        "Anonymous professional community, mostly useful for compensation and offer "
        "comparisons. Treat posts as anecdotes, not facts.",
        [],
    ),
    (
        "tech", "community", "rec-tech-reddit-cscq", "r/cscareerquestions",
        "https://www.reddit.com/r/cscareerquestions/",
        "Large discussion forum on the software job market, interview loops and offers.",
        [],
    ),
    (
        "finance", "foundations", "rec-fin-investopedia", "Investopedia",
        "https://www.investopedia.com/",
        "Free definitions and explainers for finance and accounting terms. Keep it open "
        "while you drill technical questions.",
        [],
    ),
    (
        "finance", "foundations", "rec-fin-mergers-inquisitions", "Mergers & Inquisitions",
        "https://mergersandinquisitions.com/400-questions-investment-banking/",
        "A free investment banking question guide (email sign-up) covering accounting, "
        "valuation, deal and fit questions. A solid first pass.",
        ["investment-banking"],
    ),
    (
        "finance", "practice", "rec-fin-biws", "Breaking Into Wall Street",
        "https://breakingintowallstreet.com/investment-banking-interview-guide/",
        "Paid, video-based interview course that goes deeper on the same technical areas, "
        "with worked models.",
        ["investment-banking"],
    ),
    (
        "finance", "practice", "rec-fin-wall-street-prep", "Wall Street Prep",
        "https://www.wallstreetprep.com/self-study-programs/the-red-book/",
        "Paid written question bank with explanations across banking, private equity and "
        "capital markets.",
        ["investment-banking", "private-equity"],
    ),
    (
        "finance", "community", "rec-fin-wso", "Wall Street Oasis",
        "https://www.wallstreetoasis.com/",
        "Finance forums and a crowdsourced company database with interview reports. Paid "
        "mentors also run mock interviews.",
        [],
    ),
    (
        "finance", "community", "rec-fin-reddit", "r/FinancialCareers",
        "https://www.reddit.com/r/FinancialCareers/",
        "Discussion forum on finance recruiting timelines, networking and interviews.",
        [],
    ),
    (
        "consulting", "foundations", "rec-con-mckinsey", "McKinsey: interviewing",
        "https://www.mckinsey.com/careers/interviewing",
        "The firm's own description of its interview process, problem-solving assessment "
        "and case format. Read it before any third-party material.",
        [],
    ),
    (
        "consulting", "foundations", "rec-con-bcg", "BCG: case interview preparation",
        "https://careers.bcg.com/global/en/case-interview-preparation",
        "BCG's official case interview guidance, with practice cases and tips from its "
        "recruiters.",
        [],
    ),
    (
        "consulting", "foundations", "rec-con-bain", "Bain: case interview",
        "https://www.bain.com/careers/hiring-process/case-interview/",
        "Bain's official explanation of its interviewer-led case format, with a sample "
        "case.",
        [],
    ),
    (
        "consulting", "practice", "rec-con-hacking-the-case", "Hacking the Case Interview",
        "https://www.hackingthecaseinterview.com/",
        "Free guides and a paid course on case structure, case math and firm-specific "
        "formats.",
        [],
    ),
    (
        "consulting", "practice", "rec-con-my-consulting-offer", "My Consulting Offer",
        "https://www.myconsultingoffer.org/",
        "Case interview training program with a large case library and optional 1:1 "
        "coaching.",
        [],
    ),
    (
        "consulting", "practice", "rec-con-casecoach", "CaseCoach", "https://www.casecoach.com/",
        "Video courses, practice cases and drills, plus paid sessions with former "
        "consultants.",
        [],
    ),
    (
        "consulting", "mock", "rec-con-preplounge", "PrepLounge", "https://www.preplounge.com/en",
        "Find other candidates for free peer case practice. Also has a case library and "
        "paid coaches.",
        [],
    ),
    (
        "consulting", "community", "rec-con-reddit", "r/consulting",
        "https://www.reddit.com/r/consulting/",
        "Discussion forum for working consultants and candidates.",
        [],
    ),
    (
        "marketing", "practice", "rec-mkt-rocketblocks", "RocketBlocks",
        "https://www.rocketblocks.me/product-marketing.php",
        "Drills and sample answers for product marketing, strategy and growth interviews.",
        [],
    ),
    (
        "marketing", "mock", "rec-mkt-huru", "Huru", "https://huru.ai/",
        "AI mock interview app that builds questions from a job description. Works for most "
        "roles, not only marketing.",
        [],
    ),
    (
        "general", "foundations", "rec-gen-big-interview", "Big Interview",
        "https://www.biginterview.com/",
        "Video lessons and recorded practice for behavioral interviews. Many universities "
        "give students free access, so check your career center first.",
        ["behavioral"],
    ),
    (
        "general", "foundations", "rec-gen-vault", "Vault", "https://www.vault.com/",
        "Employer rankings and industry guides. Often free through a university career "
        "center.",
        [],
    ),
    (
        "general", "mock", "rec-gen-yoodli", "Yoodli", "https://yoodli.ai/",
        "AI speaking coach that gives feedback on pace, filler words and structure while you "
        "rehearse answers out loud.",
        ["behavioral"],
    ),
]


def upgrade() -> None:
    op.execute(sa.text(ADD_COLUMNS))
    insert = sa.text(INSERT_RECOMMENDED)
    for profession, stage, slug, title, url, description, tags in RECOMMENDED:
        op.execute(
            insert.bindparams(
                slug=slug,
                title=title,
                description=description,
                career_tracks=json.dumps([profession]),
                url=url,
                stage=stage,
                tags=json.dumps(tags),
            )
        )


def downgrade() -> None:
    op.execute(sa.text(DELETE_RECOMMENDED))
    op.execute(sa.text(DROP_COLUMNS))
