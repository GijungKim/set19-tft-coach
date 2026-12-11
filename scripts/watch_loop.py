"""Automatic watcher v2: capture -> OCR/tracker -> rules plan (+ model draft) -> live-plan.json.

Primary plan is deterministic (coach_rules.build_plan) from OCR-grounded
facts. The Qwen LoRA runs only when round/shop changes and its output is
stored as a strictly sanitized draft suggestion under `model`.
Runs resident in WSL: EasyOCR + Qwen LoRA stay loaded. Each iteration
drops a capture-request file picked up by the Windows-side capture
watcher task (WSL interop is unavailable in this instance).
Stop: touch poc/stop-watch or let --seconds expire.
"""
import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import roster_tracker as rt  # noqa: E402
from coach_rules import build_plan  # noqa: E402

import easyocr  # noqa: E402
import torch  # noqa: E402
from peft import PeftModel  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

ROOT = Path('/mnt/a/tft-training')
BASE = 'Qwen/Qwen3-0.6B'
ADAPTER = ROOT / 'models/qwen3-0.6b-lora-v2/final'
CAPTURE = '/mnt/c/Users/<windows-user>/AppData/Local/Temp/tft-probe/capture.png'
REQUEST = ROOT / 'poc/capture-request'
PLAN_PATH = ROOT / 'poc/live-plan.json'
STOP_FILE = ROOT / 'poc/stop-watch'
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

def fresh_state():
    return {'round': None, 'level': None, 'gold': None, 'shop': [None] * 5,
            'bench': [{'slot': i, 'name': None, 'stars': 1} for i in range(9)],
            'purchases': [], 'events': [], 'bench_filled_prev': 0}

def empty_plan():
    return {'action': '—', 'buy': [], 'sell': [], 'in': [], 'out': [],
            'carry': '', 'items': {}, 'front': []}

