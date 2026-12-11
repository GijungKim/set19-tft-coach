"""Roster tracker POC: infer buys from shop-slot diffs across frames.

State is built from transactions, not unit recognition:
- Shop slots are OCR'd each frame (names are printed on shop cards).
- Within a round, a slot going name -> empty while bench occupancy rises
  (or a tracked copy exists) is inferred as a BUY of that unit.
- Round changes reset the shop baseline (no buy inference across rounds).
- Bench/board identities start as placeholders and gain names from buys;
  star-ups are inferred when a buy matches an already-tracked unit.
Replay mode processes a folder of frames in filename order (sparse
sampling across rounds will mostly log round resets + shop baselines;
dense within-round frames are needed for buy inference).

OCR (v2): crop-based. Only the bottom HUD strip and the top-center
round strip are OCR'd (upscaled), which is much faster than full-frame
OCR at 3440x1440 and more accurate on small text. Coordinates are
converted back to full-frame fractions for the zone logic.
"""
import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import easyocr
import numpy as np
from PIL import Image

ROOT = Path('/mnt/a/tft-training')
STATE_PATH = ROOT / 'poc/roster-state.json'
PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
CAPTURE_WIN = '/mnt/c/Users/<windows-user>/AppData/Local/Temp/tft-probe/capture.png'

dd = json.loads((ROOT / 'data/raw/ddragon-16.24.1-tft-champion.json').read_text())['data']
KNOWN = {}
COSTS = {}
for v in dd.values():
    if v.get('name'):
        KNOWN[v['name'].lower()] = v['name']
        raw_cost = v.get('cost') or v.get('tier') or 0
        try:
            COSTS[v['name']] = int(raw_cost)
        except Exception:
            COSTS[v['name']] = 0

SHOP_CENTERS = [0.365, 0.435, 0.505, 0.575, 0.645]
BENCH_CENTERS = [0.285, 0.325, 0.365, 0.405, 0.45, 0.495, 0.54, 0.585, 0.63]

def load_state():
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {'round': None, 'level': None, 'gold': None, 'shop': [None] * 5,
            'bench': [{'slot': i, 'name': None, 'stars': 1} for i in range(9)],
            'purchases': [], 'events': []}

def save_state(state):
    STATE_PATH.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding='utf-8')

def _crop_tokens(reader, img, box, scale, W, H):
    x0, y0, x1, y1 = box
    crop = img.crop((x0, y0, x1, y1))
    if scale != 1:
        crop = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
    toks = []
    for b, t, c in reader.readtext(np.asarray(crop)):
        fx = (x0 + b[0][0] / scale) / W
        fy = (y0 + b[0][1] / scale) / H
        toks.append({'fx': fx, 'fy': fy, 'x': int(fx * W), 'y': int(fy * H), 'text': t})
    return toks

def ocr_frame(reader, path):
    img = Image.open(path)
    W, H = img.size
    hud = _crop_tokens(reader, img, (int(0.24 * W), int(0.73 * H), int(0.76 * W), H), 2, W, H)
    top = _crop_tokens(reader, img, (int(0.34 * W), 0, int(0.66 * W), int(0.09 * H)), 3, W, H)
    shop = [None] * 5
    for t in hud:
        hit = KNOWN.get(t['text'].strip().lower())
        if not hit:
            continue
        if t['fy'] > 0.78 and 0.30 < t['fx'] < 0.72:
            idx = min(range(5), key=lambda i: abs(SHOP_CENTERS[i] - t['fx']))
            if abs(SHOP_CENTERS[idx] - t['fx']) < 0.045:
                shop[idx] = hit
    rnd = level = gold = xp = None
    texts = [t['text'].strip().lower() for t in hud]
    planning = ('reroll' in texts) or ('buy xp' in texts) or ('buy' in texts and 'xp' in texts)
    for t in top:
        m = re.search(r'(\d)\s*-\s*(\d)', t['text'])
        if m and 1 <= int(m.group(1)) <= 6 and 1 <= int(m.group(2)) <= 7:
            rnd = f"{m.group(1)}-{m.group(2)}"
            break
    gold_cands = []
    for t in hud:
        txt = t['text'].strip()
        if level is None and txt.lower().startswith('lvl'):
            m = re.search(r'(\d+)', txt)
            if m:
                level = int(m.group(1))
        if xp is None:
            m = re.search(r'\b(\d{1,3})/(\d{1,3})\b', txt)
            if m:
                xp = f"{m.group(1)}/{m.group(2)}"
        if txt.isdigit() and 0.47 * W < t['x'] < 0.59 * W and 0.74 * H < t['y'] < 0.86 * H:
            dist = abs(t['fx'] - 0.52) + abs(t['fy'] - 0.795)
            gold_cands.append((dist, int(txt)))
    if gold_cands:
        gold = min(gold_cands)[1]
    arr = np.asarray(img.convert('L'), dtype=float)
    bench_slots = []
    for cx in BENCH_CENTERS:
        x0, x1 = int((cx - 0.018) * W), int((cx + 0.018) * W)
        y0, y1 = int(0.64 * H), int(0.72 * H)
        bench_slots.append(bool(arr[y0:y1, x0:x1].std() > 20))
    bench_filled = sum(bench_slots)
    return {'round': rnd, 'level': level, 'gold': gold, 'xp': xp, 'shop': shop,
            'bench_filled': bench_filled, 'bench_slots': bench_slots, 'planning': planning}

