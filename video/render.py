#!/usr/bin/env python3
"""Builds the demo video: frames, narration, and the mux.

Timing is audio-led — a beat is held for at least its designed duration, and
longer if its narration needs the room. That keeps captions and voice in sync
without hand-tuning any numbers.

    /tmp/vidvenv/bin/python render.py             # video + narration
    NARRATE=0 /tmp/vidvenv/bin/python render.py   # silent, captions only
    TTS=say VOICE=Rishi /tmp/vidvenv/bin/python render.py   # macOS fallback

Narration uses Piper (neural, local). Models live in /tmp/piper-voices and are
listed at huggingface.co/rhasspy/piper-voices. The macOS `say` backend is kept
as a no-download fallback; it sounds markedly more synthetic.
"""
import wave
import os
import re
import shutil
import subprocess
import sys

import scenes

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES = os.path.join(HERE, "frames")
AUDIO = os.path.join(HERE, "audio")
SUFFIX = "-narrated" if os.environ.get("NARRATE", "1") != "0" else ""
VIDEO = os.path.join(HERE, f"hybrid-search-demo{SUFFIX}.mp4")
VIDEO_720 = os.path.join(HERE, f"hybrid-search-demo{SUFFIX}-720p.mp4")

TTS = os.environ.get("TTS", "piper")          # "piper" | "say"
PIPER_MODEL = os.environ.get(
    "PIPER_MODEL", "/tmp/piper-voices/en_US-ryan-high.onnx")
# >1.0 slows delivery. 1.05 gives technical prose a little room to land.
LENGTH_SCALE = float(os.environ.get("LENGTH_SCALE", "1.05"))
VOICE = os.environ.get("VOICE", "Rishi")      # only used by the `say` backend
RATE = int(os.environ.get("RATE", "168"))
NARRATE = os.environ.get("NARRATE", "1") != "0"
TAIL = 0.55          # breathing room after each narrated line
SR = 44100


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, **kw)


def speech_text(text):
    """Normalise prose for the synthesiser."""
    t = text.replace("—", ", ").replace("–", ", ")
    t = t.replace("“", "").replace("”", "").replace("’", "'")
    t = re.sub(r"\bNDCG@(\d+)\b", r"N D C G at \1", t)
    t = re.sub(r"\bRRF\b", "R R F", t)
    t = re.sub(r"\bBM25\b", "B M twenty five", t)
    t = re.sub(r"\bHNSW\b", "H N S W", t)
    t = re.sub(r"\bACL\b", "access control", t)
    t = re.sub(r"\bp99\b", "p ninety nine", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


_voice = None


def piper_voice():
    """Load the ONNX model once — it is 128 MB and there are ~50 lines."""
    global _voice
    if _voice is None:
        from piper import PiperVoice
        _voice = PiperVoice.load(PIPER_MODEL)
    return _voice


def synthesize(text, wav_path):
    """Render one narration line to a mono wav."""
    if TTS == "say":
        aiff = wav_path.replace(".wav", ".aiff")
        run(["say", "-v", VOICE, "-r", str(RATE), "-o", aiff, text])
        run(["ffmpeg", "-y", "-v", "error", "-i", aiff,
             "-ar", str(SR), "-ac", "1", wav_path])
        os.remove(aiff)
        return

    from piper import SynthesisConfig
    raw = wav_path.replace(".wav", ".raw.wav")
    with wave.open(raw, "wb") as fh:
        piper_voice().synthesize_wav(
            text, fh, syn_config=SynthesisConfig(length_scale=LENGTH_SCALE))
    run(["ffmpeg", "-y", "-v", "error", "-i", raw,
         "-ar", str(SR), "-ac", "1", wav_path])
    os.remove(raw)


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def main():
    for directory in (FRAMES, AUDIO):
        if os.path.isdir(directory):
            shutil.rmtree(directory)
        os.makedirs(directory)

    # ---- 1. build every frame --------------------------------------------
    beats = []
    for builder in scenes.ALL:
        got = builder()
        print(f"  {builder.__name__:<18} {len(got):>4} frames", file=sys.stderr)
        beats.extend(got)
    print(f"{len(beats)} beats", file=sys.stderr)

    # ---- 2. synthesise narration, then let it set the pace ---------------
    timeline = []   # (frame_path, duration, audio_path_or_None)
    for i, (img, min_dur, vo) in enumerate(beats):
        frame_path = os.path.join(FRAMES, f"f{i:05d}.png")
        img.save(frame_path)

        audio_path, dur = None, min_dur
        if NARRATE and vo:
            audio_path = os.path.join(AUDIO, f"v{i:05d}.wav")
            synthesize(speech_text(vo), audio_path)
            dur = max(min_dur, duration_of(audio_path) + TAIL)
        timeline.append((frame_path, dur, audio_path))

    total = sum(d for _, d, _ in timeline)
    print(f"total {total:.1f}s  ({total/60:.1f} min)", file=sys.stderr)

    # ---- 3. video from frames --------------------------------------------
    concat_v = os.path.join(FRAMES, "concat.txt")
    with open(concat_v, "w") as fh:
        for path, dur, _ in timeline:
            fh.write(f"file '{os.path.basename(path)}'\nduration {dur:.4f}\n")
        fh.write(f"file '{os.path.basename(timeline[-1][0])}'\n")

    silent = os.path.join(HERE, "_silent.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_v,
         "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
         "-crf", "20", silent])

    if not NARRATE:
        shutil.move(silent, VIDEO)
    else:
        # ---- 4. an audio segment of exactly the right length per beat ----
        segs = []
        for i, (_, dur, audio_path) in enumerate(timeline):
            seg = os.path.join(AUDIO, f"s{i:05d}.wav")
            if audio_path:
                # pad the speech out to the beat length
                run(["ffmpeg", "-y", "-v", "error", "-i", audio_path,
                     "-af", f"apad,atrim=0:{dur:.4f}", "-ar", str(SR), "-ac", "1", seg])
            else:
                run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                     "-i", f"anullsrc=r={SR}:cl=mono", "-t", f"{dur:.4f}", seg])
            segs.append(seg)

        concat_a = os.path.join(AUDIO, "concat.txt")
        with open(concat_a, "w") as fh:
            for s in segs:
                fh.write(f"file '{os.path.basename(s)}'\n")
        narration = os.path.join(AUDIO, "narration.wav")
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", concat_a, "-c", "copy", narration])

        # gentle levelling so the synthesiser's peaks don't clip
        run(["ffmpeg", "-y", "-v", "error", "-i", silent, "-i", narration,
             "-af", "loudnorm=I=-17:TP=-1.5:LRA=11",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
             "-shortest", "-movflags", "+faststart", VIDEO])
        os.remove(silent)

    run(["ffmpeg", "-y", "-v", "error", "-i", VIDEO, "-vf", "scale=1280:720",
         "-c:v", "libx264", "-preset", "slow", "-crf", "24",
         "-c:a", "copy", "-movflags", "+faststart", VIDEO_720])

    print(f"wrote {VIDEO}")
    print(f"wrote {VIDEO_720}")


if __name__ == "__main__":
    main()
