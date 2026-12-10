from __future__ import annotations
import difflib
import math
import sqlite3
from ..db import rows
SCALES = ['environmental wide', 'full-length', 'three-quarter', 'waist-up', 'chest-up', 'hips-to-upper-thigh', 'head-and-shoulders', 'tight face', 'hands-and-fabric', 'feet-and-residual', 'back detail']
VIEWPOINTS = ['front', 'three-quarter front', 'true profile', 'three-quarter rear', 'full rear', 'over-the-shoulder', 'directly overhead', 'low angle', 'doorway', 'mirror']
CLOSE = {'tight face', 'head-and-shoulders', 'hands-and-fabric'}
LOWER_OR_REAR = {'hips-to-upper-thigh', 'back detail', 'feet-and-residual'}
WIDE = {'environmental wide', 'full-length'}
DETAIL_SCALES = frozenset({'tight face', 'hands-and-fabric', 'back detail', 'hips-to-upper-thigh', 'feet-and-residual'})
MEDIUM_SCALES = frozenset({'three-quarter', 'waist-up', 'chest-up'})
CLOSE_UP_SCALES = frozenset({'tight face', 'head-and-shoulders', 'hands-and-fabric', 'hips-to-upper-thigh', 'back detail'})
CAMERA_PLACES: dict[str, str] = {'from the ground': 'ground', 'directly beneath': 'beneath', 'the step below': 'step below', 'along an edge': 'edge', 'through a gap': 'gap', 'point of view': 'point of view', 'tilted frame': 'tilted', 'long lens from far': 'far', 'soft foreground': 'foreground', "shadow's far end": 'shadow', 'at the waterline': 'waterline', 'two levels below': 'two levels below', 'past her near knee': 'near knee', 'edge she lies along': 'edge above'}
_VIEWPOINT_TIERS: tuple[dict[str, str], ...] = ({'front': 'front', 'three-quarter front': 'three-quarter front', 'three-quarter oblique': 'oblique', 'true profile': 'profile', 'three-quarter rear': 'three-quarter rear', 'full rear': 'full rear', 'from directly behind': 'full rear', 'over-the-shoulder': 'look-back'}, {'directly overhead': 'above', 'high angle': 'above', 'low angle': 'below', 'doorway': 'frame', 'through a doorway': 'frame', 'mirror': 'mirror'}, {'straight-on': 'straight-on', 'slightly below eye level': 'front'})
VIEWPOINT_FAMILIES: dict[str, str] = {k: v for tier in (CAMERA_PLACES, *_VIEWPOINT_TIERS) for k, v in tier.items()}
REAR_FAMILIES = frozenset({'three-quarter rear', 'full rear'})
MIX_REPEAT = 'the same picture twice'
MIX_REAR = 'too many frames in a row from behind'
MIX_DETAIL = 'too many detail crops'
MIX_MEDIUM = 'too few medium frames'
MIX_CLOSE = 'too few close frames'
MIX_CLOSING = 'an ending that leaves her'
MIX_FRONTAL = 'a frontal view at a scale it flattens'
MIX_KEYS = frozenset({'distinct', 'rear_in_a_row', 'detail_share', 'medium_share', 'ends_on_her', 'frontal_scales', 'close_share'})
FRONTAL_FAMILIES = frozenset({'front', 'straight-on'})
CLOSING_SCALES = frozenset({'waist-up', 'three-quarter', 'full-length', 'environmental wide'})
CLOSING_AWAY = frozenset({'three-quarter rear', 'full rear', 'look-back', 'mirror', 'above', 'point of view'})
SAME_PICTURE = 0.8
MIN_SHOTS_FOR_LADDER = 6

def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, ' '.join(a.split()), ' '.join(b.split())).ratio()

def coverage_floor(shots: int, menu: list[str]) -> int:
    if shots <= 0:
        return 0
    return min(len(menu), math.ceil(shots / 2))

def _pick(text: str, options: list[str]) -> str:
    low = (text or '').lower()
    for option in sorted(options, key=len, reverse=True):
        if option in low:
            return option
    return ''

def split_camera(camera: str) -> tuple[str, str]:
    text = (camera or '').strip()
    if '·' not in text:
        return (text, text)
    head, _, tail = text.partition('·')
    return (head.strip(), tail.split(',')[0].strip())

def viewpoint_family(viewpoint: str) -> str:
    for tier in (CAMERA_PLACES, *_VIEWPOINT_TIERS):
        found = _pick(viewpoint, list(tier))
        if found:
            return tier[found]
    return ''

def scale_band(scale: str) -> str:
    found = _pick(scale, SCALES)
    if found in DETAIL_SCALES:
        return found
    if found in MEDIUM_SCALES:
        return 'medium'
    if found in WIDE:
        return 'wide'
    return found

