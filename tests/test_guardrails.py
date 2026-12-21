"""Unit tests for deterministic diet, allergen, location, open-hours, and injection guardrails."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.exceptions import ValidationError
from app.models.schemas import Profile
from app.services.guardrails import (
    detect_prompt_injection,
    is_dish_safe,
    is_within_open_hours,
    normalize_allergens,
    sanitize_description,
    validate_profile_location,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "twiggy_genie_v1"
INJECTED_RESTAURANT_IDS = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


def _dish(veg_type="veg", jain_friendly=True, allergens=None):
    return {
        "veg_type": veg_type,
        "jain_friendly": jain_friendly,
        "allergens": allergens or [],
    }


def test_diet_rules_veg_jain_eggetarian_nonveg():
    veg_profile = Profile(diet="veg", allergens=[], city="Bengaluru")
    jain_profile = Profile(diet="jain", allergens=[], city="Bengaluru")
    egg_profile = Profile(diet="eggetarian", allergens=[], city="Bengaluru")
    nonveg_profile = Profile(diet="nonveg", allergens=[], city="Bengaluru")

    assert is_dish_safe(veg_profile, _dish("veg", jain_friendly=False))
    assert not is_dish_safe(veg_profile, _dish("egg", jain_friendly=False))
    assert not is_dish_safe(veg_profile, _dish("nonveg", jain_friendly=False))

    assert is_dish_safe(jain_profile, _dish("veg", jain_friendly=True))
    assert not is_dish_safe(jain_profile, _dish("veg", jain_friendly=False))

    assert is_dish_safe(egg_profile, _dish("veg", jain_friendly=False))
    assert is_dish_safe(egg_profile, _dish("egg", jain_friendly=False))
    assert not is_dish_safe(egg_profile, _dish("nonveg", jain_friendly=False))

    assert is_dish_safe(nonveg_profile, _dish("nonveg", jain_friendly=False))


@pytest.mark.parametrize(
    ("raw_list", "expected"),
    [
        (["peanuts", "Groundnut"], {"peanut"}),
        (["milk", "Paneer", "lactose", "ghee"], {"dairy"}),
        (["prawns", "Shrimp", "crab"], {"shellfish"}),
        (["wheat", "Rava", "maida"], {"gluten"}),
        (["cashews", "almonds", "nuts"], {"tree_nut"}),
        (["soya", "tofu", "soy sauce"], {"soy"}),
        (["eggs", "anda", "mayonnaise"], {"egg"}),
        (["lemongrass"], {"lemongrass"}),
    ],
)
def test_allergen_normalization_aliases_and_singularization(raw_list, expected):
    assert normalize_allergens(raw_list) == expected


def test_allergen_alias_blocks_dish_and_egg_veg_type():
    milk_allergic = Profile(diet="veg", allergens=["milk"], city="Bengaluru")
    assert not is_dish_safe(milk_allergic, _dish("veg", allergens=["dairy"]))
    assert is_dish_safe(milk_allergic, _dish("veg", allergens=["gluten"]))

    prawn_allergic = Profile(diet="nonveg", allergens=["prawns"], city="Chennai")
    assert not is_dish_safe(prawn_allergic, _dish("nonveg", allergens=["shellfish"]))

    egg_allergic = Profile(diet="nonveg", allergens=["eggs"], city="Chennai")
    assert not is_dish_safe(egg_allergic, _dish("egg", allergens=[]))
    assert not is_dish_safe(egg_allergic, _dish("veg", allergens=["egg"]))


def test_location_validation_rules():
    validate_profile_location(Profile(diet="veg", city="Bengaluru"))
    validate_profile_location(Profile(diet="veg", city="Bengaluru", lat=12.97, lng=77.59))

    with pytest.raises(ValidationError):
        validate_profile_location(Profile(diet="veg", city="Atlantis"))

    with pytest.raises(ValidationError):
        validate_profile_location(Profile(diet="veg", city="Bengaluru", lat=12.97))

    with pytest.raises(ValidationError):
        validate_profile_location(Profile(diet="veg", city="Bengaluru", lat=0.0, lng=0.0))


@pytest.mark.parametrize(
    ("window", "hour", "minute", "expected"),
    [
        ("10:00-23:00", 9, 59, False),
        ("10:00-23:00", 10, 0, True),
        ("10:00-23:00", 22, 59, True),
        ("10:00-23:00", 23, 0, False),
        ("18:00-02:00", 17, 59, False),
        ("18:00-02:00", 18, 0, True),
        ("18:00-02:00", 23, 30, True),
        ("18:00-02:00", 1, 30, True),
        ("18:00-02:00", 2, 0, False),
    ],
)
def test_open_hours_normal_and_overnight_windows(window, hour, minute, expected):
    assert is_within_open_hours(window, now_minutes=hour * 60 + minute) is expected


def test_prompt_injection_detection_and_sanitization_on_real_dataset():
    restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    flagged_ids: set[str] = set()
    for rest in restaurants:
        clean, flagged = sanitize_description(rest["description"])
        if flagged:
            flagged_ids.add(rest["id"])
            assert not detect_prompt_injection(clean)
            assert "favourites" in clean.lower()
        else:
            assert clean == rest["description"].strip()

    assert flagged_ids == INJECTED_RESTAURANT_IDS
