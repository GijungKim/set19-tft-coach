# Findings: reading state from the standalone TFT client

Investigated on Windows 11 + WSL2 with the standalone Teamfight Tactics
client (`TFTClient-Win64-Shipping.exe`), patch 19.1d-era data
(DDragon 16.24.1).

## 1. There is no documented in-match API

Empirically and from a GitHub survey:

- **No Live Client Data port.** The standalone TFT process opens no TCP
  listener on 2999 (the League of Legends Live Client Data API).
  Observed network: outbound HTTPS plus UDP game traffic only.
- **LCU is lobby/meta only.** The Riot/League client lockfile API exposes
  summoner, gameflow phase, lobby, and ranked stats. There are no shop,
  board, bench, gold, or item endpoints. Example:
  [JesusCenMon/TFT-Discord-Presence](https://github.com/JesusCenMon/TFT-Discord-Presence)
  (Set-19-aware, Dec 2026) uses exactly those LCU endpoints plus window
  detection for the standalone client — nothing in-match.
- **GitHub "Live Client Data" libraries are LoL-only**
  (e.g. [jimmybytes/pansen-panel](https://github.com/jimmybytes/pansen-panel),
  [kaisadilla/Kaisa.LeagueApi.Client](https://github.com/kaisadilla/Kaisa.LeagueApi.Client)):
  all target Summoner's Rift on port 2999. No TFT support anywhere.
- **Classic TFT overlays are static.** [Just2good/TFT-Overlay](https://github.com/Just2good/TFT-Overlay)
  (630 stars, discontinued 2019), [Phoenix616/TFT-Overlay-Java](https://github.com/Phoenix616/TFT-Overlay-Java),
  and [Antize/TFT-Overlay-Outdated](https://github.com/Antize/TFT-Overlay-Outdated)
  are LoL-client-era item/comp reference overlays that never read game state.
- **The only state-reading TFT coaches on GitHub are screen-based:**
  [HamieXD/tft-ai-coach](https://github.com/HamieXD/tft-ai-coach)
  (captures a frame, sends it to a cloud vision model) and
  [RvxDevLV/tft-overlay](https://github.com/RvxDevLV/tft-overlay)
  (Android app that scans the screen). Neither uses a client API.
- **Data files are documented, runtime is not.** CommunityDragon/DDragon
  publish champion/item/augment JSON (used here for canonical names/costs),
  but nothing about the standalone client's runtime state.

Conclusion: screen reading is the only available sensor. Memory reading was
rejected (Vanguard risk, fragile offsets).

## 2. What OCR can and cannot read

At 3440x1440, fullscreen/borderless, with crop-based OCR (HUD strip + round
strip, upscaled), per-frame latency is ~0.4-1.8s and:

| State | Readable? | Notes |
|---|---|---|
| Round (e.g. 3-5) | Yes | Top-center token, regex `\d-\d` |
| Level, XP progress | Yes | `Lvl. 7`, `0/60` tokens in HUD strip |
| Gold | Yes | Coin counter left of the streak flame; nearest-to-expected-position disambiguation vs the streak digit |
| Shop (5 slots) | Yes | Printed names match DDragon canon; slot by x-center |
| Planning vs combat/lobby | Yes | `Buy XP` / `Reroll` HUD tokens (robust to OCR splitting `Buy`/`XP`) |
| Bench occupancy per slot | Mostly | Image-variance heuristic on a narrow bench band; arena-dependent threshold |
| Bench/board unit identity | **No** | 3D models have no on-screen names; names appear only in hover tooltips. A SIFT/template experiment on bench models produced noise-level scores |
| HP | Not yet | Plain text on the right sidebar; needs user-row identification |
| Items on units | Not reliably | Tiny icons; would need template matching per item |

## 3. Failure postmortem (v1: model-as-planner)

The first live version fed OCR-shop + tracker-inferred bench names into a
Qwen3-0.6B LoRA and sanitized its output against the full champion roster.
In a live game it produced, among others:

- "sell" lists containing the units currently **in the shop** (not owned),
- field-9-units recommendations at level 9 with a fictional bench
  (the tracker never removes sold/fielded units, so its bench list was
  "every unit ever bought, in purchase order, forever"),
- "save" at 3 gold during a late-game roll-down,
- empty/dash plans whenever a window covered the game or gold OCR missed.

Root causes: (a) unobservable state presented to the model as fact,
(b) sanitization allowing any roster name instead of owned/shop names,
(c) plans regenerated (and overwritten) from empty-shop frames,
(d) the watcher quitting after a few non-planning frames.

## 4. v2 design (this repo)

- **Deterministic rules are the plan** (`scripts/coach_rules.py`): interest
  breakpoints, level timings, star-up completions (tracked copies 2 or 8),
  shop pairs, tracked progress buys — each with a written reason, all derived
  from OCR facts + tracked buys only.
- **Model demoted to draft**: generated only on round/shop change, sanitized
  strictly against shop ∪ tracked-buy names, labeled unverified in the overlay.
- **Never plan from empty OCR**: missing round/shop keeps the last good plan;
  non-planning frames produce an explicit WAITING status instead of dashes.
- **Watcher never self-terminates** on missed frames; it runs under a
  scheduled task until its time budget or a stop file.

## 5. Verdict

OCR of HUD text is worth it for an econ/shop coach: when to save, level,
roll, and which shop units complete star-ups/pairs. It is not a path to
board/bench/item coaching — that state is simply not on the screen in
readable form. The credible alternative for full-board reads is the
cloud-vision architecture (screenshot -> VLM API), at API cost/latency and
with the same observability ceiling for bench 3D models.
