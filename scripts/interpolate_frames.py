"""
Offline frame interpolation for avatar animations or videos.

Pipeline (complementary tools):
1) FFmpeg -> extract frames / decode video
2) FILM or FFmpeg -> interpolate frames
3) FFmpeg -> re-encode video (+audio) or save frames

Default engine: ffmpeg minterpolate (fast, no ML deps).
Optional engine: FILM (higher quality, needs external setup).

Usage (frames -> frames):
  python scripts/interpolate_frames.py \\
      --input-dir avatar/frames/kant/talking \\
      --output-dir avatar/frames/kant/talking_interp \\
      --base-fps 10 \\
      --factor 2

Usage (video -> video):
  python scripts/interpolate_frames.py \\
      --input-video avatar/frames/kant/vid/GIF_Creation_Request_Fulfilled.mp4 \\
      --output-video avatar/frames/kant/vid/GIF_Creation_Request_Fulfilled_interp.mp4 \\
      --factor 2

Using FILM:
  python scripts/interpolate_frames.py \\
      --input-dir avatar/frames/kant/talking \\
      --output-dir avatar/frames/kant/talking_interp \\
      --engine film \\
      --film-cmd "python /path/to/film/interpolate.py --input {input_dir} --output {output_dir} --factor {factor}"

Notes:
  - Requires ffmpeg (and ffprobe) in PATH.
  - Output frames are named sequentially: frame_00000.png, frame_00001.png, ...
  - After generating, the app will prefer *_interp folders automatically.
"""

import argparse
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path


def _require_ffmpeg() -> str:
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError("ffmpeg not found. Install ffmpeg and ensure it is in PATH.")
    return ffmpeg_path


def _require_ffprobe() -> str:
    ffprobe_path = shutil.which("ffprobe")
    if not ffprobe_path:
        raise RuntimeError("ffprobe not found. Install ffmpeg and ensure it is in PATH.")
    return ffprobe_path


def _collect_frames(input_dir: Path, ext: str) -> list[Path]:
    frames = sorted(input_dir.glob(f"*.{ext}"))
    if not frames:
        raise RuntimeError(f"No *.{ext} frames found in {input_dir}")
    return frames


def _copy_to_temp(frames: list[Path], temp_dir: Path, ext: str, target_size: tuple[int, int] | None) -> None:
    ffmpeg_path = _require_ffmpeg()
    for i, frame in enumerate(frames):
        target = temp_dir / f"frame_{i:05d}.{ext}"
        if not target_size:
            shutil.copy2(frame, target)
            continue
        w, h = target_size
        cmd = [
            ffmpeg_path,
            "-y",
            "-i",
            str(frame),
            "-vf",
            f"scale={w}:{h}",
            "-frames:v",
            "1",
            str(target),
        ]
        subprocess.run(cmd, check=True, capture_output=True)


def _get_video_fps(video_path: Path) -> float:
    ffprobe_path = _require_ffprobe()
    cmd = [
        ffprobe_path,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=r_frame_rate",
        "-of",
        "default=nokey=1:noprint_wrappers=1",
        str(video_path),
    ]
    result = subprocess.run(cmd, check=True, capture_output=True, text=True)
    rate = result.stdout.strip()
    if "/" in rate:
        num, den = rate.split("/")
        return float(num) / float(den)
    return float(rate)


def _get_image_size(image_path: Path) -> tuple[int, int]:
    ffprobe_path = _require_ffprobe()
    cmd = [
        ffprobe_path,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=p=0:s=x",
        str(image_path),
    ]
    result = subprocess.run(cmd, check=True, capture_output=True, text=True)
    size = result.stdout.strip()
    if "x" not in size:
        raise RuntimeError(f"Could not read image size for {image_path}")
    w, h = size.split("x")
    return int(w), int(h)


def _extract_frames_from_video(video_path: Path, out_dir: Path, ext: str) -> int:
    ffmpeg_path = _require_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    output_pattern = str(out_dir / f"frame_%05d.{ext}")
    cmd = [
        ffmpeg_path,
        "-y",
        "-i",
        str(video_path),
        output_pattern,
    ]
    subprocess.run(cmd, check=True)
    return len(list(out_dir.glob(f"*.{ext}")))


def _ffmpeg_interpolate_frames(
    input_dir: Path,
    output_dir: Path,
    base_fps: int,
    factor: int,
    ext: str,
    resize_mode: str,
) -> None:
    ffmpeg_path = _require_ffmpeg()
    frames = _collect_frames(input_dir, ext)
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        target_size = None
        if resize_mode != "none":
            if resize_mode == "first":
                target_size = _get_image_size(frames[0])
            else:
                sizes = [_get_image_size(f) for f in frames]
                target_size = (max(s[0] for s in sizes), max(s[1] for s in sizes))

        _copy_to_temp(frames, tmp_dir, ext, target_size)

        target_fps = base_fps * factor
        input_pattern = str(tmp_dir / f"frame_%05d.{ext}")
        output_pattern = str(output_dir / f"frame_%05d.{ext}")
        filter_parts = []

        filter_parts.append(
            f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        )

        cmd = [
            ffmpeg_path,
            "-y",
            "-framerate",
            str(base_fps),
            "-i",
            input_pattern,
            "-vf",
            ",".join(filter_parts),
            "-start_number",
            "0",
            output_pattern,
        ]

        print("Running ffmpeg interpolation...")
        subprocess.run(cmd, check=True)


