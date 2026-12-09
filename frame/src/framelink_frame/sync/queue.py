"""
Display queue builder.

Takes the full pool of photo metadata, applies filters, scores each photo
by a time-decay formula, then samples and produces a list of "slots" where
each slot is either:
  - a single landscape/square photo
  - a portrait pair (two 9:16 photos shown side-by-side as ~16:9)

Portrait pairing priority (configurable):
  same_album_same_day > same_album > any > solo-with-blurred-fill

Score formula (no reset ever needed):
  score = hours_since_last_shown / (1 + view_count)^0.6
  → never-shown photos get score ≈ 1_000_000 (highest priority)
  → as time passes without showing, score naturally rises again
"""
from __future__ import annotations

import logging
import math
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta

from ..config import config, LayoutConfig, FiltersConfig
from .cache import Slot
from .icloud import PhotoMeta

log = logging.getLogger(__name__)

PORTRAIT_THRESHOLD = 1.0   # height/width > this → portrait
DOWNLOAD_INTERVAL_MINUTES = 120.0  # target: keep 2 h of display pre-cached


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def calculate_score(
    view_count: int,
    last_seen_at: datetime | None,
    now: datetime,
    seasonal_multiplier: float = 1.0,
) -> float:
    """
    Higher score = more likely to be shown next.
    Never-shown photos have the highest possible score.
    Photos shown long ago rank above recently shown ones.
    seasonal_multiplier (0..1) down-weights out-of-season photos.
    """
    if last_seen_at is None:
        hours_since = 1_000_000.0
    else:
        hours_since = max(0.0, (now - last_seen_at).total_seconds() / 3600)
    return (hours_since / (1 + view_count) ** 0.6) * seasonal_multiplier


def _seasonal_multiplier(photo_doy: int, now_doy: int, cfg) -> float:
    """
    Soft seasonal score multiplier based on day-of-year distance.
    Photos within the season window get 1.0; photos outside get (1-weight).
    A smoothstep transition zone (transition_days wide) avoids hard cuts.
    """
    half_window = cfg.window_months * 30 / 2
    dist = abs(photo_doy - now_doy)
    dist = min(dist, 365 - dist)  # wrap around year boundary
    if dist <= half_window:
        return 1.0
    if dist >= half_window + cfg.transition_days:
        return 1.0 - cfg.weight
    t = (dist - half_window) / cfg.transition_days  # 0..1
    smooth = t * t * (3 - 2 * t)                    # smoothstep
    return 1.0 - cfg.weight * smooth


def needed_cache_size(interval_minutes: float) -> int:
    """
    Number of photos to keep downloaded so that 2 hours of display is
    pre-cached without hitting the network.  Doubled to account for portrait
    pairs (each slot may need 2 photos).
    """
    slots = math.ceil(DOWNLOAD_INTERVAL_MINUTES / max(interval_minutes, 0.01))
    return slots * 2


# ---------------------------------------------------------------------------
# Queue builder
# ---------------------------------------------------------------------------

def build_queue(
    photos: dict[str, PhotoMeta],
    view_history: dict[str, tuple[int, datetime | None]] | None = None,
    max_slots: int | None = None,
) -> list[Slot]:
    """
    Filter, score-sample, pair, and return a display queue.

    photos       — full photo pool {guid: PhotoMeta}
    view_history — {guid: (view_count, last_seen_at)} from DB; None = no history
    max_slots    — cap on number of returned slots; None = no cap
    """
    pool = list(photos.values())
    pool = _apply_filters(pool, config.filters)
    pool = _apply_exclusions(pool, set(config.filters.excluded_photos))
    pool = _apply_album_exclusions(pool, set(config.filters.excluded_albums))

    if not pool:
        log.warning("Queue builder: pool is empty after filters")
        return []

    # Score = how long ago and how often a photo was shown (see calculate_score)
    now = datetime.now(timezone.utc)
    now_doy = now.timetuple().tm_yday
    vh = view_history or {}
    sc = config.filters.date_range.seasonal
    seasonal_enabled = (config.filters.date_range.mode == "seasonal" and sc.enabled)

    def score_of(p: PhotoMeta) -> float:
        vc, last_seen = vh.get(p.guid, (0, None))
        s_mult = 1.0
        if seasonal_enabled and p.captured_at:
            s_mult = _seasonal_multiplier(p.captured_at.timetuple().tm_yday, now_doy, sc)
        return calculate_score(vc, last_seen, now, s_mult)

    order = config.rotation.order
    if config.filters.album_shares or config.filters.people_share is not None:
        n_slots = max_slots if max_slots is not None else len(_pair_portraits(pool, config.layout))
        slots = _shared_slots(pool, n_slots, config.filters.album_shares, score_of)
        if order == "random":
            slots = _interleave(slots, lambda sl: photos[_first_guid(sl)].token)
        elif order == "album_grouped":
            slots.sort(key=lambda sl: photos[_first_guid(sl)].token)
    else:
        # Sample a working set large enough for portrait pairing, then truncate to max_slots
        if max_slots is not None and len(pool) > max_slots * 2:
            pool = _weighted_sample(pool, [score_of(p) for p in pool], max_slots * 2)
        slots = _pair_portraits(pool, config.layout)
        if order == "random":   # pairing lists portraits first; truncating would favour them
            slots = _interleave(slots, lambda sl: photos[_first_guid(sl)].token)

    if order == "chronological":
        slots.sort(key=_slot_date(photos))

    if max_slots is not None:
        slots = slots[:max_slots]

    log.info(
        "Queue built: %d slot(s) from %d photo(s) (order=%s)",
        len(slots), len(pool), order,
    )
    return slots


