"""One loop iteration: capture -> OCR state -> model plan (sanitized) -> live-plan.json.
Bench/board unit naming is not yet automated (counts only); shop units come from OCR text.
"""
import json
import re
import subprocess
import time
from pathlib import Path

import easyocr
import torch
from PIL import Image
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path('/mnt/a/tft-training')
BASE = 'Qwen/Qwen3-0.6B'
ADAPTER = ROOT / 'models/qwen3-0.6b-lora-v2/final'
CAPTURE = '/mnt/c/Users/<windows-user>/AppData/Local/Temp/tft-probe/capture.png'
PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
SYSTEM = (
    'You are a Challenger-level TFT Set 19 coach controlling an autoplaying tool. '
    'Read the state and answer with exactly one JSON object as requested.'
)

def _ids(enc):
    try:
        return enc['input_ids']
    except Exception:
        return enc

def clean(name):
    return re.sub(r'\s*\d+g$', '', str(name)).strip()

# 1. fresh capture via interactive-session scheduled task
subprocess.run([PS, '-NoProfile', '-Command', 'Start-ScheduledTask -TaskName TftCapture'], check=False)
time.sleep(7)
img = Image.open(CAPTURE)
W, H = img.size
print(f'capture: {W}x{H}')

# 2. OCR
reader = easyocr.Reader(['en'], gpu=True, verbose=False)
results = reader.readtext(CAPTURE)
tokens = []
for bbox, text, conf in results:
    tokens.append({'x': int(bbox[0][0]), 'y': int(bbox[0][1]), 'text': text, 'conf': float(conf)})
del reader
torch.cuda.empty_cache()

dd = json.loads((ROOT / 'data/raw/ddragon-16.24.1-tft-champion.json').read_text())['data']
known = {}
for v in dd.values():
    if v.get('name'):
        known[v['name'].lower()] = v['name']

shop = []
for t in sorted(tokens, key=lambda t: t['x']):
    if t['y'] > 0.78 * H and 0.28 * W < t['x'] < 0.78 * W:
        hit = known.get(t['text'].strip().lower())
        if hit and hit not in shop:
            shop.append(hit)
round_name = 'unknown'
level = 'unknown'
gold = 'unknown'
for t in tokens:
    txt = t['text'].strip()
    if re.fullmatch(r'\d-\d', txt) and t['y'] < 0.12 * H:
        round_name = txt
    if txt.lower().startswith('lvl'):
        m = re.search(r'(\d+)', txt)
        if m:
            level = m.group(1)
    if txt.replace('/', '').isdigit() and t['y'] > 0.75 * H and 0.4 * W < t['x'] < 0.55 * W and '/' not in txt:
        gold = txt
print(f'OCR state: round={round_name} level={level} gold={gold} shop={shop}')

# bench occupancy count (9 fixed slots, pixel variance heuristic)
import numpy as np
arr = np.asarray(img.convert('L'), dtype=float)
centers = [0.285, 0.325, 0.365, 0.405, 0.45, 0.495, 0.54, 0.585, 0.63]
bench_filled = 0
for cx in centers:
    x0 = int((cx - 0.018) * W); x1 = int((cx + 0.018) * W)
    y0 = int(0.60 * H); y1 = int(0.73 * H)
    if arr[y0:y1, x0:x1].std() > 12:
        bench_filled += 1
print(f'bench filled slots (heuristic): {bench_filled}/9')

prompt = f"""Round plan: save/level/roll, which shop units to buy, which bench units to sell, which units to field (in) or bench (out), who carries, what items to build on whom, and who fronts. Think briefly, then answer with JSON {{"action": "save|level|roll", "buy": [], "sell": [], "in": [], "out": [], "carry": "", "items": {{}}, "front": []}}.
Round {round_name}. Level {level}, gold {gold}, HP unknown, max units {level if str(level).isdigit() else 'unknown'}. Streak: unknown.
Top-4 benchmark at this round: level 6.6, HP 72.
Target comp: not chosen yet.
On board: deployed units (names not yet readable by OCR).
Bench: {bench_filled} units (names not yet readable by OCR).
Shop: {', '.join(shop) if shop else 'empty'}.
Key traits: see screenshot."""

tok = AutoTokenizer.from_pretrained(BASE)
if tok.pad_token is None:
    tok.pad_token = tok.eos_token
base = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.bfloat16, attn_implementation='sdpa').cuda()
model = PeftModel.from_pretrained(base, str(ADAPTER)).eval()
msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}]
prompt_ids = _ids(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True))
input_ids = torch.tensor([prompt_ids], device='cuda')
with torch.no_grad():
    out = model.generate(input_ids, max_new_tokens=320, do_sample=False, pad_token_id=tok.pad_token_id)
gen = tok.decode(out[0][len(prompt_ids):], skip_special_tokens=True).strip()
print('=== GENERATION ===')
print(gen)
think = gen.split('</think>')[0].replace('<think>', '').strip()
plan = None
m = re.search(r'\{.*\}', gen.split('</think>')[-1], re.S)
if m:
    plan = json.loads(m.group(0))

roster = set(known.values()) | set(shop)
dropped = []
if plan:
    def sanitize_list(field, allowed):
        keep = []
        for v in plan.get(field) or []:
            c = clean(v)
            if c in allowed:
                keep.append(c)
            else:
                dropped.append(f'{field}:{v}')
        plan[field] = keep
    sanitize_list('buy', set(shop))
    sanitize_list('sell', roster)
    sanitize_list('in', roster)
    sanitize_list('out', roster)
    sanitize_list('front', roster)
    overlap = set(plan.get('sell') or []) & set(plan.get('in') or [])
    if overlap:
        dropped.append(f'sell∩in:{sorted(overlap)}')
        plan['sell'] = [x for x in plan['sell'] if x not in overlap]
    if clean(plan.get('carry') or '') not in roster:
        dropped.append(f"carry:{plan.get('carry')}")
        plan['carry'] = ''
    else:
        plan['carry'] = clean(plan['carry'])
    items = plan.get('items') or {}
    plan['items'] = {clean(u): [clean(i) for i in its] for u, its in items.items() if clean(u) in roster}
print('sanitized:', json.dumps(plan, ensure_ascii=False))
print('dropped:', dropped)
record = {'meta': {'round': round_name, 'level': level, 'gold': gold, 'shop': shop}, 'think': think, 'plan': plan, 'raw': gen}
(ROOT / 'poc/live-plan.json').write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding='utf-8')
print('saved live-plan.json')
