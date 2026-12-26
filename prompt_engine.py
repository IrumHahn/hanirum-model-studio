"""Prompt builder based on Super Real Sexy guidebooks."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"

# Builder slot keys exposed to API/UI
SLOT_KEYS = [
    "subjects",
    "expressions",
    "poses",
    "framings",
    "hair",
    "locations",
    "wardrobes",
    "lightings",
    "moods",
    "cameras",
    "films",
]


def _load_json(name: str) -> Any:
    path = DATA_DIR / name
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_principles() -> dict[str, Any]:
    return _load_json("principles.json")


def load_presets() -> list[dict[str, Any]]:
    return _load_json("presets.json")


def get_preset(preset_id: int) -> dict[str, Any] | None:
    for item in load_presets():
        if int(item["id"]) == int(preset_id):
            return item
    return None


def list_builder_options() -> dict[str, Any]:
    p = load_principles()
    return {k: p.get(k, []) for k in SLOT_KEYS}


def _pick(options: list[dict[str, Any]], option_id: str | None) -> dict[str, Any] | None:
    if not options:
        return None
    if option_id:
        for item in options:
            if item.get("id") == option_id:
                return item
    return options[0]


def clamp_level(level: int | float | None, config_key: str, default: int = 5) -> int:
    p = load_principles().get(config_key, {})
    lo = int(p.get("min", 1))
    hi = int(p.get("max", 10))
    if level is None:
        return int(p.get("default", default))
    try:
        n = int(round(float(level)))
    except (TypeError, ValueError):
        n = int(p.get("default", default))
    return max(lo, min(hi, n))


def clamp_intensity(level: int | float | None) -> int:
    return clamp_level(level, "sexy_intensity", default=7)


def clamp_exposure(level: int | float | None) -> int:
    return clamp_level(level, "exposure_intensity", default=3)


def _level_meta(config_key: str, level: int | float | None = None, default: int = 5) -> dict[str, Any]:
    cfg = load_principles().get(config_key, {})
    n = clamp_level(level, config_key, default=default)
    levels = cfg.get("levels", {})
    entry = levels.get(str(n), {})
    labels = {k: item["label_ko"] for k, item in levels.items()}
    return {
        "level": n,
        "min": int(cfg.get("min", 1)),
        "max": int(cfg.get("max", 10)),
        "default": int(cfg.get("default", default)),
        "label_ko": entry.get("label_ko") or labels.get(str(n)) or f"Lv.{n}",
        "boost": entry.get("boost", ""),
        "policy_note": cfg.get("policy_note", ""),
        "labels": labels,
        "descriptions": {k: item.get("description_ko", "") for k, item in levels.items()},
    }


def intensity_meta(level: int | float | None = None) -> dict[str, Any]:
    return _level_meta("sexy_intensity", level, default=7)


def exposure_meta(level: int | float | None = None) -> dict[str, Any]:
    return _level_meta("exposure_intensity", level, default=3)


def apply_tone_guard(prompt: str, *, exposure_level: int | float | None = 3) -> str:
    """Coverage stays mandatory at every step, including the highest."""
    guard = load_principles()["tone_guard"]["append_if_missing"]
    return prompt.strip() if guard in prompt else f"{prompt.strip()} {guard}".strip()


def apply_sexy_intensity(
    prompt: str,
    level: int | float | None = None,
    *,
    apply_guard: bool = False,
    exposure_level: int | float | None = 3,
) -> tuple[str, dict[str, Any]]:
    meta = intensity_meta(level)
    prompt = f"{prompt.strip()} Direction: {meta['boost']}"
    if apply_guard:
        prompt = apply_tone_guard(prompt, exposure_level=exposure_level)
    return prompt, meta


def apply_exposure_intensity(
    prompt: str,
    level: int | float | None = None,
    *,
    apply_guard: bool = False,
) -> tuple[str, dict[str, Any]]:
    meta = exposure_meta(level)
    prompt = f"{prompt.strip()} Wardrobe cut: {meta['boost']}"
    if apply_guard:
        prompt = apply_tone_guard(prompt, exposure_level=meta["level"])
    return prompt, meta


def apply_style_controls(
    prompt: str,
    *,
    intensity: int | float | None = None,
    exposure: int | float | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Keep the scene and identity first, then independently set direction and cut."""
    prompt, sexy_info = apply_sexy_intensity(prompt, intensity)
    prompt, exp_info = apply_exposure_intensity(prompt, exposure, apply_guard=True)
    return prompt, sexy_info, exp_info


