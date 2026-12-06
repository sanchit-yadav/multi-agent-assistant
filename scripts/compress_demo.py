"""Compress raw demo screen recordings for GitHub README and portfolio embedding.

Requires ``ffmpeg`` on PATH. Generates web-ready MP4 (H.264) or palette-optimized
GIF outputs constrained to a target size budget (default ``2.5 MB``).
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

BYTES_PER_MB = 1024 * 1024


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr[-400:]}")


def compress_to_mp4(src: Path, dst: Path, width: int, fps: int, max_bytes: int) -> Path:
    crf_candidates = (26, 30, 34, 38)
    for crf in crf_candidates:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(src),
            "-vf",
            f"fps={fps},scale={width}:-2:flags=lanczos",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-an",
            "-movflags",
            "+faststart",
            str(dst),
        ]
        _run_ffmpeg(cmd)
        if dst.stat().st_size <= max_bytes:
            return dst
    return dst


def compress_to_gif(src: Path, dst: Path, width: int, fps: int, max_bytes: int) -> Path:
    scales = (width, max(480, int(width * 0.8)), 480)
    fps_steps = (fps, max(6, fps - 3))
    for w in scales:
        for f in fps_steps:
            vf = f"fps={f},scale={w}:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer"
            cmd = ["ffmpeg", "-y", "-i", str(src), "-vf", vf, "-loop", "0", str(dst)]
            _run_ffmpeg(cmd)
            if dst.stat().st_size <= max_bytes:
                return dst
    return dst


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compress demo videos below a target MB cap.")
    parser.add_argument("input", type=Path, help="Input screen recording (.mp4, .mov, .webm, .mkv, .gif)")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output file path")
    parser.add_argument("--format", choices=("mp4", "gif"), default="mp4", help="Output format (default: mp4)")
    parser.add_argument("--max-mb", type=float, default=2.5, help="Target max file size in MB (default: 2.5)")
    parser.add_argument("--width", type=int, default=960, help="Output pixel width (default: 960)")
    parser.add_argument("--fps", type=int, default=12, help="Target frame rate (default: 12)")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"Input file not found: {args.input}", file=sys.stderr)
        return 1
    if shutil.which("ffmpeg") is None:
        print("ffmpeg was not found on PATH. Install ffmpeg (e.g. `winget install Gyan.FFmpeg` or `brew install ffmpeg`).", file=sys.stderr)
        return 1

    out_path = args.output or args.input.with_name(f"{args.input.stem}-compressed.{args.format}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    max_bytes = int(args.max_mb * BYTES_PER_MB)

    if args.format == "mp4":
        result = compress_to_mp4(args.input, out_path, args.width, args.fps, max_bytes)
    else:
        result = compress_to_gif(args.input, out_path, args.width, args.fps, max_bytes)

    size_mb = result.stat().st_size / BYTES_PER_MB
    status = "OK" if result.stat().st_size <= max_bytes else "OVER_BUDGET"
    print(f"[{status}] {result} -> {size_mb:.2f} MB (target <= {args.max_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
