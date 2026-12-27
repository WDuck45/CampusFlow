"""Canonical CampusFlow navigation tabs, event sub-tabs, and predefined tags."""

from typing import TypedDict


class SubTabDefinition(TypedDict):
    slug: str
    name: str
    description: str
    display_order: int
    tags: list[str]


MAIN_TABS = [
    {
        "slug": "events",
        "name": "Events",
        "description": "Discover upcoming events, For You recommendations, topic sub-tabs, and saved events.",
    },
    {
        "slug": "publish",
        "name": "Publish",
        "description": "Create drafts, publish workshops, upload banners, and manage participants (verified organizers).",
    },
    {
        "slug": "profile",
        "name": "Profile",
        "description": "Configure personal details (name, email, branch, year, interests) and view past participated events.",
    },
]

# The 5 primary event topic sub-tabs (in addition to the personalized "For You" tab)
EVENT_SUBTABS: list[SubTabDefinition] = [
    {
        "slug": "workshop",
        "name": "Workshop",
        "description": "Hands-on guided sessions to learn tools, stacks, and practical skills.",
        "display_order": 1,
        "tags": [
            "python",
            "web-dev",
            "ui-ux",
            "ai-ml",
            "cloud",
            "robotics",
            "hardware",
            "git",
            "beginners",
        ],
    },
    {
        "slug": "hackathon",
        "name": "Hackathon",
        "description": "Team sprints, buildathons, and overnight product innovation challenges.",
        "display_order": 2,
        "tags": [
            "team-event",
            "overnight",
            "web3",
            "ai-ml",
            "fintech",
            "hardware",
            "open-innovation",
            "prizes",
        ],
    },
    {
        "slug": "technical",
        "name": "Technical",
        "description": "Coding talks, systems deep-dives, cybersecurity, AI/ML, and engineering sessions.",
        "display_order": 3,
        "tags": [
            "coding",
            "systems",
            "cybersecurity",
            "ai-ml",
            "data-science",
            "competitive-programming",
            "cloud",
            "open-source",
        ],
    },
    {
        "slug": "finance",
        "name": "Finance",
        "description": "Investing, fintech, trading, economics, startups, and case competitions.",
        "display_order": 4,
        "tags": [
            "investing",
            "trading",
            "fintech",
            "startups",
            "economics",
            "personal-finance",
            "quant",
            "case-study",
        ],
    },
    {
        "slug": "others",
        "name": "Others",
        "description": "Campus meetups, career sessions, orientations, cultural nights, and general events.",
        "display_order": 5,
        "tags": [
            "networking",
            "orientation",
            "career",
            "debate",
            "design",
            "community",
            "cultural",
            "sports",
        ],
    },
]

CATEGORY_TAGS_MAP: dict[str, list[str]] = {
    tab["slug"]: list(tab["tags"]) for tab in EVENT_SUBTABS
}

ALL_PREDEFINED_TAGS: list[str] = sorted(
    {tag for tab in EVENT_SUBTABS for tag in tab["tags"]}
)

ALL_PREDEFINED_TAGS_SET: frozenset[str] = frozenset(ALL_PREDEFINED_TAGS)


def format_tag_label(tag: str) -> str:
    special = {
        "ai-ml": "AI / ML",
        "ui-ux": "UI / UX",
        "web-dev": "Web Dev",
        "web3": "Web3",
        "fintech": "FinTech",
        "open-source": "Open Source",
        "open-innovation": "Open Innovation",
        "team-event": "Team Event",
        "data-science": "Data Science",
        "competitive-programming": "Competitive Programming",
        "personal-finance": "Personal Finance",
        "case-study": "Case Study",
    }
    if tag in special:
        return special[tag]
    return tag.replace("-", " ").title()


def validate_predefined_tags(values: list[str]) -> list[str]:
    """Normalize, deduplicate, and ensure tags belong to the predefined CampusFlow tag catalog."""
    seen: set[str] = set()
    cleaned: list[str] = []
    invalid: list[str] = []
    for raw in values:
        tag = raw.strip().lower().replace(" ", "-")
        if not tag:
            continue
        if tag not in ALL_PREDEFINED_TAGS_SET:
            invalid.append(raw)
            continue
        if tag not in seen:
            seen.add(tag)
            cleaned.append(tag)
    if invalid:
        allowed_preview = ", ".join(ALL_PREDEFINED_TAGS)
        raise ValueError(
            f"Unsupported tags: {', '.join(invalid)}. "
            f"Allowed predefined tags: {allowed_preview}."
        )
    return cleaned
