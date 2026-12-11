# Set 19 TFT Coach (POC)

An English-language Teamfight Tactics coach proof-of-concept for **Set 19**, built
around one hard-won lesson: the standalone TFT client exposes no usable in-match
API, so the coach may only claim what it can actually observe from the screen —
and must say so when it can't.

## Architecture

```text
TFT client (foreground, fullscreen/borderless)
  -> scheduled-task screenshot (interactive session, PNG)
  -> crop-based EasyOCR: bottom HUD strip + top-center round strip
       round, level, XP, gold, shop (5 slots), planning-phase detection
  -> purchase tracker: shop-slot diffs within a round infer buys
  -> deterministic rules coach (coach_rules.py): economy action,
     star-up / pair / progress buy calls with reasons
  -> Qwen3-0.6B LoRA (local draft advisor only, strictly sanitized)
  -> poc/live-plan.json
  -> WPF overlay window (normal Alt-Tab window, polls plan file 5s)
```

Key design decisions (see `docs/FINDINGS.md` for the full investigation):

- **Rules first, model second.** The primary plan is deterministic and grounded
  only in OCR facts (round/level/gold/XP/shop + tracked buys). The fine-tuned
  0.6B model runs as a labeled, unverified draft whose fields are sanitized
  against shop/tracked-buy names. An earlier version that let the model plan
  from unverified bench/board state produced confident nonsense (e.g. selling
  units currently in the shop).
- **Crop OCR, not full-frame.** OCR'ing only the HUD and round strips (2–3x
  upscaled) takes ~0.4–1.8s/frame at 3440x1440 and reads shop/gold/level/round
  reliably.
- **Bench/board identity is not claimed.** Bench units are 3D models with no
  on-screen names (hover-only), so the coach never invents bench, board,
  carry, or positioning calls. Bench *occupancy* per slot is estimated from
  image variance; identities come only from tracked buys, labeled unverified.

![HUD crop OCR reads: shop cards, gold, level, Buy XP / Reroll](assets/hud-crop.png)

## Quickstart

Tested on Windows 11 + WSL2 (Ubuntu), Python 3.12, CUDA GPU, 3440x1440 display.
The game must be in the foreground (borderless/fullscreen) for OCR to see it.

1. Clone this repo into e.g. `A:\tft-training` (adjust paths in scripts).
2. Create a WSL venv: `python3 -m venv .venv`, install CUDA builds of
   `torch`, plus `easyocr transformers peft pillow numpy`.
   Set `HF_HOME` to a cache dir; the base model `Qwen/Qwen3-0.6B` downloads
   from Hugging Face on first run. The LoRA adapter lives in
   `models/qwen3-0.6b-lora-v2/final/`.
3. Replace every `<windows-user>` / `<linux-user>` placeholder in `scripts/`
   and `windows/` with your usernames.
4. Runtime data included: `data/raw/ddragon-16.24.1-tft-champion.json`
   (canonical champion names/costs used by the tracker). Training code and
   datasets are intentionally not published; the LoRA adapter weights are
   provided as-is under `models/`.
5. Register the Windows scheduled tasks (see `windows/*.ps1`):
   `TftCapture` (interactive screenshot), `TftCaptureWatcher` (request-file
   poller), `TftOverlay` (WPF overlay), `TftWatch` (WSL watcher loop).
6. Start a game, keep it in front, Alt-Tab to **TFT Coach** to read plans.

## Repo layout

| Path | What |
|---|---|
| `scripts/watch_loop.py` | Resident watcher: capture -> OCR -> rules plan (+ model draft) -> `live-plan.json` |
| `scripts/roster_tracker.py` | Crop OCR + purchase inference from shop-slot diffs |
| `scripts/coach_rules.py` | Deterministic economy/shop coach rules |
| `scripts/loop_once.py` | v1 one-shot pipeline |
| `windows/*.ps1` | Screenshot, focus, overlay, and task-registration scripts |
| `models/qwen3-0.6b-lora-v2/final/` | LoRA adapter (base: Qwen/Qwen3-0.6B) |
| `data/` | DDragon champion data (runtime name/cost canon) |
| `poc/sample-live-plan.json` | Synthetic sample of the plan file schema |
| `docs/FINDINGS.md` | Standalone-client API investigation + failure postmortem |

## Limitations (honest list)

- No bench/board names, items-in-use, or positioning advice (not observable).
- Buy tracking can miss buys during sub-2s rerolls (shop-diff inference).
- HP is not read yet; late-game roll rules use round + level only.
- The 0.6B draft advisor is weak; treat it as a draft, never as the plan.
- Overlay is a normal window (by design), so it sits behind a fullscreen game:
  Alt-Tab to it during planning.

## License / attribution

Code: MIT (see `LICENSE`). LoRA adapter derived from Qwen3-0.6B (Apache-2.0).
Champion/item data excerpts come from public DDragon and tactics.tools payloads.
Not affiliated with Riot Games.