def _film_interpolate_frames(
    input_dir: Path,
    output_dir: Path,
    factor: int,
    film_cmd: str,
) -> None:
    if not film_cmd:
        raise RuntimeError("FILM selected but --film-cmd was not provided.")
    output_dir.mkdir(parents=True, exist_ok=True)
    cmd_str = film_cmd.format(
        input_dir=str(input_dir),
        output_dir=str(output_dir),
        factor=str(factor),
    )
    print(f"Running FILM command: {cmd_str}")
    subprocess.run(shlex.split(cmd_str), check=True)


def _encode_video_from_frames(
    frames_dir: Path,
    output_video: Path,
    target_fps: int,
    audio_from: Path,
    ext: str,
) -> None:
    ffmpeg_path = _require_ffmpeg()
    input_pattern = str(frames_dir / f"frame_%05d.{ext}")
    cmd = [
        ffmpeg_path,
        "-y",
        "-framerate",
        str(target_fps),
        "-i",
        input_pattern,
    ]
    if audio_from:
        cmd += ["-i", str(audio_from), "-map", "0:v:0", "-map", "1:a:0?", "-c:a", "copy"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(output_video)]
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline frame interpolation for avatar frames.")
    parser.add_argument("--input-dir", help="Input directory with frames")
    parser.add_argument("--output-dir", help="Output directory for interpolated frames")
    parser.add_argument("--input-video", help="Input video file (optional)")
    parser.add_argument("--output-video", help="Output video file (optional)")
    parser.add_argument("--base-fps", type=int, default=10, help="Original FPS of the frame sequence")
    parser.add_argument("--factor", type=int, default=2, help="Interpolation factor (2x or 3x)")
    parser.add_argument("--ext", default="png", help="Frame extension (default: png)")
    parser.add_argument("--engine", default="ffmpeg", choices=["ffmpeg", "film"], help="Interpolation engine")
    parser.add_argument("--film-cmd", default="", help="FILM command template (use {input_dir}, {output_dir}, {factor})")
    parser.add_argument(
        "--resize-mode",
        default="first",
        choices=["first", "max", "none"],
        help="Normalize frame size before interpolation (default: first)",
    )
    args = parser.parse_args()

    if not args.input_dir and not args.input_video:
        raise SystemExit("Provide either --input-dir or --input-video")

    # Resolve inputs
    input_dir = Path(args.input_dir) if args.input_dir else None
    output_dir = Path(args.output_dir) if args.output_dir else None

    # Video -> frames if needed
    temp_frames_dir = None
    if args.input_video:
        input_video = Path(args.input_video)
        if not input_video.exists():
            raise SystemExit(f"Input video not found: {input_video}")
        temp_frames_dir = Path(tempfile.mkdtemp(prefix="interp_frames_"))
        print(f"Extracting frames from video to {temp_frames_dir}...")
        _extract_frames_from_video(input_video, temp_frames_dir, args.ext)
        input_dir = temp_frames_dir
        if args.base_fps <= 0:
            args.base_fps = int(round(_get_video_fps(input_video)))
        if not output_dir:
            output_dir = Path(tempfile.mkdtemp(prefix="interp_out_"))

    if not input_dir or not output_dir:
        raise SystemExit("Both --input-dir and --output-dir are required for frame output.")

    # Interpolate
    if args.engine == "ffmpeg":
        _ffmpeg_interpolate_frames(
            input_dir=input_dir,
            output_dir=output_dir,
            base_fps=args.base_fps,
            factor=args.factor,
            ext=args.ext,
            resize_mode=args.resize_mode,
        )
    else:
        _film_interpolate_frames(
            input_dir=input_dir,
            output_dir=output_dir,
            factor=args.factor,
            film_cmd=args.film_cmd,
        )

    print(f"Done. Wrote interpolated frames to {output_dir}")

    # Re-encode to video if requested
    if args.output_video:
        output_video = Path(args.output_video)
        target_fps = args.base_fps * args.factor
        audio_from = Path(args.input_video) if args.input_video else None
        print(f"Encoding video to {output_video} at {target_fps} FPS...")
        _encode_video_from_frames(
            frames_dir=output_dir,
            output_video=output_video,
            target_fps=target_fps,
            audio_from=audio_from,
            ext=args.ext,
        )
        print("Video encoding complete.")


if __name__ == "__main__":
    main()
