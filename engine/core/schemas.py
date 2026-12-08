from __future__ import annotations
from typing import Annotated, Any, Literal, Optional, get_args
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictInt, field_validator, StrictBool
from .services import dropin, prompt_rules
from .services import soul as soul_service

def _known_genre(value: str) -> str:
    from . import genres
    if not genres.exists(value):
        raise ValueError(f"unknown genre {value!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return value
Category = Annotated[str, AfterValidator(_known_genre)]

def _legal_setting_slugs() -> tuple[str, ...]:
    from . import genres
    slugs: list[str] = []
    for gid in genres.ids():
        try:
            slugs.extend(prompt_rules.setup_slugs_for(genres.pack(gid).get('casting_setups') or None))
        except (ValueError, TypeError):
            continue
    return tuple(dict.fromkeys(slugs))

class StrictPatch(BaseModel):
    model_config = ConfigDict(extra='forbid')

def _text_patch_columns(model: type[BaseModel]) -> frozenset[str]:
    legal = set()
    for name, field in model.model_fields.items():
        annotation = field.annotation
        if annotation is str or str in get_args(annotation):
            legal.add(name)
    return frozenset(legal)

class CardCreate(BaseModel):
    attributes: dict[str, object] = Field(default_factory=dict)
    category: Category
    name: str = Field(default='', max_length=200)
    age: Optional[int] = None
    look: str = ''
    heritage: str = ''
    hair: str = ''
    hair_color: str = ''
    hair_length: str = ''
    hair_texture: str = ''
    hair_cut: str = ''
    hair_fringe: str = ''
    hair_worn: str = ''
    build: str = ''
    bust: str = ''
    groom: str = ''
    char_class: str = ''
    gender: str = ''
    anchor: str = ''
    brief: str = ''
    tweak: str = Field(default='', max_length=400)
    tags: list[str] = Field(default_factory=list)

class CardExport(BaseModel):
    category: str
    ids: list[str] = Field(default_factory=list)

class CardPatch(StrictPatch):
    attributes: Optional[dict[str, object]] = None
    base_rev: int
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    age: Optional[int] = None
    look: Optional[str] = None
    heritage: Optional[str] = None
    hair: Optional[str] = None
    hair_color: Optional[str] = None
    hair_length: Optional[str] = None
    hair_texture: Optional[str] = None
    hair_cut: Optional[str] = None
    hair_fringe: Optional[str] = None
    hair_worn: Optional[str] = None
    build: Optional[str] = None
    bust: Optional[str] = None
    groom: Optional[str] = None
    char_class: Optional[str] = None
    gender: Optional[str] = None
    anchor: Optional[str] = None
    face_silhouette: Optional[str] = None
    face_eyes: Optional[str] = None
    face_mouth: Optional[str] = None
    face_jaw: Optional[str] = None
    face_nose: Optional[str] = None
    face_mark: Optional[str] = None
    face_hardware: Optional[str] = None
    brief: Optional[str] = None
    soul: Optional[dict[str, dict[str, str]]] = None
    tweak: Optional[str] = Field(default=None, max_length=400)
    wardrobe: Optional[str] = Field(default=None, max_length=400)
    setting: Optional[str] = Field(default=None, max_length=60)
    tags: Optional[list[str]] = None

    @field_validator('setting')
    @classmethod
    def _known_setting(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return value
        slug = value.strip().lower()
        legal = _legal_setting_slugs()
        if slug not in legal:
            raise ValueError(f'Unknown setting {value!r}. One of: ' + ', '.join(legal))
        return slug

    @field_validator('soul')
    @classmethod
    def _soul_is_usable(cls, value):
        if value is None:
            return value
        problems = soul_service.validate(value, complete=False)
        if problems:
            raise ValueError('; '.join(problems))
        return value

class OutfitPiece(BaseModel):
    garment: str = Field(default='', max_length=prompt_rules.PIECE_GARMENT_MAX)
    color: str = Field(default='', max_length=prompt_rules.PIECE_COLOUR_MAX)
    material: str = Field(default='', max_length=prompt_rules.PIECE_MATERIAL_MAX)

class DesignerHouseRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    card_id: str

class DesignerPreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    entries: list[dict[str, str]]
    confirm_count: StrictInt

class LookPickPiece(BaseModel):
    model_config = ConfigDict(extra='forbid')
    garment: str
    color: str
    pattern: str = 'Solid'
    fabric: str = ''

class LookPickRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: str = ''
    entry: str = ''
    palette: list[LookPickPiece] = Field(default_factory=list)
    note: str = ''
    custom: str = ''
    layered: StrictBool | None = None

class LookPlanRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    brief: str

class LookDealRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    theme: Optional[str] = None
    slot: Optional[str] = None
    accents: list[str] = Field(default_factory=list)
    palette: Optional[StrictInt] = None
    otype: Optional[str] = None
    choose: dict[str, str] = Field(default_factory=dict)

class OutfitCreate(BaseModel):
    attributes: dict[str, object] = Field(default_factory=dict)
    name: str = ''
    otype: str = ''
    color: str = ''
    material: str = ''
    neckwear: str = ''
    legwear: str = ''
    legwear_color: str = ''
    footwear: str = ''
    footwear_heel: str = ''
    footwear_upper: str = ''
    footwear_color: str = ''
    pattern: str = ''
    garments: str = ''
    accessories: str = ''
    brief: str = ''
    pieces: list[OutfitPiece] = Field(default_factory=list, max_length=prompt_rules.MAX_PIECES)

class OutfitPatch(StrictPatch):
    attributes: Optional[dict[str, object]] = None
    base_rev: int
    name: Optional[str] = None
    otype: Optional[str] = None
    color: Optional[str] = None
    material: Optional[str] = None
    neckwear: Optional[str] = None
    legwear: Optional[str] = None
    legwear_color: Optional[str] = None
    footwear: Optional[str] = None
    footwear_heel: Optional[str] = None
    footwear_upper: Optional[str] = None
    footwear_color: Optional[str] = None
    pattern: Optional[str] = None
    garments: Optional[str] = None
    accessories: Optional[str] = None
    brief: Optional[str] = None
    pieces: Optional[list[OutfitPiece]] = Field(default=None, max_length=prompt_rules.MAX_PIECES)
CARD_AXIS_COLUMNS = _text_patch_columns(CardPatch)
OUTFIT_AXIS_COLUMNS = _text_patch_columns(OutfitPatch)

class SceneCreate(BaseModel):
    attributes: dict[str, object] = Field(default_factory=dict)
    category: Category
    title: str = 'Untitled Set'
    brief: str = ''
    direction: str = ''
    style: str = ''
    intensity: int = Field(default=4, ge=1, le=4)
    aspect_ratio: str = ''
    rulebook: str = ''
    progression: str = ''
    notes: str = ''
    target_count: int = Field(default=10, ge=0, le=64)

class ScenePatch(StrictPatch):
    attributes: Optional[dict[str, object]] = None
    base_rev: int
    title: Optional[str] = None
    brief: Optional[str] = None
    direction: Optional[str] = None
    style: Optional[str] = None
    intensity: Optional[int] = Field(default=None, ge=1, le=4)
    aspect_ratio: Optional[str] = None
    rulebook: Optional[str] = None
    progression: Optional[str] = None
    notes: Optional[str] = None
    target_count: Optional[int] = Field(default=None, ge=0, le=64)
    writer_model: Optional[str] = None
    set_variant: Optional[str] = None
    signature: Optional[str] = None

class PackageAdopt(StrictPatch):
    base_rev: int
    attributes: Optional[dict[str, object]] = None

class SceneVersion(BaseModel):
    kind: str = Field(min_length=1, max_length=24)
    note: str = Field(default='', max_length=600)

class SceneMerge(BaseModel):
    source_ids: list[str] = Field(min_length=1, max_length=64)

class SceneIds(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)

class RenderAgain(BaseModel):
    file: str = Field(min_length=1, max_length=400)

class RenderIds(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=120)
    cascade: str = ''

class StarPut(BaseModel):
    starred: bool

class CastMember(BaseModel):
    card_id: str
    outfit_id: Optional[str] = None

class CastPut(BaseModel):
    base_rev: int
    cast: list[CastMember]

class StoryBeat(BaseModel):
    name: str = ''
    intent: str = ''
    composure: str = ''
    continuity: dict[str, str] = Field(default_factory=dict)

class StoryBeatsPut(BaseModel):
    beats: list[StoryBeat]
    assign: bool = False

class Recast(BaseModel):
    from_card_id: str
    card_id: str
    outfit_id: Optional[str] = None

class Relocate(BaseModel):
    from_location_id: str
    name: str = ''
    description: str = ''

class SceneDuplicate(BaseModel):
    mode: Literal['setup', 'shots'] = 'setup'
    recast: list[Recast] = Field(default_factory=list, max_length=16)
    aspect_ratio: Optional[str] = None
    relocate: list[Relocate] = Field(default_factory=list, max_length=16)
    rewrite: bool = False
    render: Optional[bool] = None
    keep_notes: bool = False

    def renders(self) -> bool:
        return self.mode == 'shots' if self.render is None else self.render

class FramesRoom(BaseModel):
    name: str = ''
    description: str = ''

class SceneFromFrames(BaseModel):
    image_ids: list[str] = Field(min_length=1, max_length=1000)
    card_id: Optional[str] = None
    outfit_id: Optional[str] = None
    room: Optional[FramesRoom] = None
    aspect_ratio: Optional[str] = None
    title: str = Field(default='', max_length=200)

class LocationCreate(BaseModel):
    name: str = ''
    description: str = ''

class LocationPatch(BaseModel):
    base_rev: int
    name: Optional[str] = None
    description: Optional[str] = None

class ImageCreate(BaseModel):
    beat: str = ''
    camera: str = ''
    brief: str = ''
    freedom: bool = False
    location_id: Optional[str] = None
    use_scene_cast: bool = True
    cast_override: Optional[list[CastMember]] = None
    and_write: bool = False
    and_render: bool = False

class ImageRemix(BaseModel):
    scene_id: str
    location_id: Optional[str] = None
    and_render: bool = True

class ImagePatch(BaseModel):
    base_rev: int
    actions: Optional[list[str]] = None
    beat: Optional[str] = None
    camera: Optional[str] = None
    brief: Optional[str] = None
    composure: Optional[str] = None
    freedom: Optional[bool] = None
    location_id: Optional[str] = None
    use_scene_cast: Optional[bool] = None
    cast_override: Optional[list[CastMember]] = None
    prompt: Optional[str] = None
    negative_prompt: Optional[str] = None

class WriteRequest(BaseModel):
    mode: Literal['fill_empty', 'rewrite'] = 'fill_empty'

class RecipePut(BaseModel):
    recipe_id: str = ''

class ImageWriteRequest(BaseModel):
    and_render: bool = False
    keep_note: bool = False

class ImageReviseRequest(BaseModel):
    note: str = Field(min_length=2, max_length=600)
    and_render: bool = True
    seed: Optional[int] = None
    recipe_id: Optional[str] = None
    render_id: Optional[str] = None

class RenderRequest(BaseModel):
    seed: Optional[int] = None
    recipe_id: Optional[str] = None
    comfy_recipe_id: Optional[str] = None
    count: int = Field(default=1, ge=1, le=4)

class PickRequest(BaseModel):
    render_id: Optional[str] = None

class NoteDecisionRequest(BaseModel):
    keep: Literal['edit', 'original']

class PromptRequest(BaseModel):
    and_render: bool = True
    seed: Optional[int] = None
    writer_model: Optional[str] = None
    prompt_variant: Optional[str] = None

class ProduceRequest(BaseModel):
    brief: Optional[str] = None
    base_rev: Optional[int] = None
    mode: Literal['fill_empty', 'rewrite'] = 'fill_empty'
    and_render: bool = True

class CardProduceRequest(ProduceRequest):
    model_config = ConfigDict(extra='forbid')
    writer_model: Optional[Any] = None

class DropInRequest(BaseModel):
    text: str = Field(max_length=8000000)
    category: Category
    wearer_id: Optional[str] = None
    wearer_ids: list[str] = Field(default_factory=list, max_length=1000)
    cast_picks: dict[str, str] = Field(default_factory=dict)
    bring_shots: bool = True
    and_render: bool = False
    render_plates: Optional[bool] = None
    only_cloth: bool = False

class DropInExport(BaseModel):
    card_id: Optional[str] = None
    outfit_ids: list[str] = Field(default_factory=list, max_length=dropin.MAX_CLOTH)
    scene_id: Optional[str] = None

class ResetRequest(BaseModel):
    scope: Literal['renders', 'catalog']
    confirm: str

class PlaceNew(BaseModel):
    category: str
    from_location_id: str | None = None
    name: str = Field(default='', max_length=120)
    description: str = Field(default='', max_length=2000)

class PlacePatch(BaseModel):
    base_rev: int
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

class LabelNew(BaseModel):
    category: str
    name: str = Field(min_length=1, max_length=40)

class LabelRow(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=40)

class LabelOrder(BaseModel):
    category: str
    labels: list[LabelRow] = Field(max_length=200)

class LabelAssign(BaseModel):
    label_id: str | None = None
    image_ids: list[str] = Field(min_length=1, max_length=2000)