def apply_frame(state, obs, label):
    events = []
    if not obs.get('planning'):
        events.append(f'{label}: not planning phase (no shop HUD); frame skipped')
        state['events'].extend(events)
        return events
    rnd = obs['round']
    if rnd is None:
        if not any(obs['shop']):
            events.append(f'{label}: no round token and no shop (not in game?)')
            state['events'].extend(events)
            return events
        rnd = state['round'] or 'unknown'
        events.append(f'{label}: round token missed; treating as continuation of {rnd}')
    if state['round'] is not None and rnd != state['round']:
        events.append(f'{label}: ROUND {state["round"]} -> {rnd} (shop baseline reset)')
        state['shop'] = obs['shop'][:]
        for s in state['bench']:
            s['present'] = None
    else:
        prev_shop = state['shop']
        bench_now_filled = state.get('bench_filled_prev')
        for i in range(5):
            before, after = prev_shop[i], obs['shop'][i]
            if before and not after:
                # slot emptied within same round: buy (or roll-away, distinguished by bench delta in live dense sampling)
                tracked = [s for s in state['bench'] if s['name'] == before] + \
                          [s for s in state.get('board', []) if s['name'] == before]
                if tracked:
                    tracked[0]['stars'] = min(3, tracked[0].get('stars', 1) + 1)
                    events.append(f'{label}: STAR-UP inferred for {before} (now {tracked[0]["stars"]}*)')
                else:
                    slot = next((s for s in state['bench'] if not s['name']), None)
                    if slot is not None:
                        slot['name'] = before
                    events.append(f'{label}: BUY inferred {before} (shop slot {i})')
                state['purchases'].append({'round': rnd, 'unit': before, 'frame': label})
            elif after and not before:
                events.append(f'{label}: shop slot {i} appeared {after} (reroll/new shop)')
        state['shop'] = obs['shop'][:]
    state['round'] = rnd
    if obs['level'] is not None:
        state['level'] = obs['level']
    if obs['gold'] is not None:
        state['gold'] = obs['gold']
    if obs.get('bench_slots'):
        for s, filled in zip(state['bench'], obs['bench_slots']):
            s['present'] = filled
    state['bench_filled_prev'] = obs['bench_filled']
    state['events'].extend(events)
    return events

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--replay', default=None, help='folder of frames in filename order')
    ap.add_argument('--watch-seconds', type=int, default=0)
    args = ap.parse_args()
    reader = easyocr.Reader(['en'], gpu=True, verbose=False)
    state = load_state()
    if args.replay:
        frames = sorted(Path(args.replay).glob('*.png'))
        print(f'replay frames: {len(frames)}')
        for f in frames:
            obs = ocr_frame(reader, f)
            ev = apply_frame(state, obs, f.name)
            print(f'--- {f.name}: round={obs["round"]} shop={obs["shop"]} bench_filled={obs["bench_filled"]}')
            for e in ev:
                print('   ', e)
            save_state(state)
    elif args.watch_seconds > 0:
        deadline = time.time() + args.watch_seconds
        n = 0
        while time.time() < deadline:
            subprocess.run([PS, '-NoProfile', '-Command', 'Start-ScheduledTask -TaskName TftCapture'], check=False)
            time.sleep(7)
            obs = ocr_frame(reader, CAPTURE_WIN)
            ev = apply_frame(state, obs, f'watch{n}')
            print(f'--- watch{n}: round={obs["round"]} shop={obs["shop"]} bench_filled={obs["bench_filled"]}')
            for e in ev:
                print('   ', e)
            save_state(state)
            n += 1
            time.sleep(8)
    print('final state:', json.dumps({k: state[k] for k in ('round', 'level', 'gold', 'shop', 'purchases') if k in state}, ensure_ascii=False))
    print('bench:', state['bench'])

if __name__ == '__main__':
    main()