def _share(total: int, share: object, *, up: bool) -> int | None:
    if isinstance(share, bool) or not isinstance(share, (int, float)):
        return None
    if not math.isfinite(share):
        return None
    exact = total * float(share)
    return math.ceil(exact - 1e-09) if up else math.floor(exact + 1e-09)

def shot_mix_faults(prior: list[str], cameras: list[str], mix: dict, *, viewpoints: list[str] | None=None, scales: list[str] | None=None, dealt: list[str] | None=None, lower_or_rear: 'set[str] | frozenset[str] | None'=None, prior_numbers: list[int] | None=None) -> list[str]:
    if not mix or not cameras:
        return []
    frames = [str(c or '') for c in list(prior or []) + list(cameras)]
    total = len(frames)
    if total < 3:
        return []
    first_new = len(prior or [])
    numbers = list(prior_numbers or [])
    halves = [split_camera(c) for c in frames]
    families = [viewpoint_family(head) for head, _ in halves]
    bands = [scale_band(tail) for _, tail in halves]

    def name(i: int) -> str:
        if i >= first_new:
            return f'beat {i - first_new + 1}'
        return f'existing frame {(numbers[i] if i < len(numbers) else i + 1)}'
    fixed = any((str(v or '').strip() for v in viewpoints or []))
    out: list[str] = []
    if mix.get('distinct') is True and (not fixed):
        repeats = []
        for i in range(first_new, total):
            if not families[i] or not bands[i]:
                continue
            for j in range(i):
                if families[j] == families[i] and bands[j] == bands[i]:
                    repeats.append(f'{name(i)} repeats {name(j)} ({families[i]}, {bands[i]})')
                    break
        if repeats:
            out.append(f'{MIX_REPEAT}: ' + '; '.join(repeats))
    limit = mix.get('rear_in_a_row')
    if type(limit) is int and limit >= 1 and (not fixed):
        runs, streak = ([], 0)
        for i in range(total):
            streak = streak + 1 if families[i] in REAR_FAMILIES else 0
            if i >= first_new and streak > limit:
                runs.append(f'{name(i)} is frame {streak} in a row seen from behind')
        if runs:
            out.append(f'{MIX_REAR} (at most {limit}): ' + '; '.join(runs))
    closing = mix.get('ends_on_her')
    if type(closing) is int and closing >= 1:
        away = []
        for i in range(max(first_new, total - closing), total):
            scale = _pick(halves[i][1], SCALES)
            if scale not in CLOSING_SCALES or (not fixed and families[i] in CLOSING_AWAY):
                away.append(f"{name(i)} ({families[i] or 'no viewpoint'}, {scale or 'no scale'})")
        if away:
            out.append(f'{MIX_CLOSING} (the last {closing}): ' + '; '.join(away))
    flat = {str(x).strip().lower() for x in mix.get('frontal_scales') or []}
    if flat and (not fixed):
        square = []
        for i in range(first_new, total):
            scale = _pick(halves[i][1], SCALES)
            if families[i] in FRONTAL_FAMILIES and scale in flat:
                square.append(f'{name(i)} ({families[i]}, {scale})')
        if square:
            out.append(f'{MIX_FRONTAL}: ' + '; '.join(square))
    if sum((1 for b in bands if b)) * 2 < total:
        return out
    menu = {str(s).strip().lower() for s in scales or [] if s and str(s).strip()}
    menu &= set(SCALES)
    lower = set(lower_or_rear) if lower_or_rear is not None else set(LOWER_OR_REAR)
    known = [_pick(tail, SCALES) for _, tail in halves[:first_new]]
    known += [_pick(str(s or ''), SCALES) for s in dealt or []]
    per_six = max(1, (total + 5) // 6)

    def owed(group: set[str]) -> int:
        if menu and (not group & menu):
            return 0
        return max(0, per_six - sum((1 for s in known if s in group)))
    cap = _share(total, mix.get('detail_share'), up=True)
    if cap is not None and (not (menu and (not menu - DETAIL_SCALES))):
        used = sum((1 for b in bands if b in DETAIL_SCALES))
        forced = sum((1 for s in known if s in DETAIL_SCALES)) + owed(lower)
        if menu and (not menu & set(CLOSE) - DETAIL_SCALES):
            forced += owed(set(CLOSE))
        if used > cap and forced <= cap:
            out.append(f'{MIX_DETAIL}: {used} detail crops in {total} frames, at most {cap}')
    floor = _share(total, mix.get('medium_share'), up=False)
    if floor and (not menu or menu & MEDIUM_SCALES):
        have = sum((1 for b in bands if b == 'medium'))
        free = len(cameras) - len(dealt or []) - owed(set(CLOSE)) - owed(lower) - owed(set(WIDE))
        reach = sum((1 for s in known if s in MEDIUM_SCALES)) + max(0, free)
        if have < floor and reach >= floor:
            out.append(f'{MIX_MEDIUM}: {have} medium frames in {total} frames, at least {floor}')
    near = _share(total, mix.get('close_share'), up=False)
    if near and (not menu or menu & CLOSE_UP_SCALES):
        scales_all = [_pick(tail, SCALES) for _, tail in halves]
        have = sum((1 for s in scales_all if s in CLOSE_UP_SCALES))
        reach = sum((1 for s in scales_all[:first_new] if s in CLOSE_UP_SCALES)) + sum((1 for s in dealt or [] if _pick(str(s or ''), SCALES) in CLOSE_UP_SCALES)) + max(0, len(cameras) - len(dealt or []))
        if have < near and reach >= near:
            out.append(f'{MIX_CLOSE}: {have} close frames in {total} frames, at least {near}')
    return out

def _brief_of(shot: dict) -> str:
    return str(shot.get('brief') or shot.get('beat') or '')

def spec_report(shots: list[dict]) -> dict:
    faults: list[str] = []
    total = len(shots)
    halves = [split_camera(str(s.get('camera') or '')) for s in shots]
    scales = [_pick(tail, SCALES) for _, tail in halves]
    views = [_pick(head, list(CAMERA_PLACES)) or _pick(head, VIEWPOINTS) for head, _ in halves]
    unknown = [i + 1 for i, v in enumerate(scales) if not v]
    if unknown:
        faults.append(f"{len(unknown)} shot(s) name no scale this project publishes (shots {unknown[:6]}{('…' if len(unknown) > 6 else '')})")
    used_scales = {s for s in scales if s}
    used_views = {v for v in views if v}
    scale_floor = coverage_floor(total, SCALES)
    view_floor = coverage_floor(total, VIEWPOINTS)
    if len(used_scales) < scale_floor:
        missing = [s for s in SCALES if s not in used_scales]
        faults.append(f"{len(used_scales)} scale(s) used, {scale_floor} needed for {total} shots — unused: {', '.join(missing)}")
    if len(used_views) < view_floor:
        missing_v = [v for v in VIEWPOINTS if v not in used_views]
        faults.append(f"{len(used_views)} viewpoint(s) used, {view_floor} needed for {total} shots — unused: {', '.join(missing_v)}")
    bad = 0
    windows = max(0, total - (MIN_SHOTS_FOR_LADDER - 1))
    for start in range(windows):
        window = [s for s in scales[start:start + MIN_SHOTS_FOR_LADDER] if s]
        if not set(window) & CLOSE:
            bad += 1
        elif not set(window) & LOWER_OR_REAR:
            bad += 1
        elif not set(window) & WIDE:
            bad += 1
        elif any((window.count(s) > 2 for s in set(window))):
            bad += 1
    if bad:
        faults.append(f'{bad} of {windows} six-shot windows fail the scale quota')
    twins = []
    for i in range(1, total):
        a, b = (_brief_of(shots[i - 1]), _brief_of(shots[i]))
        if a and b:
            ratio = similar(a, b)
            if ratio >= SAME_PICTURE:
                twins.append((shots[i - 1].get('n', i), shots[i].get('n', i + 1), ratio))
    for a, b, ratio in twins:
        faults.append(f'shots {a} and {b} read as one photograph ({int(ratio * 100)}%)')
    dominant = max(((s, scales.count(s)) for s in used_scales), default=('', 0), key=lambda x: x[1])
    return {'shots': total, 'scales_used': len(used_scales), 'scales_needed': scale_floor, 'viewpoints_used': len(used_views), 'viewpoints_needed': view_floor, 'dominant_scale': dominant[0], 'dominant_share': round(100 * dominant[1] / max(1, total)), 'windows': windows, 'windows_failed': bad, 'window_pass_pct': round(100 * (windows - bad) / windows) if windows else None, 'clean': not faults, 'faults': faults}

def shots_of_scene(conn: sqlite3.Connection, scene_id: str) -> list[dict]:
    return [{'n': row['position'] + 1, 'camera': row['camera'] or '', 'beat': row['beat'] or '', 'brief': row['brief'] or ''} for row in rows(conn, 'SELECT position, camera, beat, brief FROM images WHERE scene_id = ? ORDER BY position', (scene_id,))]

def spec_report_for_scene(conn: sqlite3.Connection, scene_id: str) -> dict:
    report = spec_report(shots_of_scene(conn, scene_id))
    report['scene_id'] = scene_id
    return report
