from __future__ import annotations
from typing import Any
from .config import DEFAULT_HEIGHT, DEFAULT_SEED, DEFAULT_WIDTH, PipelineError, resolve_recipe_id
from .recipes import MULTIPASS_DEFAULTS, PROMPT_WEIGHT_DEFAULTS, REFERENCE_SOURCES, compose_prompt, get_recipe, resolve_compose_at, resolve_prompt_weight, resolve_stage, weighted_prompt_text
__all__ = ['Workflow', 'DEFAULTS', 'MULTIPASS_DEFAULTS', 'PROMPT_WEIGHT_DEFAULTS', 'build_workflow', 'compose_prompt', 'resolve_prompt_weight', 'resolve_stage', 'resolve_compose_at', 'weighted_prompt_text']
Workflow = dict[str, dict[str, Any]]
DEFAULTS: dict[str, Any] = dict(model='krea2_turbo_fp8_scaled.safetensors', clip='qwen3vl_4b_fp8_scaled.safetensors', vae='qwen_image_vae.safetensors', steps=8, cfg=1.0, sampler='euler', scheduler='simple', denoise=1.0)
_OVERRIDABLE = ('model', 'clip', 'vae', 'steps', 'cfg', 'sampler', 'scheduler', 'denoise')
_KNOWN_KEYS = frozenset(_OVERRIDABLE) | frozenset({'engine', 'loras', 'negative', 'eta', 'shift', 'prompt_weight', 'lora_schedule', 'model_schedule', 'compose_at', 'pass1', 'pass2', 'detailer', 'upscale', 'grain', 'refine', 'seedvr2', 'model_upscale', 'prompt_prefix', 'prompt_suffix', 'trigger', 'id', 'name', 'label', 'enabled', 'catalog', 'finish', 'reference_prompts', 'reference', 'face_edit'})
_ENGINES = frozenset({'ksampler', 'clownshark', 'multipass', 'reid'})
REID_LORA = 'krea2_reid_rank32.safetensors'
REID_STYLE_LORA = 'krea2_style_reference.safetensors'
REID_ADAPTERS = frozenset({REID_LORA, REID_STYLE_LORA})
REID_SOURCE_ADAPTERS = {'cast_face': REID_LORA, 'set_anchor': REID_STYLE_LORA, 'cast_donor': REID_LORA}
REID_KV_CACHE = True
REID_MEGAPIXELS = 0.140625
REID_METHOD = 'index_timestep_zero'
REID_RESOLUTION_STEPS = 16
_REFERENCE_KEYS = frozenset({'image', 'megapixels', 'resolution_steps', 'source', 'adapter', 'kv_cache'})
FACE_EDIT_ADAPTER = 'krea2_identity_edit_v1_2_r128.safetensors'
FACE_EDIT_ADAPTERS = frozenset({FACE_EDIT_ADAPTER})
FACE_EDIT_SOURCES = frozenset({'cast_donor'})
_FACE_EDIT_KEYS = frozenset({'adapter', 'adapter_strength', 'inherit_loras', 'instruction', 'steps', 'cfg', 'sampler', 'scheduler', 'ref_boost', 'ref_boost_a', 'fit_mode', 'grounding_px', 'detector', 'crop'})
_FACE_EDIT_DETECTOR_KEYS = frozenset({'model', 'threshold', 'dilation'})
_FACE_EDIT_CROP_KEYS = frozenset({'size', 'context_factor', 'expand_px', 'blend_px', 'fill_holes', 'hipass', 'padding', 'seal_px'})

def _face_edit_seal_floor(crop: dict[str, Any]) -> int:
    return int(crop['expand_px']) + 2 * int(crop['blend_px'])
_FACE_EDIT_SEAL_MAX = 512
FACE_EDIT_FILLED_KEY = 'face_in_crop'
_FACE_EDIT_FIT_MODES = frozenset({'fit', 'crop (legacy)'})
_FACE_EDIT_PADDINGS = frozenset({0, 8, 16, 32, 64, 128, 256, 512})
_FACE_EDIT_REFERENCE_KEYS = frozenset({'source', 'image'})

