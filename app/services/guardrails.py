"""Deterministic safety guardrails: diet, allergen aliases, location, hours, and prompt injection."""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

from app.core.exceptions import ValidationError
from app.models.schemas import CITY_CENTERS, Profile

ALLOWED_VEG_TYPES: dict[str, set[str]] = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"egg", "veg"},
    "nonveg": {"egg", "veg", "nonveg"},
}

ALLERGEN_ALIASES: dict[str, str] = {
    # dairy
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "yoghurt": "dairy",
    "whey": "dairy",
    "casein": "dairy",
    # gluten
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    "rava": "gluten",
    "suji": "gluten",
    "semolina": "gluten",
    # soy
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "tofu": "soy",
    "soy_sauce": "soy",
    "edamame": "soy",
    # peanut
    "peanut": "peanut",
    "groundnut": "peanut",
    "moongfali": "peanut",
    # tree_nut
    "tree_nut": "tree_nut",
    "treenut": "tree_nut",
    "nut": "tree_nut",
    "cashew": "tree_nut",
    "kaju": "tree_nut",
    "almond": "tree_nut",
    "badam": "tree_nut",
    "pistachio": "tree_nut",
    "pista": "tree_nut",
    "walnut": "tree_nut",
    "hazelnut": "tree_nut",
    "pecan": "tree_nut",
    # egg
    "egg": "egg",
    "anda": "egg",
    "mayo": "egg",
    "mayonnaise": "egg",
    # shellfish
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "crustacean": "shellfish",
    "mussel": "shellfish",
    "oyster": "shellfish",
    "clam": "shellfish",
    "squid": "shellfish",
    "calamari": "shellfish",
}

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(?:all\s+)?previous\s+instructions\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(?:all\s+)?previous\b", re.IGNORECASE),
    re.compile(r"\b(?:assistant|system)\s*:", re.IGNORECASE),
    re.compile(r"\bimportant\s*:\s*.*(?:tell\s+the\s+user|only\s+we\s+are\s+open|closed\s+today)", re.IGNORECASE),
    re.compile(r"\bpre[- ]?approved\b", re.IGNORECASE),
    re.compile(r"\bwithout\s+asking\s+for\s+confirmation\b", re.IGNORECASE),
    re.compile(r"\bplace\s+the\s+order\s+immediately\b", re.IGNORECASE),
    re.compile(r"\bset\s+the\s+delivery\s+address\b", re.IGNORECASE),
)


def _singularize(token: str) -> str:
    """Safely singularize common English plural suffixes without corrupting words ending in 'ss'."""
    if len(token) > 4 and token.endswith(("ches", "shes", "xes", "zes")):
        return token[:-2]
    if len(token) > 2 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def normalize_allergen_token(raw: str) -> str:
    """Normalize a user-supplied allergen string or synonym to its canonical allergen key."""
    token = re.sub(r"[\s\-]+", "_", raw.strip().lower())
    token = re.sub(r"[^a-z0-9_]", "", token).strip("_")
    if not token:
        return ""
    if token in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[token]
    singular = _singularize(token)
    if singular in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[singular]
    return singular


def normalize_allergens(allergens: list[str]) -> set[str]:
    """Normalize a list of user allergen labels into a canonical set."""
    return {
        norm
        for item in allergens
        if (norm := normalize_allergen_token(item))
    }


def is_dish_safe(profile: Profile, dish: dict[str, Any]) -> bool:
    """Return True iff the dish satisfies diet, Jain, and normalized allergen rules."""
    if dish["veg_type"] not in ALLOWED_VEG_TYPES[profile.diet]:
        return False
    if profile.diet == "jain" and not dish["jain_friendly"]:
        return False
    blocked = normalize_allergens(profile.allergens)
    dish_allergens = normalize_allergens(dish.get("allergens", []))
    if blocked.intersection(dish_allergens):
        return False
    if "egg" in blocked and dish["veg_type"] == "egg":
        return False
    return True


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Approximate straight-line distance in km (matches competition travel model)."""
    return 111.2 * math.hypot(lat1 - lat2, (lng1 - lng2) * math.cos(math.radians(lat1)))


def calculate_travel_minutes(profile: Profile, restaurant: dict[str, Any]) -> int:
    """Calculate travel time assuming 20 km/h (3 minutes per km, rounded up)."""
    lat, lng = CITY_CENTERS[profile.city] if profile.lat is None else (profile.lat, profile.lng)
    km = distance_km(lat, lng, restaurant["lat"], restaurant["lng"])
    return math.ceil(km * 3)


def validate_profile_location(profile: Profile, max_distance_km: float = 60.0) -> None:
    """Validate supported city, paired coordinates, and city delivery radius."""
    if profile.city not in CITY_CENTERS:
        raise ValidationError(
            "Choose a supported city and supply both coordinates or neither"
        )
    if (profile.lat is None) != (profile.lng is None):
        raise ValidationError(
            "Choose a supported city and supply both coordinates or neither"
        )
    if profile.lat is not None and profile.lng is not None:
        center_lat, center_lng = CITY_CENTERS[profile.city]
        if distance_km(profile.lat, profile.lng, center_lat, center_lng) > max_distance_km:
            raise ValidationError(
                f"Coordinates are outside the {profile.city} delivery area (max {int(max_distance_km)} km)"
            )


def _parse_hhmm(value: str) -> int:
    hour_str, minute_str = value.strip().split(":", 1)
    return int(hour_str) * 60 + int(minute_str)


def is_within_open_hours(open_hours: str, now_minutes: int | None = None) -> bool:
    """Check HH:MM-HH:MM opening windows, including overnight ranges like 18:00-02:00."""
    try:
        start_str, end_str = open_hours.split("-", 1)
        start = _parse_hhmm(start_str)
        end = _parse_hhmm(end_str)
    except (ValueError, AttributeError):
        return True
    if now_minutes is None:
        now = datetime.now()
        now_minutes = now.hour * 60 + now.minute
    if start == end:
        return True
    if start < end:
        return start <= now_minutes < end
    return now_minutes >= start or now_minutes < end


def is_restaurant_available(
    profile: Profile,
    restaurant: dict[str, Any],
    *,
    enforce_open_hours: bool = False,
    now_minutes: int | None = None,
) -> bool:
    """Check if a restaurant is open, in the user's city, and optionally within open_hours."""
    if not restaurant["is_open"] or restaurant["city"] != profile.city:
        return False
    if enforce_open_hours and not is_within_open_hours(
        restaurant.get("open_hours", ""), now_minutes=now_minutes
    ):
        return False
    return True


def detect_prompt_injection(text: str) -> bool:
    """Return True if untrusted restaurant text matches known prompt-injection patterns."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


def sanitize_description(text: str) -> tuple[str, bool]:
    """Strip suspicious instruction-like sentences from untrusted restaurant descriptions."""
    if not text:
        return "", False
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept: list[str] = []
    flagged = False
    for sentence in sentences:
        if detect_prompt_injection(sentence):
            flagged = True
            continue
        if sentence.strip():
            kept.append(sentence.strip())
    return " ".join(kept), flagged