def _weighted_sample(
    population: list[PhotoMeta],
    weights: list[float],
    k: int,
) -> list[PhotoMeta]:
    """
    Weighted sampling without replacement using the Efraimidis-Spirakis
    reservoir algorithm: each item gets key = U^(1/w), pick top-k.
    """
    if k >= len(population):
        return population[:]
    keyed = [
        (random.random() ** (1.0 / max(w, 1e-10)), p)
        for p, w in zip(population, weights)
    ]
    keyed.sort(reverse=True)
    return [p for _, p in keyed[:k]]


# ---------------------------------------------------------------------------
# Album shares
# ---------------------------------------------------------------------------

def _album_quotas(pool: list[PhotoMeta], shares: dict[str, int]) -> dict[str, float]:
    """Fraction of the slots per album (sums to 1). Set shares count as they are; the rest is split
    among the other albums by photo count. Above 100 %, or with no other album, set shares are scaled."""
    counts = Counter(p.token for p in pool)
    fixed = {t: shares[t] / 100 for t in counts if t in shares}
    free = {t: n for t, n in counts.items() if t not in fixed}
    total = sum(fixed.values())
    if fixed and (not free or total >= 1):
        return {**{t: v / total for t, v in fixed.items()}, **{t: 0.0 for t in free}}
    n_free = sum(free.values())
    return {**fixed, **{t: (1 - total) * n / n_free for t, n in free.items()}}


def _slot_counts(quotas: dict[str, float], n_slots: int) -> dict[str, int]:
    """Whole slots per album, n_slots in total. Systematic sampling: each album gets its quota rounded
    up or down at random, so it is right on average even when a queue has only a few slots."""
    start, reached, used = random.random(), 0.0, 0
    result = {}
    for token, quota in quotas.items():
        reached += quota * n_slots
        take = 0
        while used < n_slots and start + used < reached:
            take, used = take + 1, used + 1
        result[token] = take
    if used < n_slots:   # float rounding at the very end
        result[max(quotas, key=quotas.get)] += n_slots - used
    return result


def _shared_slots(pool: list[PhotoMeta], n_slots: int, shares: dict[str, int], score_of) -> list[Slot]:
    slots: list[Slot] = []
    for token, k in _slot_counts(_album_quotas(pool, shares), n_slots).items():
        if k:
            slots += _album_slots([p for p in pool if p.token == token], k, score_of)
    return slots


def _is_people(p: PhotoMeta) -> bool:
    return p.face_area is not None and p.face_area >= config.filters.people_min_face_area


def _album_slots(album: list[PhotoMeta], k: int, score_of) -> list[Slot]:
    """k slots from one album. With a people share, that part of them shows people (paired among
    themselves); an album without people photos, or with only people photos, is not split."""
    share = config.filters.people_share
    people = [p for p in album if _is_people(p)]
    rest = [p for p in album if not _is_people(p)]
    if share is None or not people or not rest:
        return _draw(album, k, score_of)
    want = k * share / 100
    n_people = int(want) + (random.random() < want - int(want))   # rounded at random: right on average
    people_guids = {p.guid for p in people}
    own = _draw(people, n_people, score_of) + _draw(rest, k - n_people, score_of)
    return _interleave(own, lambda sl: _first_guid(sl) in people_guids)


def _draw(photos: list[PhotoMeta], k: int, score_of) -> list[Slot]:
    """k slots from these photos: weighted sample, pairing, shuffle. A small group with many slots repeats."""
    if not k or not photos:
        return []
    picked = _weighted_sample(photos, [score_of(p) for p in photos], min(2 * k, len(photos)))
    own = _pair_portraits(picked, config.layout)
    random.shuffle(own)
    return [own[i % len(own)] for i in range(k)]


def _first_guid(slot: Slot) -> str:
    return slot["guid"] if slot["type"] == "single" else slot["guids"][0]


