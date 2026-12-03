# Demo video

Two cuts of the same material. Both carry burned-in captions, so either reads correctly muted.

| File | Spec | Use |
|---|---|---|
| `hybrid-search-demo.mp4` | 1920×1080 · **2:31** · silent · 3.0 MB | **Blog embed.** Autoplay muted + loop. |
| `hybrid-search-demo-720p.mp4` | 1280×720 · 1.3 MB | Smaller inline embed. |
| `hybrid-search-demo-narrated.mp4` | 1920×1080 · **6:51** · narrated · 13 MB | YouTube / LinkedIn / internal share. |
| `hybrid-search-demo-narrated-720p.mp4` | 1280×720 · 9.9 MB | Narrated, smaller. |
| `narration-sample.m4a` | first 25 s of audio | Spot-check the voice before committing. |

The narrated cut is longer because **timing is audio-led**: every beat is held at least as long as its spoken line, so captions and voice never drift apart. No frame durations were hand-tuned.

## Narration

macOS text-to-speech, voice **Rishi** (`en_IN`) at 168 wpm, loudness-normalised to −17 LUFS.

Swap the voice and re-render in one command:

```bash
VOICE=Samantha /tmp/vidvenv/bin/python render.py    # en_US, most neutral
VOICE=Daniel   /tmp/vidvenv/bin/python render.py    # en_GB
VOICE=Tara     /tmp/vidvenv/bin/python render.py    # en_IN, female
NARRATE=0      /tmp/vidvenv/bin/python render.py    # silent cut
```

Samples of six candidate voices are in `voice-samples/`:

```bash
for v in Samantha Daniel Rishi Tara Aman Karen; do echo $v; afplay voice-samples/$v.m4a; done
```

It is synthesised speech and sounds like it. If this is going somewhere public, a human reading `../VIDEO-SCRIPT.md` over the silent cut will be better — the script and the captions were written to match.

## Contents

| Time (silent cut) | Scene |
|---|---|
| 0:00 | Title |
| 0:03 | Speed vs relevance — the question the article is asking |
| 0:11 | BM25 for "block out office noise"; the laptop at rank 2 |
| 0:24 | BM25 vs vector, side by side |
| 0:32 | "AX-2200" — 5 results vs 50 |
| 0:44 | What BM25 counts, and its blind spot |
| 0:57 | The embedding space — **real PCA of the 384-dim vectors** |
| 1:10 | Query pipeline, built stage by stage, then a request flowing through |
| 1:32 | RRF formula and the worked example |
| 1:45 | The basic-licence 403 |
| 1:52 | Results table, with equal-weight RRF boxed against vector |
| 2:05 | Paired bootstrap — including the result that is *not* separable |
| 2:15 | NDCG by query type |
| 2:24 | The reranker's negative result |
| 2:29 | Decision guide + closing card |

## How it is built

```
kit.py        palette, fonts, nodes, arrows, animated packets
scenes.py     every scene; returns (image, min_duration, narration)
render.py     frames -> narration -> mux
make_gifs.py  the same scenes exported as ../assets/figures/*.gif and *.png
vectors.json  real document + query embeddings, for the PCA scene
```

Because the video and the blog figures come from **the same scene builders**, they cannot drift apart. Re-run the experiment, re-render, and both update.

```bash
python3 -m venv /tmp/vidvenv && /tmp/vidvenv/bin/pip install Pillow numpy
/tmp/vidvenv/bin/python render.py        # video
/tmp/vidvenv/bin/python make_gifs.py     # blog figures
```

Needs `ffmpeg` on PATH and macOS system fonts (Menlo, Arial). On Linux, change `MONO`/`SANS`/`SANS_B` at the top of `kit.py` to DejaVu.

To regenerate `vectors.json` after reindexing:

```bash
cd ../hybrid-search && npx tsx scripts/export-vectors.ts
```

## Before publishing

- [ ] Replace `github.com/vasoyaprince14/hybrid-search` in `scenes.py → outro()`, then re-render.
- [ ] Decide narrated vs human VO.
- [ ] `frames/` and `audio/` are intermediates — safe to delete, regenerated on each run.