def write_record(meta, plan, notes, model, think, raw):
    record = {'meta': meta, 'plan': plan, 'notes': notes, 'model': model,
              'think': think, 'raw': raw}
    PLAN_PATH.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding='utf-8')
    return record

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seconds', type=int, default=1800)
    args = ap.parse_args()
    STOP_FILE.unlink(missing_ok=True)
    reader = easyocr.Reader(['en'], gpu=True, verbose=False)
    tok = AutoTokenizer.from_pretrained(BASE)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    base = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.bfloat16, attn_implementation='sdpa').cuda()
    model = PeftModel.from_pretrained(base, str(ADAPTER)).eval()
    state = fresh_state()
    rt.save_state(state)
    print('watcher v2 started (fresh roster state)', flush=True)
    write_record(
        {'round': None, 'level': None, 'gold': None, 'xp': None, 'shop': [], 'shop_names': [],
         'status': 'waiting for game (no shop HUD read yet)', 'updated': time.strftime('%H:%M:%S')},
        empty_plan(), ['Waiting for a planning-phase frame with a visible shop.'], None, '', '')
    deadline = time.time() + args.seconds
    prev_rules_sig = None
    prev_model_sig = None
    model_plan = None
    model_think = ''
    model_raw = ''
    waiting_since = 0.0
    while time.time() < deadline and not STOP_FILE.exists():
        try:
            prev_mtime = Path(CAPTURE).stat().st_mtime
        except Exception:
            prev_mtime = 0
        REQUEST.write_text(str(time.time()), encoding='utf-8')
        for _ in range(40):
            time.sleep(0.5)
            try:
                if Path(CAPTURE).stat().st_mtime > prev_mtime:
                    break
            except Exception:
                pass
        try:
            if Path(CAPTURE).stat().st_mtime == prev_mtime:
                time.sleep(2)
                continue
        except Exception:
            pass
        t0 = time.time()
        try:
            obs = rt.ocr_frame(reader, CAPTURE)
        except Exception as e:
            print(f'ocr error: {e}', flush=True)
            time.sleep(2)
            continue
        events = rt.apply_frame(state, obs, 'watch')
        rt.save_state(state)
        for e in events:
            print('event:', e, flush=True)
        print(f"obs round={obs.get('round')} level={obs.get('level')} gold={obs.get('gold')} xp={obs.get('xp')} planning={obs.get('planning')} shop={obs['shop']} bench_filled={obs.get('bench_filled')} ocr_ms={int((time.time() - t0) * 1000)}", flush=True)
        if not obs.get('planning'):
            if time.time() - waiting_since > 15:
                waiting_since = time.time()
                write_record(
                    {'round': state.get('round'), 'level': state.get('level'), 'gold': state.get('gold'),
                     'xp': obs.get('xp'), 'shop': [], 'shop_names': [],
                     'status': 'waiting for shop HUD (combat / tabbed away / lobby)',
                     'updated': time.strftime('%H:%M:%S')},
                    empty_plan(), ['No shop HUD in OCR this frame - showing waiting state, last rules plan cleared.'],
                    None, '', '')
            time.sleep(2)
            continue
        waiting_since = 0.0
        round_eff = obs['round'] or state.get('round')
        shop_names = [s for s in obs['shop'] if s]
        if not round_eff or not shop_names:
            print('skip plan: missing round or empty shop OCR (keeping last plan)', flush=True)
            time.sleep(2)
            continue
        level = obs['level'] if obs['level'] is not None else state.get('level')
        gold = obs['gold'] if obs['gold'] is not None else state.get('gold')
        owned_counts = Counter(p['unit'] for p in state.get('purchases', []))
        rules_plan, notes = build_plan(round_eff, level, gold, obs['shop'], owned_counts, rt.COSTS, obs.get('xp'))
        rules_sig = (round_eff, tuple(obs['shop']), gold, level, tuple(rules_plan['buy']))
        model_sig = (round_eff, tuple(obs['shop']))
        if model_sig != prev_model_sig:
            prev_model_sig = model_sig
            owned_names = set(owned_counts)
            buy_line = ', '.join(f"{n} {rt.COSTS.get(n, '?')}g" for n in shop_names)
            prompt = f"""Round plan: save/level/roll, which shop units to buy, which bench units to sell, which units to field (in) or bench (out), who carries, what items to build on whom, and who fronts. Think briefly, then answer with JSON {{"action": "save|level|roll", "buy": [], "sell": [], "in": [], "out": [], "carry": "", "items": {{}}, "front": []}}.
Round {round_eff}. Level {level}, gold {gold}, HP unknown, max units {level if str(level).isdigit() else 'unknown'}. Streak: unknown.
Top-4 benchmark at this round: level 6.6, HP 72.
Target comp: not chosen yet.
On board: unknown (not tracked).
Bench: bought so far tracked from shop diffs (unverified): {', '.join(sorted(owned_names)) or 'none tracked yet'}.
Shop: {buy_line}.
Rules coach (grounded): action {rules_plan['action']}; buy {', '.join(rules_plan['buy']) or 'none'}."""
            msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}]
            prompt_ids = _ids(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True))
            input_ids = torch.tensor([prompt_ids], device='cuda')
            with torch.no_grad():
                out = model.generate(input_ids, max_new_tokens=320, do_sample=False, pad_token_id=tok.pad_token_id)
            gen = tok.decode(out[0][len(prompt_ids):], skip_special_tokens=True).strip()
            model_raw = gen
            model_think = gen.split('</think>')[0].replace('<think>', '').strip()
            raw_plan = None
            m = re.search(r'\{.*\}', gen.split('</think>')[-1], re.S)
            if m:
                try:
                    raw_plan = json.loads(m.group(0))
                except Exception:
                    raw_plan = None
            dropped = []
            model_plan = None
            if raw_plan:
                model_plan = dict(raw_plan)
                allowed_any = set(shop_names) | owned_names
                def sanitize_list(field, allowed):
                    keep = []
                    for v in model_plan.get(field) or []:
                        c = clean(v)
                        if c in allowed:
                            keep.append(c)
                        else:
                            dropped.append(f'{field}:{v}')
                    model_plan[field] = keep
                sanitize_list('buy', set(shop_names))
                sanitize_list('sell', owned_names)
                sanitize_list('in', allowed_any)
                sanitize_list('out', owned_names)
                sanitize_list('front', allowed_any)
                overlap = set(model_plan.get('sell') or []) & set(model_plan.get('in') or [])
                if overlap:
                    dropped.append(f'sell∩in:{sorted(overlap)}')
                    model_plan['sell'] = [x for x in model_plan['sell'] if x not in overlap]
                if clean(model_plan.get('carry') or '') not in allowed_any:
                    dropped.append(f"carry:{model_plan.get('carry')}")
                    model_plan['carry'] = ''
                else:
                    model_plan['carry'] = clean(model_plan['carry'])
                items = model_plan.get('items') or {}
                model_plan['items'] = {clean(u): [clean(i) for i in its] for u, its in items.items() if clean(u) in allowed_any}
                if isinstance(level, int):
                    model_plan['in'] = model_plan.get('in', [])[:level]
            print(f'model draft ({round_eff}): {json.dumps(model_plan, ensure_ascii=False)}', flush=True)
            print(f'model dropped: {dropped}', flush=True)
        if rules_sig == prev_rules_sig:
            time.sleep(2)
            continue
        prev_rules_sig = rules_sig
        print(f'rules plan ({round_eff}): {json.dumps(rules_plan, ensure_ascii=False)} notes={notes}', flush=True)
        shop_disp = [f"{n} {rt.COSTS.get(n, '?')}g" for n in shop_names]
        write_record(
            {'round': round_eff, 'level': level, 'gold': gold, 'xp': obs.get('xp'),
             'shop': shop_disp, 'shop_names': shop_names, 'status': 'planning',
             'updated': time.strftime('%H:%M:%S')},
            rules_plan, notes, model_plan, model_think, model_raw)
        time.sleep(2)
    print('watcher stopped', flush=True)

if __name__ == '__main__':
    main()
