"""Regenerate the three committed, reviewed reference artifacts."""

from pathlib import Path

from chemistry_video.content import LESSONS
from chemistry_video.generator import DeterministicVideoGenerator

output_dir = Path("artifacts/reference")
generator = DeterministicVideoGenerator(output_dir, "ffmpeg", "ffprobe")

for slug, lesson in LESSONS.items():
    temporary = generator.generate(slug, lesson)
    target = output_dir / f"{slug}.mp4"
    temporary.replace(target) if temporary != target else None
    print(f"Generated {target} ({target.stat().st_size:,} bytes)")
