import shutil

import pytest

from chemistry_video.content import LESSONS, Lesson
from chemistry_video.generator import DeterministicVideoGenerator


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg toolchain is unavailable",
)
def test_real_media_pipeline_contains_audio_and_video(tmp_path):
    source = LESSONS["covalent-bonds"]
    short_lesson = Lesson(source.slug, source.canonical_query, source.scenes[:1])
    generator = DeterministicVideoGenerator(tmp_path, "ffmpeg", "ffprobe")
    artifact = generator.generate("smoke", short_lesson)
    generator.validate(artifact)
    assert artifact.stat().st_size > 20_000
    assert artifact.with_suffix(".json").is_file()
    assert not list((tmp_path / "tmp").rglob("*.pending.*"))
