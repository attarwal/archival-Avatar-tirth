"""
Run FILM interpolation without Apache Beam (no gRPC, no 5-minute timeout).
Uses FILM's interpolator and util directly so jobs can run as long as needed.

Run from repo root with FILM venv:
  source .film-venv/bin/activate
  PYTHONPATH=film python scripts/run_film_no_beam.py

Then copy interpolated_frames to talking_interp/thinking_interp (see run_film_manual.sh).
"""
import argparse
import os
import sys
from datetime import datetime
from pathlib import Path


def _ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

REPO_ROOT = Path(__file__).resolve().parent.parent
FILM_DIR = REPO_ROOT / "film"
sys.path.insert(0, str(FILM_DIR))
os.chdir(FILM_DIR)

import natsort
import tensorflow as tf

from eval import interpolator as interpolator_lib
from eval import util

MODEL_PATH = str(FILM_DIR / "pretrained_models/film_net/Style/saved_model")
TIMES_TO_INTERPOLATE = 1
ALIGN = 64
INPUT_EXT = ("png", "jpg", "jpeg")

AVATAR_DIRS = {
    "kant/talking": REPO_ROOT / "avatar/frames/kant/talking",
    "kant/thinking": REPO_ROOT / "avatar/frames/kant/thinking",
    "tocqueville/talking": REPO_ROOT / "avatar/frames/tocqueville/talking",
    "tocqueville/thinking": REPO_ROOT / "avatar/frames/tocqueville/thinking",
}


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run FILM interpolation without Apache Beam.")
    parser.add_argument(
        "--only",
        choices=sorted(AVATAR_DIRS.keys()),
        help="Run interpolation for a single folder (e.g. kant/talking).",
    )
    parser.add_argument(
        "--device",
        choices=["gpu", "cpu"],
        default="gpu",
        help="Force GPU (Metal) or CPU. If GPU hangs, try --device cpu.",
    )
    return parser.parse_args()


def main():
    args = _parse_args()
    if args.device == "cpu":
        tf.config.set_visible_devices([], "GPU")
        print(f"[{_ts()}] Forcing CPU (GPU disabled).")
    else:
        print(f"[{_ts()}] Using GPU if available.")

    print(f"[{_ts()}] Loading FILM model (once)...")
    interp = interpolator_lib.Interpolator(MODEL_PATH, ALIGN, [1, 1])

    items = AVATAR_DIRS.items()
    if args.only:
        items = [(args.only, AVATAR_DIRS[args.only])]

    for label, directory in items:
        directory = directory.resolve()
        if not directory.exists():
            print(f"[{_ts()}] Skip (missing): {label} -> {directory}")
            continue
        files = []
        for ext in INPUT_EXT:
            files.extend(directory.glob(f"*.{ext}"))
        input_frames = natsort.natsorted([str(f) for f in files])
        if len(input_frames) < 2:
            print(f"[{_ts()}] Skip (need >= 2 frames): {label} ({len(input_frames)} frames)")
            continue
        out_dir = directory / "interpolated_frames"
        out_dir.mkdir(parents=True, exist_ok=True)
        for f in out_dir.glob("frame_*.png"):
            f.unlink()
        print(f"[{_ts()}] Interpolating {label} ({len(input_frames)} frames -> ~{(len(input_frames)-1)*2+1} output)...")

        # Process per pair so we can see progress and avoid long blocking calls.
        out_index = 0
        for i in range(len(input_frames) - 1):
            pair_label = f"{label} pair {i + 1}/{len(input_frames) - 1}"
            print(f"[{_ts()}]   Starting {pair_label}...")
            pair_frames = list(
                util.interpolate_recursively_from_files(
                    [input_frames[i], input_frames[i + 1]],
                    TIMES_TO_INTERPOLATE,
                    interp,
                )
            )
            if i > 0 and pair_frames:
                pair_frames = pair_frames[1:]  # drop duplicate frame
            for frame in pair_frames:
                util.write_image(str(out_dir / f"frame_{out_index:03d}.png"), frame)
                out_index += 1
            print(f"[{_ts()}]   Finished {pair_label}.")

        print(f"[{_ts()}]   -> {out_dir} ({out_index} frames)")
    print(f"[{_ts()}] Done. Copy interpolated_frames to talking_interp/thinking_interp (run_film_manual.sh step 4).")


if __name__ == "__main__":
    main()
