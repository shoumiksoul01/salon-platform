"""Rules for the rule-based booking assistant. Pure functions, no database, no AI model.

Everything here is deterministic, so it is easy to test: the synonym table, the gender
rule, the part-of-day windows (Dhaka time) and the score that ranks shops.
"""

import unicodedata
from datetime import datetime

from app.slots import DHAKA

# ---------------------------------------------------------------------------
# Text and synonyms
# ---------------------------------------------------------------------------

# Each group is one kind of service. Any alias a customer types (English or Bengali)
# means the whole group. Aliases are written the way a person would type them.
SYNONYM_GROUPS: dict[str, tuple[str, ...]] = {
    "haircut": (
        "haircut", "hair cut", "cut", "চুল কাটা", "চুল কাটানো", "হেয়ারকাট", "হেয়ার কাট",
    ),
    "beard": (
        "beard", "beard trim", "দাড়ি", "দাড়ি ট্রিম", "দাড়ি ছাঁটা", "বিয়ার্ড",
    ),
    "shave": ("shave", "shaving", "শেভ", "সেভ", "কামানো"),
    "facial": ("facial", "ফেসিয়াল"),
    "hair colour": (
        "hair colour", "hair color", "colour", "color", "hair dye", "dye",
        "চুলের রং", "হেয়ার কালার", "কালার",
    ),
    "hair spa": ("hair spa", "spa", "হেয়ার স্পা", "স্পা"),
    "hair wash": ("hair wash", "wash", "shampoo", "হেয়ার ওয়াশ", "শ্যাম্পু"),
    "manicure": ("manicure", "ম্যানিকিউর"),
    "pedicure": ("pedicure", "পেডিকিউর", "প্যাডিকিউর"),
}


def normalize(text: str) -> str:
    """Lower-case, keep letters, marks and digits (Bengali vowel signs are marks), single spaces."""
    kept = []
    for ch in unicodedata.normalize("NFC", text).casefold():
        kept.append(ch if unicodedata.category(ch)[0] in "LMN" else " ")
    return " ".join("".join(kept).split())


def _compact(text: str) -> str:
    return normalize(text).replace(" ", "")


_ALIAS_TO_GROUP: dict[str, str] = {
    _compact(alias): group for group, aliases in SYNONYM_GROUPS.items() for alias in aliases
}


def service_terms(wanted: str) -> frozenset[str]:
    """The words to look for in service names for one thing the customer asked for.

    A known alias gives its whole group; anything else is searched as typed.
    """
    key = _compact(wanted)
    if not key:
        return frozenset()
    group = _ALIAS_TO_GROUP.get(key)
    if group is None:
        return frozenset({normalize(wanted)})
    return frozenset(normalize(alias) for alias in SYNONYM_GROUPS[group])


def service_matches(service_name: str, terms: frozenset[str]) -> bool:
    """True when the service name contains one of the terms.

    Long terms (4+ letters) may sit inside a word ("haircut" in "Men's Haircut", spaces
    ignored). Short terms must be a whole word, so "cut" does not match "cuticle care".
    """
    name_words = normalize(service_name).split()
    name_compact = "".join(name_words)
    for term in terms:
        term_compact = term.replace(" ", "")
        if not term_compact:
            continue
        if len(term_compact) >= 4:
            if term_compact in name_compact:
                return True
        elif term_compact in name_words:
            return True
    return False


# ---------------------------------------------------------------------------
# Gender
# ---------------------------------------------------------------------------

def gender_accepts(wanted: str | None, category: str) -> bool:
    """Does a shop or service of this category fit who the booking is for?

    men -> men and unisex, women -> women and unisex, unisex or not given -> anything.
    """
    if wanted in (None, "unisex"):
        return True
    return category in (wanted, "unisex")


def gender_fit(wanted: str | None, shop_category: str) -> float:
    """1.0 for an exact match (or when it does not matter), 0.5 for a unisex shop, 0 if it fails."""
    if wanted in (None, "unisex"):
        return 1.0
    if shop_category == wanted:
        return 1.0
    return 0.5 if shop_category == "unisex" else 0.0


# ---------------------------------------------------------------------------
# Part of the day (Dhaka time, inclusive minutes of the day)
# ---------------------------------------------------------------------------

PARTS_OF_DAY: dict[str, tuple[int, int] | None] = {
    "any": None,
    "morning": (9 * 60, 11 * 60 + 59),      # 09:00 to 11:59
    "afternoon": (12 * 60, 16 * 60 + 59),   # 12:00 to 16:59
    "evening": (17 * 60, 21 * 60),          # 17:00 to 21:00
}


def in_part_of_day(starts_at: datetime, part: str) -> bool:
    """Is this start time (any time zone) inside the part of the Dhaka day?"""
    window = PARTS_OF_DAY[part]
    if window is None:
        return True
    local = starts_at.astimezone(DHAKA)
    minute_of_day = local.hour * 60 + local.minute
    return window[0] <= minute_of_day <= window[1]


# ---------------------------------------------------------------------------
# Score
# ---------------------------------------------------------------------------

W_DISTANCE = 0.40
W_PRICE = 0.30
W_TIME = 0.20
W_GENDER = 0.10
FREE_START_CAP = 4  # more than this many free starts does not score higher
DISTANCE_SCALE_KM = 5.0


def score_shop(
    *,
    distance_km: float | None,
    total_poisha: int,
    cheapest_poisha: int,
    free_starts: int,
    gender: float,
) -> float:
    """Score from 0 to 1, higher is better. Ratings are not used on purpose.

    distance 40%, total price 30%, free-time fit 20%, gender fit 10%.
    When distance is None (no location or area given) its weight is 0 and the others
    are scaled up to sum to 1. cheapest_poisha is the lowest total among the candidates.
    """
    price = 1.0 if total_poisha <= 0 else min(1.0, cheapest_poisha / total_poisha)
    time_fit = min(max(free_starts, 0), FREE_START_CAP) / FREE_START_CAP
    parts = [(W_PRICE, price), (W_TIME, time_fit), (W_GENDER, gender)]
    if distance_km is not None:
        parts.append((W_DISTANCE, 1.0 / (1.0 + max(distance_km, 0.0) / DISTANCE_SCALE_KM)))
    total_weight = sum(weight for weight, _ in parts)
    return round(sum(weight * value for weight, value in parts) / total_weight, 6)


def sort_key(score: float, name: str, shop_id: object) -> tuple[float, str, str]:
    """Best first; equal scores break by shop name, then id, so the order never varies."""
    return (-score, name.casefold(), str(shop_id))
