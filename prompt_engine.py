"""Velvet's editorial catalogue and the shared preview / capture recipe."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Each concept owns its location and light. The controls own pose, expression and clothing.
SCENES = {
    "pool": ("풀사이드", "Poolside", "a palm-lined resort swimming pool, late afternoon sun, sparkling turquoise reflections and warm highlights on skin"),
    "light": ("선라이트", "Sunlight", "a quiet sunlit loft, window blinds casting bands of golden light across a plaster wall"),
    "city": ("네온 시티", "Neon City", "the back seat of a parked city cab, pink and emerald neon reflected in rain-specked glass"),
    "coast": ("오션 뷰", "Ocean View", "a sun-bleached wooden terrace by the ocean, a fine sea breeze and low hazy morning light"),
    "court": ("테니스 클럽", "Court Club", "an empty green tennis court at dusk, a racket and ball in the background, warm stadium lights"),
    "noir": ("미드나잇", "Midnight", "an elegant car at a hotel arrival court at midnight, amber streetlights and deep soft shadows"),
    "loft": ("실크 룸", "Silk Room", "a fitting room framed by velvet curtains and warm lights, a narrow ribbon of reflected light"),
    "island": ("선셋 베이", "Sunset Bay", "a minimalist seaside villa balcony, apricot sunset on the ocean and a soft warm breeze"),
}

DIRECTIONS = [
    ("편안한 미소", "Soft open smile, relaxed shoulders, diffused fill."),
    ("은은한 시선", "A hint of a smile, a glance to the side, soft catchlights."),
    ("여유로운 눈빛", "An easy unhurried gaze toward the lens, slight head tilt, luminous cheeks."),
    ("자연스러운 자신감", "A confident steady gaze with a lifted chin and gentle side light."),
    ("깊은 시선", "Hold eye contact, a quiet knowing smile with one shoulder angled back, defined shadow."),
    ("매혹적인 표정", "Magnetic eyes, a faint asymmetric smile, a subtle turn of the shoulders and sculpted cheekbones."),
    ("글래머 화보", "Glamorous, poised eye contact, slightly lowered chin, a bold shoulder line and luminous contour light."),
    ("강렬한 눈맞춤", "Intense eye contact, a slow turn toward the lens, strong diagonal silhouette, rich contrast and glossy highlights."),
    ("시네마틱 무드", "A smoldering look, confident posture, dramatic over-the-shoulder light and striking cinematic contrast."),
    ("대담한 커버 화보", "Sensual high-fashion cover portrait. Arresting direct gaze, a poised half-smile, a bold diagonal shoulder line, sculptural posture and a vivid rim of light framing the silhouette."),
]

CUTS = [
    ("하이넥 수트", "tailored high-neck long-sleeve jumpsuit with full-length trousers"),
    ("슬림 롱 드레스", "fitted long dress with three-quarter sleeves and a round neckline"),
    ("미디 드레스", "short sleeve midi dress with a wide boat neckline"),
    ("슬리브리스", "sleeveless fitted knee-length dress with a square neckline"),
    ("미니 드레스", "off-the-shoulder fitted mini dress with a mid-thigh hem"),
    ("홀터 미니", "open-shoulder halter mini dress with an open upper back and a short hem"),
    ("크롭 톱 · 쇼츠", "halter crop top with high-waisted shorts, a band of midriff visible"),
    ("리조트 투피스", "lined cropped bandeau top and fitted low-waist resort shorts"),
    ("컷아웃 모노키니", "a sculpted one-piece swimsuit with an open back, bold waist cutouts and a high leg line, secure full coverage at bust and seat"),
    ("하이컷 비키니", "a two-piece high-cut bikini, structured fully lined plunge swim top with secure straps and matching low-rise, full-seat briefs, open back and bare midriff"),
]

POSES = {
    "stand": ("스탠딩", "Standing tall with weight on one leg and one hand sweeping hair away from the face"),
    "sit": ("앉기", "Seated sideways on a seat appropriate to the setting, hands resting lightly, shoulders turned toward the camera"),
    "lean": ("기대기", "Leaning with one shoulder against a nearby surface, one hand resting lightly on it"),
    "walk": ("워킹", "In mid-stride with a natural arm swing, one foot forward, a trace of motion in the hair"),
}
COLORS = {
    "black": ("블랙", "jet black", "#242426"),
    "cream": ("아이보리", "pearl ivory", "#f5eddf"),
    "red": ("레드", "cherry red", "#cf3944"),
    "rose": ("로즈", "rose pink", "#e29da8"),
    "blue": ("코발트", "cobalt blue", "#526cc0"),
    "teal": ("딥 그린", "deep emerald green", "#2e7266"),
    "gold": ("샴페인", "champagne gold", "#c9a275"),
}
MODELS = {
    "seoul": ("내추럴", "a 28-year-old Korean woman with loose dark hair and natural makeup"),
    "bob": ("시크", "a 30-year-old Korean woman with a short sleek black bob, defined brows and elegant makeup"),
    "honey": ("브론즈", "a 29-year-old Mediterranean woman with warm olive skin and long honey-brown waves"),
    "curly": ("글램", "a 32-year-old Black woman with dark curls, radiant deep brown skin and golden eye makeup"),
}
FRAMING = {
    "three": ("허벅지까지", "Three-quarter portrait, head through mid-thigh"),
    "full": ("전신", "Full-length composition with head and feet inside the frame"),
    "waist": ("상반신", "Waist-up portrait with the eyes in tack-sharp focus"),
    "close": ("클로즈업", "Beauty close-up, head and shoulders only"),
}
FILMS = {
    "film": ("필름", "Fine-grained color negative film, gently rolled highlights and rich, warm shadows"),
    "clean": ("클린", "Clean contemporary fashion photography with crisp fabrics and true-to-life color"),
    "cinema": ("시네마", "Atmospheric cinema still, deep blacks, warm tones and a hint of halation"),
    "mono": ("흑백", "Monochrome silver gelatin print, black and white with velvety shadows"),
}
RATIOS = ("3:4", "9:16", "1:1", "16:9")
OPTIONS = {"scene": SCENES, "pose": POSES, "color": COLORS, "model": MODELS, "frame": FRAMING, "film": FILMS}


class Styling(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene: str = "pool"
    pose: str = "stand"
    color: str = "black"
    model: str = "seoul"
    frame: str = "three"
    film: str = "film"
    intensity: int = Field(default=10, ge=1, le=10, strict=True)
    exposure: int = Field(default=10, ge=1, le=10, strict=True)
    ratio: Literal["3:4", "9:16", "1:1", "16:9"] = "3:4"
    resolution: Literal["1k", "2k"] = "1k"
    reference: UUID | None = None

    @field_validator(*OPTIONS)
    @classmethod
    def known_option(cls, value, info):
        if value not in OPTIONS[info.field_name]:
            raise ValueError("목록에서 선택해 주세요.")
        return value


def catalogue():
    return {
        "defaults": Styling().model_dump(mode="json"),
        "scenes": [{"id": k, "name": v[0], "title": v[1]} for k, v in SCENES.items()],
        "choices": {key: {k: v[0] for k, v in group.items()} for key, group in OPTIONS.items()},
        "swatches": {k: v[2] for k, v in COLORS.items()},
        "directions": [d[0] for d in DIRECTIONS],
        "cuts": [c[0] for c in CUTS],
        "ratios": RATIOS,
    }


def compose(s: Styling) -> str:
    subject = (
        "The same fictional adult woman as in the reference. Preserve her facial features, age and hair only"
        if s.reference else f"One fictional adult model, {MODELS[s.model][1]}"
    )
    location = SCENES[s.scene][2]
    if s.scene == "city" and s.pose in ("stand", "walk"):
        location = "a rain-lit city sidewalk beside a parked cab, neon signs reflected in the glass"
    return " ".join((
        f"{subject}. Luxury fashion campaign at {location}.",
        f"{POSES[s.pose][1]}. {DIRECTIONS[s.intensity-1][1]}",
        f"Outfit in {COLORS[s.color][1]}. She wears {CUTS[s.exposure-1][1]}.",
        "Keep the garment opaque, fully lined and securely covering the bust, pelvis and seat throughout.",
        f"{FRAMING[s.frame][1]}, editorial framing, natural anatomy, realistic skin and fine fabric detail.",
        f"{FILMS[s.film][1]}. A single finished photograph, free of typography or logos.",
    ))
