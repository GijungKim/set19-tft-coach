"""Deterministic, OCR-grounded coach rules.

Primary plan source for the live watcher. Uses only what OCR/tracking
actually observed this frame: round, level, gold, shop contents (with
DDragon costs), and units tracked as bought via shop-slot diffs.
No bench/board identity claims: those are not reliably observable.
"""
from collections import Counter

LEVEL_TIMINGS = [((2, 5), 5), ((3, 2), 6), ((4, 1), 7), ((4, 5), 8), ((5, 4), 9)]


def _stage(round_s):
    try:
        a, b = str(round_s).split('-')
        return int(a), int(b)
    except Exception:
        return (None, None)


def build_plan(round_s, level, gold, shop, owned_counts, costs, xp=None):
    stage, minor = _stage(round_s)
    shop_names = [s for s in shop if s]
    shop_counts = Counter(shop_names)
    notes = []

    starup, pairs, progress = [], [], []
    for unit in shop_counts:
        owned = owned_counts.get(unit, 0)
        if owned in (2, 8):
            starup.append(unit)
        elif shop_counts[unit] >= 2:
            pairs.append(unit)
        elif owned >= 3 and costs.get(unit, 9) <= 3:
            progress.append(unit)

    def by_cost(names):
        return sorted(names, key=lambda u: (-costs.get(u, 0), u))

    buys = []
    remaining = gold
    for group, label in ((starup, 'star-up'), (pairs, 'pair'), (progress, 'progress')):
        for unit in by_cost(group):
            cost = costs.get(unit, 0)
            if remaining is not None and cost > remaining:
                notes.append(f'{unit}: {label} but costs {cost}g > gold left')
                continue
            buys.append(unit)
            if remaining is not None:
                remaining -= cost
            if label == 'star-up':
                stars = '2-star' if owned_counts.get(unit, 0) == 2 else '3-star'
                notes.append(f'{unit}: completes {stars} (tracked {owned_counts.get(unit, 0)} copies)')
            elif label == 'pair':
                notes.append(f'{unit}: shop pair')
            else:
                notes.append(f'{unit}: progress (tracked {owned_counts.get(unit, 0)} copies)')

    sell = []
    if stage is not None and stage >= 4:
        for unit, cnt in sorted(owned_counts.items()):
            if cnt == 1 and costs.get(unit, 9) == 1:
                sell.append(unit)
        if sell:
            notes.append('late 1-cost singles (tracked) are typical sell fodder')

    level_target = None
    if stage is not None:
        for (cond, tgt) in LEVEL_TIMINGS:
            if (stage, minor) >= cond:
                level_target = tgt
    late_roll = stage is not None and stage >= 5 and (level or 0) >= 8
    level_due = level_target is not None and level is not None and level < level_target
    if xp:
        notes.append(f'XP {xp} toward next level')

    if gold is None:
        action = '—'
        notes.append('gold not read this frame')
    elif late_roll and gold >= 10:
        action = 'ROLL'
        notes.append('late game at level 8+: roll for upgrades instead of holding 50')
    elif level_due and gold >= 30:
        action = 'LEVEL'
        notes.append(f'level timing: target level {level_target} by now, still keep gold buffer')
    elif starup and any(u in buys for u in starup):
        action = 'BUY'
        notes.append('complete the star-up first, then back to saving')
    elif gold >= 50:
        action = 'SAVE'
        notes.append(f'holding {gold}g: +5 interest')
    elif gold >= 40:
        action = 'SAVE'
        notes.append(f'{gold}g: 50g breakpoint (+5 interest) is within reach')
    elif gold >= 30:
        action = 'SAVE'
        notes.append(f'{gold}g: +3 interest now, save toward 50')
    elif gold >= 10:
        action = 'SAVE'
        notes.append(f'{gold}g: +1 interest, save toward 30')
    else:
        action = 'SAVE'
        notes.append(f'{gold}g: below interest breakpoints - only completion buys')

    if level_due and action != 'LEVEL':
        notes.append(f'level timing: target {level_target} (now {level}) - level when gold allows')
    notes.append('buy calls use tracked buys (shop-diff inference; fast reroll buys can be missed)')
    notes.append('bench/board names unverified - coach uses shop + tracked buys only')

    plan = {'action': action, 'buy': buys, 'sell': sell, 'in': [], 'out': [],
            'carry': '', 'items': {}, 'front': []}
    return plan, notes