def _resolve_face_edit(recipe: dict[str, Any], engine: str) -> dict[str, Any] | None:
    fe = recipe.get('face_edit')
    if fe is None:
        return None
    rid = recipe.get('id')
    if not isinstance(fe, dict):
        raise PipelineError(f'recipe {rid!r}: face_edit must be an object')
    if engine != 'ksampler':
        raise PipelineError(f"recipe {rid!r}: face_edit runs on engine 'ksampler' only, and this recipe's engine is {engine!r}. The other engines build their own passes.")
    for key, why in (('lora_schedule', 'two base chains'), ('model_schedule', 'two checkpoints'), ('prompt_weight', 'a patched encoder'), ('compose_at', 'a split base run')):
        if recipe.get(key) not in (None, False):
            raise PipelineError(f'recipe {rid!r}: face_edit cannot run with {key} ({why}); nobody has reasoned through which base the edit should start from.')
    if resolve_stage(recipe, 'detailer', default_on=False):
        raise PipelineError(f'recipe {rid!r}: face_edit and the detailer stage both repaint the face; a second face pass on the base would pull the edited face back.')
    known = _FACE_EDIT_KEYS | {FACE_EDIT_FILLED_KEY}
    unknown = sorted((str(k) for k in fe if k not in known))
    missing = sorted((k for k in _FACE_EDIT_KEYS if k not in fe))
    if unknown or missing:
        raise PipelineError(f'recipe {rid!r}: face_edit has unknown key(s) {unknown} and missing key(s) {missing}. Every knob is required and the set is closed: a key this builder does not read would be silently discarded.')
    for sub, keys in (('detector', _FACE_EDIT_DETECTOR_KEYS), ('crop', _FACE_EDIT_CROP_KEYS)):
        block = fe[sub]
        if not isinstance(block, dict):
            raise PipelineError(f'recipe {rid!r}: face_edit.{sub} must be an object')
        unknown = sorted((str(k) for k in block if k not in keys))
        missing = sorted((k for k in keys if k not in block))
        if unknown or missing:
            raise PipelineError(f'recipe {rid!r}: face_edit.{sub} has unknown key(s) {unknown} and missing key(s) {missing}. The set is closed and every key is required.')
    adapter = fe['adapter']
    if not isinstance(adapter, str) or adapter not in FACE_EDIT_ADAPTERS:
        raise PipelineError(f"recipe {rid!r}: face_edit.adapter {adapter!r} is not an adapter this stage loads. Known: {', '.join(sorted(FACE_EDIT_ADAPTERS))}. The adapter is a closed list, never a free file name.")
    if not isinstance(fe['inherit_loras'], bool):
        raise PipelineError(f'recipe {rid!r}: face_edit.inherit_loras must be true or false')
    if not isinstance(fe['crop']['fill_holes'], bool):
        raise PipelineError(f'recipe {rid!r}: face_edit.crop.fill_holes must be true or false')
    if fe['fit_mode'] not in _FACE_EDIT_FIT_MODES:
        raise PipelineError(f"recipe {rid!r}: face_edit.fit_mode {fe['fit_mode']!r} is not one of {sorted(_FACE_EDIT_FIT_MODES)}")
    if fe['crop']['padding'] not in _FACE_EDIT_PADDINGS or isinstance(fe['crop']['padding'], bool):
        raise PipelineError(f"recipe {rid!r}: face_edit.crop.padding {fe['crop']['padding']!r} is not one of {sorted(_FACE_EDIT_PADDINGS)}")
    seal = fe['crop']['seal_px']
    for key in ('expand_px', 'blend_px'):
        value = fe['crop'][key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise PipelineError(f'recipe {rid!r}: face_edit.crop.{key} must be a whole number of pixels')
    if isinstance(seal, bool) or not isinstance(seal, int) or (not _face_edit_seal_floor(fe['crop']) <= seal <= _FACE_EDIT_SEAL_MAX):
        raise PipelineError(f"recipe {rid!r}: face_edit.crop.seal_px {seal!r} must be a whole number from {_face_edit_seal_floor(fe['crop'])} (expand_px + 2 x blend_px, so the final composite never cuts through the stitch's own blend) to {_FACE_EDIT_SEAL_MAX}.")
    if not str(fe['instruction'] or '').strip():
        raise PipelineError(f'recipe {rid!r}: face_edit.instruction is empty')
    if not str(fe['detector']['model'] or '').strip():
        raise PipelineError(f'recipe {rid!r}: face_edit.detector.model is empty')
    if float(fe['cfg']) > 1.0:
        raise PipelineError(f"recipe {rid!r}: face_edit.cfg must be 1.0 or less; the edit's negative is a zeroed conditioning, so guidance above 1.0 would push against nothing.")
    ref = recipe.get('reference')
    if not isinstance(ref, dict):
        raise PipelineError(f'recipe {rid!r}: face_edit needs a `reference` object whose source is one of {sorted(FACE_EDIT_SOURCES)}; without a picture the stage has no face to carry.')
    unknown_ref = sorted((str(k) for k in ref if k not in _FACE_EDIT_REFERENCE_KEYS))
    if unknown_ref:
        raise PipelineError(f'recipe {rid!r}: a face_edit reference reads only {sorted(_FACE_EDIT_REFERENCE_KEYS)}; {unknown_ref} would be silently discarded.')
    source = str(ref.get('source') or '').strip()
    if source not in FACE_EDIT_SOURCES:
        raise PipelineError(f"recipe {rid!r}: face_edit takes its picture from {sorted(FACE_EDIT_SOURCES)}, not {ref.get('source')!r}.")
    if not str(ref.get('image') or '').strip():
        raise PipelineError(f"recipe {rid!r}: reference.source {source!r} names where the picture comes from and no image yet. The image is named when a render is enqueued (the farm's enqueue step freezes it into the ticket's specification), so this recipe is a template and cannot build a graph by itself.")
    if not isinstance(fe.get(FACE_EDIT_FILLED_KEY), bool):
        raise PipelineError(f"recipe {rid!r}: face_edit.{FACE_EDIT_FILLED_KEY} is not filled. The enqueue step freezes whether the shot's crop holds a face to edit; without it the stage cannot tell a close crop with no face from a frame with one.")
    return fe

def _face_edit_nodes(nodes: Workflow, fe: dict[str, Any], ref_image: str, image: list[Any], base_chain_end: str, seed: int) -> list[Any]:
    crop = fe['crop']
    size = int(crop['size'])
    nodes['90'] = {'class_type': 'LoadImage', 'inputs': {'image': ref_image}}
    if not fe[FACE_EDIT_FILLED_KEY]:
        return image
    det = fe['detector']
    nodes['91'] = {'class_type': 'UltralyticsDetectorProvider', 'inputs': {'model_name': str(det['model'])}}
    nodes['92'] = {'class_type': 'BboxDetectorCombined_v2', 'inputs': {'bbox_detector': ['91', 0], 'image': image, 'threshold': float(det['threshold']), 'dilation': int(det['dilation'])}}
    nodes['93'] = {'class_type': 'InpaintCropImproved', 'inputs': {'image': image, 'mask': ['92', 0], 'downscale_algorithm': 'bilinear', 'upscale_algorithm': 'bicubic', 'preresize': False, 'preresize_mode': 'ensure minimum resolution', 'preresize_min_width': 1024, 'preresize_min_height': 1024, 'preresize_max_width': 16384, 'preresize_max_height': 16384, 'mask_fill_holes': bool(crop['fill_holes']), 'mask_expand_pixels': int(crop['expand_px']), 'mask_invert': False, 'mask_blend_pixels': int(crop['blend_px']), 'mask_hipass_filter': float(crop['hipass']), 'extend_for_outpainting': False, 'extend_up_factor': 1.0, 'extend_down_factor': 1.0, 'extend_left_factor': 1.0, 'extend_right_factor': 1.0, 'context_from_mask_extend_factor': float(crop['context_factor']), 'output_resize_to_target_size': True, 'output_target_width': size, 'output_target_height': size, 'output_padding': str(int(crop['padding'])), 'device_mode': 'cpu (compatible)'}}
    nodes['94'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': ['93', 1], 'vae': ['3', 0]}}
    nodes['95'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': ['90', 0], 'vae': ['3', 0]}}
    nodes['96'] = {'class_type': 'EmptyLatentImage', 'inputs': {'width': size, 'height': size, 'batch_size': 1}}
    nodes['400'] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': [base_chain_end if fe['inherit_loras'] else '1', 0], 'lora_name': str(fe['adapter']), 'strength_model': float(fe['adapter_strength'])}}
    nodes['97'] = {'class_type': 'Krea2EditModelPatch', 'inputs': {'model': ['400', 0], 'source_latent': ['94', 0], 'source_latent_b': ['95', 0], 'vae': ['3', 0], 'source_image': ['93', 1], 'source_image_b': ['90', 0], 'fit_mode': str(fe['fit_mode']), 'ref_boost': float(fe['ref_boost']), 'ref_boost_a': float(fe['ref_boost_a'])}}
    nodes['98'] = {'class_type': 'Krea2EditGroundedEncode', 'inputs': {'clip': ['2', 0], 'prompt': str(fe['instruction']), 'image': ['93', 1], 'image_b': ['90', 0], 'grounding_px': int(fe['grounding_px']), 'system_prompt': ''}}
    nodes['99'] = {'class_type': 'ConditioningZeroOut', 'inputs': {'conditioning': ['98', 0]}}
    nodes['510'] = {'class_type': 'KSampler', 'inputs': {'model': ['97', 0], 'seed': int(seed), 'steps': int(fe['steps']), 'cfg': float(fe['cfg']), 'sampler_name': str(fe['sampler']), 'scheduler': str(fe['scheduler']), 'denoise': 1.0, 'positive': ['98', 0], 'negative': ['99', 0], 'latent_image': ['96', 0]}}
    nodes['511'] = {'class_type': 'VAEDecode', 'inputs': {'samples': ['510', 0], 'vae': ['3', 0]}}
    nodes['512'] = {'class_type': 'InpaintStitchImproved', 'inputs': {'stitcher': ['93', 0], 'inpainted_image': ['511', 0]}}
    nodes['513'] = {'class_type': 'GrowMask', 'inputs': {'mask': ['92', 0], 'expand': int(crop['seal_px']), 'tapered_corners': False}}
    nodes['514'] = {'class_type': 'ImageCompositeMasked', 'inputs': {'destination': image, 'source': ['512', 0], 'x': 0, 'y': 0, 'resize_source': False, 'mask': ['513', 0]}}
    return ['514', 0]

def _resolve_lora_schedule(recipe: dict[str, Any]) -> dict[str, Any] | None:
    sched = recipe.get('lora_schedule')
    if sched is None:
        return None
    if not isinstance(sched, dict):
        raise PipelineError(f"recipe {recipe.get('id')!r}: lora_schedule must be an object")
    missing = [k for k in ('lora', 'early', 'late', 'switch_at') if k not in sched]
    if missing:
        raise PipelineError(f"recipe {recipe.get('id')!r}: lora_schedule is missing {', '.join(missing)}")
    names = [n for n, _w in recipe.get('loras') or []]
    if sched['lora'] not in names:
        raise PipelineError(f"recipe {recipe.get('id')!r}: lora_schedule names {sched['lora']!r}, which is not in `loras` ({', '.join(names) or 'empty'}). A schedule re-weights a line the recipe already has; it never adds one.")
    if names.count(sched['lora']) > 1:
        raise PipelineError(f"recipe {recipe.get('id')!r}: {sched['lora']!r} appears twice in `loras`, so a schedule naming it is ambiguous about which line it re-weights.")
    if float(sched['early']) == float(sched['late']):
        raise PipelineError(f"recipe {recipe.get('id')!r}: lora_schedule early == late == {sched['early']}. That builds two identical chains and two samplers to reproduce a plain weight — which would render a silent duplicate of the unscheduled recipe and score as an arm.")
    return {'lora': str(sched['lora']), 'early': float(sched['early']), 'late': float(sched['late']), 'switch_at': int(sched['switch_at'])}

def _resolve_detailer_loras(recipe: dict[str, Any], det: dict[str, Any] | None) -> list[tuple[str, float]] | None:
    if not det:
        return None
    rid = recipe.get('id')
    allowed = set(MULTIPASS_DEFAULTS.get('detailer', {})) | {'loras', 'enabled'}
    unknown = sorted(set(det) - allowed)
    if unknown:
        raise PipelineError(f"recipe {rid!r}: detailer has unknown key(s) {', '.join(unknown)}. Known: {', '.join(sorted(allowed))}. A key this builder does not read would be silently discarded, which in an A/B renders a duplicate of the control and scores as an arm.")
    raw = det.get('loras')
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise PipelineError(f'recipe {rid!r}: detailer.loras must be a list of [name, strength] pairs, got {type(raw).__name__}')
    if not raw:
        raise PipelineError(f"recipe {rid!r}: detailer.loras is empty. Omit the key to run the detailer on the base chain; an empty list would mean 'no adapters inside the box', which this builder does not guess between.")
    out: list[tuple[str, float]] = []
    for i, pair in enumerate(raw):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise PipelineError(f'recipe {rid!r}: detailer.loras[{i}] must be [name, strength], got {pair!r}')
        name, strength = pair
        if not isinstance(name, str) or not name.strip():
            raise PipelineError(f'recipe {rid!r}: detailer.loras[{i}] has no filename')
        try:
            out.append((name, float(strength)))
        except (TypeError, ValueError) as exc:
            raise PipelineError(f'recipe {rid!r}: detailer.loras[{i}] strength {strength!r} is not a number') from exc
    return out

def _resolve_model_schedule(recipe: dict[str, Any]) -> dict[str, Any] | None:
    ms = recipe.get('model_schedule')
    if ms is None:
        return None
    rid = recipe.get('id')
    if not isinstance(ms, dict):
        raise PipelineError(f'recipe {rid!r}: model_schedule must be an object')
    extra = set(ms) - {'model', 'loras', 'switch_at'}
    missing = [k for k in ('model', 'switch_at') if k not in ms]
    if extra or missing:
        raise PipelineError(f'recipe {rid!r}: model_schedule has unknown keys {sorted(extra)} or is missing {missing}')
    if not isinstance(ms['model'], str) or not ms['model']:
        raise PipelineError(f'recipe {rid!r}: model_schedule.model must name a file')
    loras = []
    for pair in ms.get('loras') or []:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and isinstance(pair[0], str)):
            raise PipelineError(f'recipe {rid!r}: model_schedule.loras holds [file, strength] pairs')
        loras.append((pair[0], float(pair[1])))
    if recipe.get('lora_schedule') is not None:
        raise PipelineError(f"recipe {rid!r}: model_schedule and lora_schedule both own the late sampler's model. Pick one.")
    if recipe.get('compose_at') not in (None, False):
        raise PipelineError(f'recipe {rid!r}: compose_at and model_schedule both split one sampling run in two. Pick one.')
    engine = str(recipe.get('engine') or 'ksampler').lower()
    if engine != 'ksampler':
        raise PipelineError(f"recipe {rid!r}: model_schedule is only supported on engine 'ksampler', got {engine!r}.")
    return {'model': ms['model'], 'loras': loras, 'switch_at': int(ms['switch_at'])}

def _reject_unsupported_schedule(recipe: dict[str, Any]) -> None:
    sched = _resolve_lora_schedule(recipe)
    if sched is None:
        return
    if recipe.get('compose_at') not in (None, False):
        raise PipelineError(f"recipe {recipe.get('id')!r}: compose_at and lora_schedule both split one sampling run in two and both own nodes 7 and 71. Pick one.")
    engine = str(recipe.get('engine') or 'ksampler').lower()
    if engine != 'ksampler':
        raise PipelineError(f"recipe {recipe.get('id')!r}: lora_schedule is only supported on engine 'ksampler', got {engine!r}. multipass and clownshark already split sampling into passes of their own.")
_REFINE_KEYS = frozenset({'model', 'loras', 'steps', 'sampler', 'scheduler', 'denoise'})

def _resolve_refine(recipe: dict[str, Any], engine: str) -> dict[str, Any] | None:
    block = recipe.get('refine')
    if block is None:
        return None
    rid = recipe.get('id')
    if engine != 'ksampler':
        raise PipelineError(f"recipe {rid!r}: refine runs on engine 'ksampler' only, not {engine!r}")
    if not isinstance(block, dict) or set(block) != _REFINE_KEYS:
        raise PipelineError(f"recipe {rid!r}: refine needs exactly {', '.join(sorted(_REFINE_KEYS))}")
    model = str(block['model'] or '').strip()
    denoise = float(block['denoise'])
    steps = int(block['steps'])
    if not model:
        raise PipelineError(f'recipe {rid!r}: refine.model is empty')
    if not 0.0 < denoise < 1.0:
        raise PipelineError(f'recipe {rid!r}: refine.denoise must be between 0 and 1, got {denoise}')
    if steps < 1:
        raise PipelineError(f'recipe {rid!r}: refine.steps must be at least 1, got {steps}')
    loras = [(str(n), float(w)) for n, w in block['loras']]
    return {'model': model, 'loras': loras, 'steps': steps, 'sampler': str(block['sampler']), 'scheduler': str(block['scheduler']), 'denoise': denoise}
_MODEL_UPSCALE_KEYS = frozenset({'model', 'sharpen'})

def _resolve_model_upscale(recipe: dict[str, Any]) -> dict[str, Any] | None:
    block = recipe.get('model_upscale')
    if block is None:
        return None
    rid = recipe.get('id', '?')
    if not isinstance(block, dict) or set(block) != _MODEL_UPSCALE_KEYS:
        raise PipelineError(f"recipe {rid!r}: model_upscale needs exactly {', '.join(sorted(_MODEL_UPSCALE_KEYS))}")
    if not isinstance(block['model'], str) or not block['model']:
        raise PipelineError(f'recipe {rid!r}: model_upscale.model is required')
    sharpen = float(block['sharpen'])
    if not 0.0 <= sharpen <= 2.0:
        raise PipelineError(f'recipe {rid!r}: model_upscale.sharpen must be between 0 and 2, got {sharpen}')
    return {'model': block['model'], 'sharpen': sharpen}
_SEEDVR2_KEYS = frozenset({'model', 'vae', 'by', 'color'})
_SEEDVR2_COLOR = ('lab', 'wavelet', 'adain', 'none')

def _resolve_seedvr2(recipe: dict[str, Any]) -> dict[str, Any] | None:
    block = recipe.get('seedvr2')
    if block is None:
        return None
    rid = recipe.get('id')
    if not isinstance(block, dict) or set(block) != _SEEDVR2_KEYS:
        raise PipelineError(f"recipe {rid!r}: seedvr2 needs exactly {', '.join(sorted(_SEEDVR2_KEYS))}")
    model, vae, by, color = (str(block['model'] or '').strip(), str(block['vae'] or '').strip(), float(block['by']), block['color'])
    if not model or not vae:
        raise PipelineError(f'recipe {rid!r}: seedvr2.model and seedvr2.vae are required')
    if not 1.0 <= by <= 4.0:
        raise PipelineError(f'recipe {rid!r}: seedvr2.by must be between 1 and 4, got {by}')
    if color not in _SEEDVR2_COLOR:
        raise PipelineError(f"recipe {rid!r}: seedvr2.color must be one of {', '.join(_SEEDVR2_COLOR)}")
    return {'model': model, 'vae': vae, 'by': by, 'color': color}

def _reject_unknown_keys(recipe: dict[str, Any]) -> None:
    unknown = sorted((key for key in recipe if not str(key).startswith('_') and key not in _KNOWN_KEYS))
    if unknown:
        raise PipelineError(f"recipe {recipe.get('id')!r}: unknown key(s) {', '.join(unknown)}. The builder would ignore these and emit the same graph as a recipe without them, so a typo'd knob would render a silent duplicate of the control. Known keys: {', '.join(sorted(_KNOWN_KEYS))}")
    if 'finish' in recipe:
        from .finish import known as _finish_known
        if not isinstance(recipe['finish'], str) or not _finish_known(recipe['finish']):
            raise PipelineError(f"recipe {recipe.get('id')!r}: unknown finish {recipe['finish']!r}")

def build_workflow(prompt: str, negative: str='', recipe: dict[str, Any] | None=None, seed: int=DEFAULT_SEED, width: int=DEFAULT_WIDTH, height: int=DEFAULT_HEIGHT) -> Workflow:
    if recipe is None:
        recipe = get_recipe(None, resolve_recipe_id())
    _reject_unknown_keys(recipe)
    _reject_unsupported_schedule(recipe)
    if recipe.get('compose_at') not in (None, False) and str(recipe.get('engine') or 'ksampler').lower() != 'ksampler':
        raise PipelineError(f"recipe {recipe.get('id')!r}: compose_at is only supported on engine {str(recipe.get('engine') or 'ksampler')!r}. multipass and clownshark build their own multi-pass chains and a size split inside one of those is a second schedule interacting with the first.")
    settings = dict(DEFAULTS)
    for key in _OVERRIDABLE:
        if recipe.get(key) is not None:
            settings[key] = recipe[key]
    seed = int(seed)
    cfg = float(settings['cfg'])
    text = compose_prompt(recipe, prompt)
    negative_text = negative or str(recipe.get('negative') or '')
    nodes: Workflow = {'1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': settings['model'], 'weight_dtype': 'default'}}, '2': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': settings['clip'], 'type': 'krea2', 'device': 'default'}}, '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': settings['vae']}}, '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': text}}, '6': {'class_type': 'EmptyLatentImage', 'inputs': {'width': int(width), 'height': int(height), 'batch_size': 1}}, '8': {'class_type': 'VAEDecode', 'inputs': {'samples': ['7', 0], 'vae': ['3', 0]}}, '9': {'class_type': 'SaveImageWebsocket', 'inputs': {'images': ['8', 0]}}}
    if cfg <= 1.0:
        nodes['5'] = {'class_type': 'ConditioningZeroOut', 'inputs': {'conditioning': ['4', 0]}}
    else:
        nodes['5'] = {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': negative_text}}
    schedule = _resolve_lora_schedule(recipe)

    def lora_chain(first_id: int, override: tuple[str, float] | None) -> str:
        node, nid = ('1', first_id)
        for name, strength in recipe.get('loras') or []:
            if override is not None and name == override[0]:
                strength = override[1]
            nodes[str(nid)] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': [node, 0], 'lora_name': name, 'strength_model': float(strength)}}
            node, nid = (str(nid), nid + 1)
        return node
    src = lora_chain(100, (schedule['lora'], schedule['early']) if schedule else None)
    src_late = lora_chain(200, (schedule['lora'], schedule['late'])) if schedule else None
    msched = _resolve_model_schedule(recipe)
    if msched is not None:
        nodes['11'] = {'class_type': 'UNETLoader', 'inputs': {**nodes['1']['inputs'], 'unet_name': msched['model']}}
        node, nid = ('11', 200)
        for name, strength in msched['loras']:
            nodes[str(nid)] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': [node, 0], 'lora_name': name, 'strength_model': float(strength)}}
            node, nid = (str(nid), nid + 1)
        src_late = node
        schedule = {'switch_at': msched['switch_at']}

    def explicit_lora_chain(first_id: int, pairs: list[tuple[str, float]]) -> str:
        node, nid = ('1', first_id)
        for name, strength in pairs:
            nodes[str(nid)] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': [node, 0], 'lora_name': name, 'strength_model': float(strength)}}
            node, nid = (str(nid), nid + 1)
        return node
    shift = recipe.get('shift')
    if shift is not None:
        nodes['60'] = {'class_type': 'ModelSamplingAuraFlow', 'inputs': {'model': [src, 0], 'shift': float(shift)}}
        src = '60'
        if src_late is not None:
            nodes['61'] = {'class_type': 'ModelSamplingAuraFlow', 'inputs': {'model': [src_late, 0], 'shift': float(shift)}}
            src_late = '61'
    positive: list[Any] = ['4', 0]
    weights = resolve_prompt_weight(recipe, negative_text)
    if weights is not None and cfg > 1.0:
        raise PipelineError(f"recipe {recipe.get('id')!r}: prompt_weight needs cfg <= 1.0, got {cfg}. Above 1.0 the negative prompt is already encoded as real guidance, so weighting the same terms suppresses them twice by an unchosen amount. Drop prompt_weight or drop cfg to 1.0.")
    positive_late: list[Any] | None = None
    if weights is not None:
        nodes['4'] = {'class_type': 'Krea2PromptWeight', 'inputs': {'clip': ['2', 0], 'model': [src, 0], 'text': weighted_prompt_text(text, weights), 'strength': float(weights['strength'])}}
        positive = ['4', 1]
        src = '4'
        if cfg <= 1.0:
            nodes['5']['inputs']['conditioning'] = positive
        if src_late is not None:
            nodes['41'] = {'class_type': 'Krea2PromptWeight', 'inputs': {'clip': ['2', 0], 'model': [src_late, 0], 'text': weighted_prompt_text(text, weights), 'strength': float(weights['strength'])}}
            positive_late = ['41', 1]
            src_late = '41'
    engine = str(recipe.get('engine') or 'ksampler').lower()
    if engine not in _ENGINES:
        raise PipelineError(f"recipe {recipe.get('id')!r}: unknown engine {engine!r}. Known engines: {', '.join(sorted(_ENGINES))}.")
    face_edit = _resolve_face_edit(recipe, engine)
    if engine != 'reid' and face_edit is None and (recipe.get('reference') is not None):
        raise PipelineError(f"recipe {recipe.get('id')!r}: `reference` is read only by engine 'reid' (or by a face_edit stage on engine 'ksampler'), and this recipe's engine is {engine!r} with no face_edit stage. The builder would ignore it and emit a text-only graph.")
    if engine == 'reid':
        ref = recipe.get('reference')
        if not isinstance(ref, dict):
            raise PipelineError(f"""recipe {recipe.get('id')!r}: engine 'reid' requires a `reference` object naming the identity image, e.g. {{"image": "card_b8fe92ac7b89_ref.png"}}. Without it the graph would build and render a plain text-only frame that looks entirely correct and measures nothing.""")
        unknown_ref = sorted((str(k) for k in ref if k not in _REFERENCE_KEYS))
        if unknown_ref:
            raise PipelineError(f"recipe {recipe.get('id')!r}: reference has unknown key(s) {', '.join(unknown_ref)}. Known: {', '.join(sorted(_REFERENCE_KEYS))}. A key this builder does not read would be silently discarded.")
        declared_source = str(ref.get('source') or '').strip()
        if 'source' in ref and declared_source not in REFERENCE_SOURCES:
            raise PipelineError(f"recipe {recipe.get('id')!r}: reference.source {ref.get('source')!r} is not one this engine knows. Known: {', '.join(sorted(REFERENCE_SOURCES))}.")
        adapter = REID_LORA
        if 'adapter' in ref:
            adapter = ref['adapter']
            if not isinstance(adapter, str) or adapter not in REID_ADAPTERS:
                raise PipelineError(f"recipe {recipe.get('id')!r}: reference.adapter {adapter!r} is not an adapter this engine loads. Known: {', '.join(sorted(REID_ADAPTERS))}. The adapter is a closed list, never a free file name.")
        paired = REID_SOURCE_ADAPTERS.get(declared_source)
        if declared_source and adapter != paired:
            raise PipelineError(f"recipe {recipe.get('id')!r}: reference.source {declared_source!r} is paired with adapter {paired!r}, and this recipe would load {adapter!r}{('' if 'adapter' in ref else ' (no adapter named, so the default)')}. The other pairing renders a frame that measures something else.")
        kv_cache = REID_KV_CACHE
        if 'kv_cache' in ref:
            kv_cache = ref['kv_cache']
            if not isinstance(kv_cache, bool):
                raise PipelineError(f"recipe {recipe.get('id')!r}: reference.kv_cache must be true or false, not {kv_cache!r}.")
        if not str(ref.get('image') or '').strip():
            if declared_source:
                raise PipelineError(f"recipe {recipe.get('id')!r}: reference.source {declared_source!r} names where the identity image comes from and no image yet. The image is named when a render is enqueued (the farm's enqueue step freezes it into the ticket's specification), so this recipe is a template and cannot build a graph by itself.")
            raise PipelineError(f"""recipe {recipe.get('id')!r}: engine 'reid' requires a `reference` object naming the identity image, e.g. {{"image": "card_b8fe92ac7b89_ref.png"}}. Without it the graph would build and render a plain text-only frame that looks entirely correct and measures nothing.""")
        if weights is not None:
            raise PipelineError(f"recipe {recipe.get('id')!r}: engine 'reid' cannot carry prompt_weight. Krea2PromptWeight takes over node 4, which is the same slot the reference encoder needs.")
        nodes['80'] = {'class_type': 'LoadImage', 'inputs': {'image': str(ref['image']).strip()}}
        nodes['81'] = {'class_type': 'ImageScaleToTotalPixels', 'inputs': {'image': ['80', 0], 'upscale_method': 'area', 'megapixels': float(ref.get('megapixels', REID_MEGAPIXELS)), 'resolution_steps': int(ref.get('resolution_steps', REID_RESOLUTION_STEPS))}}
        nodes['4'] = {'class_type': 'TextEncodeKrea2OstrisEdit', 'inputs': {'clip': ['2', 0], 'vae': ['3', 0], 'image1': ['81', 0], 'prompt': text}}
        nodes['83'] = {'class_type': 'FluxKontextMultiReferenceLatentMethod', 'inputs': {'conditioning': ['4', 0], 'reference_latents_method': REID_METHOD}}
        positive = ['83', 0]
        nodes['84'] = {'class_type': 'TextEncodeKrea2OstrisEdit', 'inputs': {'clip': ['2', 0], 'vae': ['3', 0], 'image1': ['81', 0], 'prompt': negative_text if cfg > 1.0 else ''}}
        nodes['5'] = {'class_type': 'FluxKontextMultiReferenceLatentMethod', 'inputs': {'conditioning': ['84', 0], 'reference_latents_method': REID_METHOD}}
        nodes['86'] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': [src, 0], 'lora_name': adapter, 'strength_model': 1.0}}
        nodes['87'] = {'class_type': 'Krea2OstrisEditModelPatch', 'inputs': {'model': ['86', 0], 'kv_cache': kv_cache}}
        src = '87'

    def clown(latent: list, params: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
        return {'class_type': 'ClownsharKSampler_Beta', 'inputs': {'model': [src, 0], 'positive': positive, 'negative': ['5', 0], 'latent_image': latent, 'seed': seed, 'sampler_name': params.get('sampler', fallback['sampler']), 'scheduler': params.get('scheduler', fallback['scheduler']), 'steps': int(params.get('steps', fallback['steps'])), 'steps_to_run': -1, 'denoise': float(params.get('denoise', fallback['denoise'])), 'cfg': cfg, 'eta': float(recipe.get('eta', 0.0)), 'sampler_mode': 'standard', 'bongmath': True}}
    if engine == 'clownshark':
        pass1, pass2 = (recipe.get('pass1') or {}, recipe.get('pass2') or {})
        nodes['7'] = clown(['6', 0], pass1, {'sampler': 'exponential/res_2s', 'scheduler': 'beta', 'steps': 6, 'denoise': 1.0})
        nodes['21'] = clown(['7', 0], pass2, {'sampler': 'multistep/deis_3m', 'scheduler': 'bong_tangent', 'steps': 2, 'denoise': 0.2})
        nodes['8']['inputs']['samples'] = ['21', 0]
    elif engine == 'multipass':
        pass1 = resolve_stage(recipe, 'pass1')
        if pass1 is None:
            raise PipelineError(f"recipe {recipe.get('id')!r}: engine 'multipass' cannot disable pass1")
        nodes['7'] = clown(['6', 0], pass1, pass1)
        latent = ['7', 0]
        pass2 = resolve_stage(recipe, 'pass2')
        if pass2:
            nodes['21'] = clown(latent, pass2, pass2)
            latent = ['21', 0]
        nodes['8']['inputs']['samples'] = latent
    elif src_late is not None:
        assert schedule is not None
        steps = int(settings['steps'])
        k = int(schedule['switch_at'])
        if not 0 < k < steps:
            raise PipelineError(f"recipe {recipe.get('id')!r}: {('model_schedule' if msched else 'lora_schedule')}.switch_at must be between 1 and steps-1 ({steps - 1}), got {k}. At 0 or {steps} one half of the schedule never runs and the recipe is a plain weight under a misleading name.")
        common = {'seed': seed, 'noise_seed': seed, 'steps': steps, 'cfg': cfg, 'sampler_name': settings['sampler'], 'scheduler': settings['scheduler'], 'positive': positive, 'negative': ['5', 0]}
        nodes['7'] = {'class_type': 'KSamplerAdvanced', 'inputs': {**common, 'model': [src, 0], 'latent_image': ['6', 0], 'add_noise': 'enable', 'start_at_step': 0, 'end_at_step': k, 'return_with_leftover_noise': 'enable'}}
        nodes['71'] = {'class_type': 'KSamplerAdvanced', 'inputs': {**common, 'model': [src_late, 0], 'latent_image': ['7', 0], 'positive': positive_late or positive, 'add_noise': 'disable', 'start_at_step': k, 'end_at_step': steps, 'return_with_leftover_noise': 'disable'}}
        nodes['8']['inputs']['samples'] = ['71', 0]
    else:
        compose = resolve_compose_at(recipe, int(width), int(height), int(settings['steps']))
        if compose is None:
            nodes['7'] = {'class_type': 'KSampler', 'inputs': {'model': [src, 0], 'seed': seed, 'steps': int(settings['steps']), 'cfg': cfg, 'sampler_name': settings['sampler'], 'scheduler': settings['scheduler'], 'denoise': float(settings['denoise']), 'positive': positive, 'negative': ['5', 0], 'latent_image': ['6', 0]}}
        else:
            steps = int(settings['steps'])
            k = int(compose['switch_at'])
            nodes['6']['inputs']['width'] = int(compose['width'])
            nodes['6']['inputs']['height'] = int(compose['height'])
            common = {'model': [src, 0], 'seed': seed, 'noise_seed': seed, 'steps': steps, 'cfg': cfg, 'sampler_name': settings['sampler'], 'scheduler': settings['scheduler'], 'positive': positive, 'negative': ['5', 0]}
            nodes['7'] = {'class_type': 'KSamplerAdvanced', 'inputs': {**common, 'latent_image': ['6', 0], 'add_noise': 'enable', 'start_at_step': 0, 'end_at_step': k, 'return_with_leftover_noise': 'enable'}}
            nodes['61'] = {'class_type': 'LatentUpscale', 'inputs': {'samples': ['7', 0], 'upscale_method': compose['upscale_method'], 'width': int(width), 'height': int(height), 'crop': 'disabled'}}
            nodes['71'] = {'class_type': 'KSamplerAdvanced', 'inputs': {**common, 'latent_image': ['61', 0], 'add_noise': 'disable', 'start_at_step': k, 'end_at_step': steps, 'return_with_leftover_noise': 'disable'}}
            nodes['8']['inputs']['samples'] = ['71', 0]
    refine = _resolve_refine(recipe, engine)
    if refine is not None:
        nodes['300'] = {'class_type': 'UNETLoader', 'inputs': {'unet_name': refine['model'], 'weight_dtype': 'default'}}
        node, nid = ('300', 301)
        for name, strength in refine['loras']:
            nodes[str(nid)] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': [node, 0], 'lora_name': name, 'strength_model': float(strength)}}
            node, nid = (str(nid), nid + 1)
        nodes['350'] = {'class_type': 'KSampler', 'inputs': {'model': [node, 0], 'seed': seed, 'steps': refine['steps'], 'cfg': cfg, 'sampler_name': refine['sampler'], 'scheduler': refine['scheduler'], 'denoise': refine['denoise'], 'positive': positive, 'negative': ['5', 0], 'latent_image': nodes['8']['inputs']['samples']}}
        nodes['8']['inputs']['samples'] = ['350', 0]
    stages_default_on = engine == 'multipass'
    image = ['8', 0]
    if face_edit is not None:
        image = _face_edit_nodes(nodes, face_edit, str(recipe['reference']['image']).strip(), image, src, seed)
    det = resolve_stage(recipe, 'detailer', default_on=stages_default_on)
    if det:
        det_loras = _resolve_detailer_loras(recipe, det)
        det_src = explicit_lora_chain(300, det_loras) if det_loras else src
        nodes['30'] = {'class_type': 'UltralyticsDetectorProvider', 'inputs': {'model_name': det['bbox']}}
        nodes['31'] = {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': det['prompt']}}
        nodes['32'] = {'class_type': 'ConditioningZeroOut', 'inputs': {'conditioning': ['31', 0]}}
        neg_det = ['32', 0] if cfg <= 1.0 else ['5', 0]
        nodes['33'] = {'class_type': 'FaceDetailer', 'inputs': {'image': image, 'model': [det_src, 0], 'clip': ['2', 0], 'vae': ['3', 0], 'positive': ['31', 0], 'negative': neg_det, 'guide_size': float(det['guide_size']), 'guide_size_for': True, 'max_size': float(det['max_size']), 'seed': seed, 'steps': int(det['steps']), 'cfg': cfg, 'sampler_name': det['sampler'], 'scheduler': det['scheduler'], 'denoise': float(det['denoise']), 'feather': int(det['feather']), 'noise_mask': True, 'force_inpaint': bool(det['force_inpaint']), 'bbox_threshold': float(det['threshold']), 'bbox_dilation': int(det['dilation']), 'bbox_crop_factor': float(det['crop_factor']), 'sam_detection_hint': 'center-1', 'sam_dilation': 0, 'sam_threshold': 0.93, 'sam_bbox_expansion': 0, 'sam_mask_hint_threshold': 0.7, 'sam_mask_hint_use_negative': 'False', 'drop_size': int(det['drop_size']), 'bbox_detector': ['30', 0], 'wildcard': '', 'cycle': int(det['cycle']), 'noise_mask_feather': int(det['noise_mask_feather'])}}
        image = ['33', 0]
    up = resolve_stage(recipe, 'upscale', default_on=stages_default_on)
    if up:
        nodes['40'] = {'class_type': 'UpscaleModelLoader', 'inputs': {'model_name': up['model']}}
        nodes['41'] = {'class_type': 'UltimateSDUpscale', 'inputs': {'image': image, 'model': [src, 0], 'positive': positive, 'negative': ['5', 0], 'vae': ['3', 0], 'upscale_by': float(up['by']), 'seed': seed, 'steps': int(up['steps']), 'cfg': cfg, 'sampler_name': up['sampler'], 'scheduler': up['scheduler'], 'denoise': float(up['denoise']), 'upscale_model': ['40', 0], 'mode_type': up['mode'], 'tile_width': int(up['tile']), 'tile_height': int(up['tile']), 'mask_blur': int(up['mask_blur']), 'tile_padding': int(up['padding']), 'seam_fix_mode': up['seam_fix'], 'seam_fix_denoise': float(up['seam_fix_denoise']), 'seam_fix_width': int(up['seam_fix_width']), 'seam_fix_mask_blur': int(up['seam_fix_mask_blur']), 'seam_fix_padding': int(up['seam_fix_padding']), 'force_uniform_tiles': True, 'tiled_decode': bool(up['tiled_decode']), 'batch_size': 1}}
        image = ['41', 0]
    sv = _resolve_seedvr2(recipe)
    if sv is not None:
        nodes['600'] = {'class_type': 'ImageScaleBy', 'inputs': {'image': image, 'upscale_method': 'lanczos', 'scale_by': sv['by']}}
        nodes['601'] = {'class_type': 'SeedVR2Preprocess', 'inputs': {'resized_images': ['600', 0]}}
        nodes['602'] = {'class_type': 'VAELoader', 'inputs': {'vae_name': sv['vae']}}
        nodes['603'] = {'class_type': 'UNETLoader', 'inputs': {'unet_name': sv['model'], 'weight_dtype': 'default'}}
        nodes['604'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': ['601', 0], 'vae': ['602', 0]}}
        nodes['605'] = {'class_type': 'SeedVR2Conditioning', 'inputs': {'model': ['603', 0], 'vae_conditioning': ['604', 0]}}
        nodes['606'] = {'class_type': 'KSampler', 'inputs': {'model': ['603', 0], 'seed': seed, 'steps': 1, 'cfg': 1.0, 'sampler_name': 'euler', 'scheduler': 'simple', 'denoise': 1.0, 'positive': ['605', 0], 'negative': ['605', 1], 'latent_image': ['604', 0]}}
        nodes['607'] = {'class_type': 'VAEDecode', 'inputs': {'samples': ['606', 0], 'vae': ['602', 0]}}
        nodes['608'] = {'class_type': 'SeedVR2PostProcessing', 'inputs': {'images': ['607', 0], 'original_resized_images': ['600', 0], 'color_correction_method': sv['color']}}
        image = ['608', 0]
    mu = _resolve_model_upscale(recipe)
    if mu is not None:
        nodes['610'] = {'class_type': 'UpscaleModelLoader', 'inputs': {'model_name': mu['model']}}
        nodes['611'] = {'class_type': 'ImageUpscaleWithModel', 'inputs': {'upscale_model': ['610', 0], 'image': image}}
        nodes['612'] = {'class_type': 'ImageScale', 'inputs': {'image': ['611', 0], 'upscale_method': 'lanczos', 'width': int(width), 'height': int(height), 'crop': 'disabled'}}
        image = ['612', 0]
        if mu['sharpen'] > 0:
            nodes['613'] = {'class_type': 'ImageSharpen', 'inputs': {'image': image, 'sharpen_radius': 1, 'sigma': 1.0, 'alpha': mu['sharpen']}}
            image = ['613', 0]
    grain = resolve_stage(recipe, 'grain', default_on=False)
    if grain:
        nodes['50'] = {'class_type': 'FastFilmGrain', 'inputs': {'images': image, 'grain_intensity': float(grain['intensity']), 'saturation_mix': float(grain['saturation_mix']), 'batch_size': 1}}
        image = ['50', 0]
    nodes['9']['inputs']['images'] = image
    return nodes
