"""
Run FILM frame interpolation on avatar talking/ and thinking/ folders,
then copy results to talking_interp/ and thinking_interp/ for the app to use.

Run from repo root with FILM venv active:
  source .film-venv/bin/activate
  python scripts/run_film_interpolation.py

Or run the equivalent commands manually (no Python, no timeout) from repo root:

  source .film-venv/bin/activate
  cd film

  python -m eval.interpolator_cli --model_path=pretrained_models/film_net/Style/saved_model --pattern='../avatar/frames/kant/*' --times_to_interpolate=1

  python -m eval.interpolator_cli --model_path=pretrained_models/film_net/Style/saved_model --pattern='../avatar/frames/tocqueville/*' --times_to_interpolate=1

  cd ..
  mkdir -p avatar/frames/kant/talking_interp avatar/frames/kant/thinking_interp avatar/frames/tocqueville/talking_interp avatar/frames/tocqueville/thinking_interp
  cp -f avatar/frames/kant/talking/interpolated_frames/*.png avatar/frames/kant/talking_interp/ 2>/dev/null || true
  cp -f avatar/frames/kant/thinking/interpolated_frames/*.png avatar/frames/kant/thinking_interp/ 2>/dev/null || true
  cp -f avatar/frames/tocqueville/talking/interpolated_frames/*.png avatar/frames/tocqueville/talking_interp/ 2>/dev/null || true
  cp -f avatar/frames/tocqueville/thinking/interpolated_frames/*.png avatar/frames/tocqueville/thinking_interp/ 2>/dev/null || true

Alternatively: bash scripts/run_film_manual.sh
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FILM_DIR = REPO_ROOT / "film"
AVATAR_FRAMES = REPO_ROOT / "avatar" / "frames"
MODEL_PATH = "pretrained_models/film_net/Style/saved_model"
# One mid-frame between each pair (2x frames); use 2 for 4x if desired
TIMES_TO_INTERPOLATE = 1


def run_film_on_dirs(pattern: str) -> None:
    """Run FILM interpolator_cli with pattern (relative to FILM_DIR)."""
    cmd = [
        sys.executable,
        "-m",
        "eval.interpolator_cli",
        f"--model_path={MODEL_PATH}",
        f"--pattern={pattern}",
        f"--times_to_interpolate={TIMES_TO_INTERPOLATE}",
    ]
    subprocess.run(cmd, cwd=FILM_DIR, check=True)


def copy_interpolated_to_interp_folders() -> None:
    """Copy each .../talking/interpolated_frames -> .../talking_interp and same for thinking."""
    for avatar_dir in AVATAR_FRAMES.iterdir():
        if not avatar_dir.is_dir():
            continue
        for sub in ("talking", "thinking"):
            src = avatar_dir / sub / "interpolated_frames"
            dst = avatar_dir / f"{sub}_interp"
            if not src.exists():
                print(f"Skip (no FILM output): {src}")
                continue
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.glob("*.png"):
                shutil.copy2(f, dst / f.name)
            print(f"Copied {src} -> {dst}")


def main() -> None:
    os.chdir(FILM_DIR)
    # Process kant then tocqueville (pattern matches dirs with frames)
    for avatar in ("kant", "tocqueville"):
        pattern = f"../avatar/frames/{avatar}/*"
        print(f"Running FILM for {avatar}: pattern={pattern}")
        run_film_on_dirs(pattern)
    print("Copying interpolated_frames to talking_interp / thinking_interp...")
    os.chdir(REPO_ROOT)
    copy_interpolated_to_interp_folders()
    print("Done.")


if __name__ == "__main__":
    main()