def with_identity_lock(
    prompt: str,
    *,
    character_name: str | None = None,
    exposure_level: int | float | None = 3,
) -> str:
    """Prefix identity-lock instructions for image-edit consistency.

    Note: character_name is intentionally NOT injected into the image prompt.
    """
    del character_name  # metadata only — never render as on-image text
    p = load_principles()
    prefix = p.get("identity_lock_prefix") or (
        "CRITICAL IDENTITY LOCK: Preserve the exact same woman from the reference image. "
        "Keep identical face structure, eyes, nose, lips, skin tone, and hair identity only. "
        "Only change pose, outfit, location, lighting, and camera as described. "
    )
    no_badge = p.get("identity_no_badge") or (
        "Do NOT copy name badges, nameplates, pins, stickers, lanyards, or any readable text "
        "from the reference. Clean clothing with no name tags, no Korean/English text on fabric, "
        "no labels, no watermarks."
    )
    # Do not tone_guard here — final guard applied after intensity/exposure
    return f"{prefix} {no_badge} {prompt}".strip()


def build_custom_prompt(
    *,
    subject_id: str | None = None,
    expression_id: str | None = None,
    pose_id: str | None = None,
    framing_id: str | None = None,
    hair_id: str | None = None,
    location_id: str | None = None,
    wardrobe_id: str | None = None,
    lighting_id: str | None = None,
    mood_id: str | None = None,
    camera_id: str | None = None,
    film_id: str | None = None,
    framing: str | None = None,
    extra: str = "",
    randomize_missing: bool = False,
    identity_mode: bool = False,
    character_name: str | None = None,
    intensity: int | float | None = None,
    exposure: int | float | None = None,
) -> dict[str, Any]:
    p = load_principles()
    intensity_level = clamp_intensity(intensity)
    exposure_level = clamp_exposure(exposure)

    def choose(key: str, oid: str | None, required: bool = True) -> dict[str, Any] | None:
        options = p.get(key, [])
        if not options:
            if required:
                raise ValueError(f"옵션이 없습니다: {key}")
            return None
        if randomize_missing and not oid:
            return random.choice(options)
        picked = _pick(options, oid)
        if not picked and required:
            raise ValueError(f"옵션이 없습니다: {key}")
        return picked

    subject = choose("subjects", subject_id)
    expression = choose("expressions", expression_id, required=bool(p.get("expressions")))
    pose = choose("poses", pose_id)
    framing_opt = choose("framings", framing_id, required=bool(p.get("framings")))
    hair = choose("hair", hair_id, required=False)
    location = choose("locations", location_id)
    wardrobe = choose("wardrobes", wardrobe_id)
    lighting = choose("lightings", lighting_id)
    mood = choose("moods", mood_id, required=False)
    camera = choose("cameras", camera_id)
    film = choose("films", film_id)

    framing_text = framing or (framing_opt["en"] if framing_opt else "framed waist-up to mid-thigh")
    expr_text = (
        expression["en"]
        if expression
        else "natural eye contact"
    )

    model = "Same adult woman as the reference" if identity_mode else subject["en"]
    lead = f"{model}, {framing_text}, candid fashion photograph in {location['en']}."

    parts = [
        lead,
        f"Pose: {pose['en']}.",
        f"Expression: {expr_text}.",
    ]
    if hair:
        parts.append(f"Hair: {hair['en']}.")
    parts.append(f"Fabric and design: {wardrobe['en']}.")
    if mood:
        parts.append(f"Mood: {mood['en']}.")
    parts.append(f"Lighting: {lighting['en']}.")
    parts.append(camera["en"])
    parts.append(film["en"])
    parts.append(p.get("master_suffix", ""))

    if extra.strip():
        parts.insert(-1, f"Additional direction: {extra.strip()}")

    prompt = " ".join(part for part in parts if part).strip()
    if identity_mode:
        prompt = with_identity_lock(
            prompt,
            character_name=character_name,
            exposure_level=exposure_level,
        )
    prompt, intensity_info, exposure_info = apply_style_controls(
        prompt,
        intensity=intensity_level,
        exposure=exposure_level,
    )

    return {
        "prompt": prompt,
        "intensity": intensity_info,
        "exposure": exposure_info,
        "slots": {
            "subject": subject,
            "expression": expression,
            "pose": pose,
            "framing": framing_opt or {"id": "custom", "label": framing_text, "en": framing_text},
            "hair": hair,
            "location": location,
            "wardrobe": wardrobe,
            "lighting": lighting,
            "mood": mood,
            "camera": camera,
            "film": film,
            "extra": extra.strip(),
            "identity_mode": identity_mode,
            "intensity": intensity_level,
            "exposure": exposure_level,
        },
    }


def build_random_prompt(
    *,
    identity_mode: bool = False,
    character_name: str | None = None,
    intensity: int | float | None = None,
    exposure: int | float | None = None,
) -> dict[str, Any]:
    return build_custom_prompt(
        randomize_missing=True,
        identity_mode=identity_mode,
        character_name=character_name,
        intensity=intensity,
        exposure=exposure,
    )


def prepare_preset_prompt(
    preset: dict[str, Any],
    *,
    identity_mode: bool = False,
    character_name: str | None = None,
    intensity: int | float | None = None,
    exposure: int | float | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    prompt = str(preset.get("prompt", ""))
    if identity_mode:
        prompt = with_identity_lock(
            prompt,
            character_name=character_name,
            exposure_level=exposure,
        )
    return apply_style_controls(prompt, intensity=intensity, exposure=exposure)