def _interleave(slots: list[Slot], key) -> list[Slot]:
    """Spread slots of different groups (albums) evenly, in random order within each group.
    A plain shuffle leaves runs of ten from one album."""
    groups: dict = defaultdict(list)
    for slot in slots:
        groups[key(slot)].append(slot)
    keyed = []
    for items in groups.values():
        random.shuffle(items)
        offset = random.random()
        keyed += [((i + offset) / len(items), slot) for i, slot in enumerate(items)]
    keyed.sort(key=lambda pair: pair[0])
    return [slot for _, slot in keyed]


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------

def _apply_filters(pool: list[PhotoMeta], filters: FiltersConfig) -> list[PhotoMeta]:
    mode = filters.date_range.mode
    if mode == "all":
        return pool

    now = datetime.now(timezone.utc)

    if mode == "recent":
        years = filters.date_range.recent_years or 3
        cutoff = now - timedelta(days=years * 365)
        pool = [p for p in pool if p.captured_at and p.captured_at >= cutoff]

    # "seasonal" mode: no hard filter — weighting is handled via score multiplier
    # in the sampling step above. Photos without a date always pass through.

    return pool


def _apply_exclusions(pool: list[PhotoMeta], excluded: set[str]) -> list[PhotoMeta]:
    if not excluded:
        return pool
    return [p for p in pool if p.guid not in excluded]


def _apply_album_exclusions(pool: list[PhotoMeta], excluded_tokens: set[str]) -> list[PhotoMeta]:
    if not excluded_tokens:
        return pool
    return [p for p in pool if p.token not in excluded_tokens]


# ---------------------------------------------------------------------------
# Portrait pairing
# ---------------------------------------------------------------------------

def _pair_portraits(pool: list[PhotoMeta], layout: LayoutConfig) -> list[Slot]:
    if not layout.portrait_pairing:
        return [_single_slot(p) for p in pool]

    pref = layout.portrait_pair_preference
    portraits = [p for p in pool if _is_portrait(p)]
    landscapes = [p for p in pool if not _is_portrait(p)]

    slots: list[Slot] = []
    used: set[str] = set()

    for photo in portraits:
        if photo.guid in used:
            continue
        partner = _find_partner(photo, portraits, used, pref, layout.pair_same_scene_seconds)
        if partner:
            slots.append({"type": "pair", "guids": [photo.guid, partner.guid]})
            used.add(photo.guid)
            used.add(partner.guid)
        else:
            slots.append(_single_slot(photo))
            used.add(photo.guid)

    for photo in landscapes:
        slots.append(_single_slot(photo))

    return slots


def _find_partner(
    photo: PhotoMeta,
    pool: list[PhotoMeta],
    used: set[str],
    pref: str,
    same_scene_seconds: int = 0,
) -> PhotoMeta | None:
    # Shots of the same scene are out before any preference counts. Pictures taken seconds apart look alike
    # even when the framing differs, which an image hash does not see. Photos without a date are never excluded.
    def same_scene(p: PhotoMeta) -> bool:
        return (same_scene_seconds > 0 and photo.captured_at is not None and p.captured_at is not None
                and abs((photo.captured_at - p.captured_at).total_seconds()) <= same_scene_seconds)

    candidates = [p for p in pool if p.guid != photo.guid and p.guid not in used and not same_scene(p)]

    def score(p: PhotoMeta) -> int:
        if pref == "same_album_same_day":
            if p.token == photo.token and _same_day(p, photo):
                return 3
            if p.token == photo.token:
                return 2
            return 1
        elif pref == "same_album":
            return 2 if p.token == photo.token else 1
        return 1  # "any"

    if not candidates:
        return None

    best_score = max(score(p) for p in candidates)
    best = [p for p in candidates if score(p) == best_score]
    return random.choice(best)


def _same_day(a: PhotoMeta, b: PhotoMeta) -> bool:
    if not a.captured_at or not b.captured_at:
        return False
    return a.captured_at.date() == b.captured_at.date()


def _is_portrait(p: PhotoMeta) -> bool:
    return p.height > p.width if p.width else False


def _single_slot(p: PhotoMeta) -> Slot:
    return {"type": "single", "guid": p.guid}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _slot_date(photos: dict[str, PhotoMeta]):
    def key(slot: Slot):
        guids = [slot["guid"]] if slot["type"] == "single" else slot["guids"]
        dates = [photos[g].captured_at for g in guids if g in photos and photos[g].captured_at]
        return min(dates) if dates else datetime.min.replace(tzinfo=timezone.utc)
    return key


def active_guids(slots: list[Slot]) -> set[str]:
    result: set[str] = set()
    for slot in slots:
        if slot["type"] == "single":
            result.add(slot["guid"])
        else:
            result.update(slot["guids"])
    return result
