"""Time each model on your own clips to pick one for this CPU.

    docker compose stop api   # don't compete with the live service
    docker compose run --rm -v ./clips:/clips api python -m app.bench /clips
    docker compose start api
"""
import argparse
import time
from pathlib import Path

from faster_whisper import WhisperModel, decode_audio


def main():
    p = argparse.ArgumentParser()
    p.add_argument("clips_dir")
    p.add_argument("--models", default="base,small,large-v3-turbo")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--beam", type=int, default=5)
    args = p.parse_args()

    clips = sorted(f for f in Path(args.clips_dir).iterdir() if f.is_file())
    if not clips:
        raise SystemExit(f"No audio files in {args.clips_dir}")
    audios = [(c.name, decode_audio(str(c))) for c in clips]

    print(f"threads={args.threads} beam={args.beam}\n")
    print(f"{'model':<16} {'clip':<24} {'audio s':>8} {'took s':>7} {'x realtime':>11}  text")
    for name in args.models.split(","):
        t = time.monotonic()
        model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=args.threads)
        print(f"{name:<16} (loaded in {time.monotonic() - t:.1f}s)")
        for clip, audio in audios:
            t = time.monotonic()
            segs, _ = model.transcribe(audio, beam_size=args.beam, vad_filter=True)
            text = " ".join(s.text.strip() for s in segs)
            took = time.monotonic() - t
            dur = len(audio) / 16000
            print(f"{'':<16} {clip[:24]:<24} {dur:>8.1f} {took:>7.2f} {dur / took:>10.1f}x  {text[:50]}")
        del model


if __name__ == "__main__":
    main()
