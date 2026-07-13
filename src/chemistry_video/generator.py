import json
import logging
import os
import shutil
import subprocess
import textwrap
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .content import Lesson

logger = logging.getLogger(__name__)


class GenerationError(RuntimeError):
    pass


class DeterministicVideoGenerator:
    """Cost-free renderer. Replace behind this interface with managed media providers."""

    WIDTH, HEIGHT = 1280, 720

    def __init__(self, artifact_dir: Path, ffmpeg: str, ffprobe: str):
        self.artifact_dir = artifact_dir
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe

    def generate(self, job_id: str, lesson: Lesson) -> Path:
        output = self.artifact_dir / f"{job_id}.mp4"
        work = self.artifact_dir / "tmp" / job_id
        work.mkdir(parents=True, exist_ok=True)
        pending_output = work / "artifact.pending.mp4"
        try:
            durations = []
            for index, scene in enumerate(lesson.scenes):
                image = work / f"scene-{index:02}.png"
                audio = work / f"scene-{index:02}.wav"
                self._render_scene(
                    image, scene.title, scene.body, scene.accent, index + 1, len(lesson.scenes)
                )
                self._speak(scene.narration, audio)
                durations.append(max(4.0, self._wav_duration(audio) + 0.4))
            self._encode(work, pending_output, durations)
            self.validate(pending_output)
            manifest = output.with_suffix(".json")
            pending_manifest = work / "manifest.pending.json"
            pending_manifest.write_text(
                json.dumps(
                    {
                        "query": lesson.canonical_query,
                        "topic": lesson.slug,
                        "generator": "deterministic-v1",
                        "estimated_cost_usd": 0.0,
                        "scenes": len(lesson.scenes),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            output.parent.mkdir(parents=True, exist_ok=True)
            os.replace(pending_output, output)
            os.replace(pending_manifest, manifest)
            return output
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _render_scene(
        self,
        path: Path,
        title: str,
        body: str,
        accent: tuple[int, int, int],
        number: int,
        total: int,
    ) -> None:
        image = Image.new("RGB", (self.WIDTH, self.HEIGHT), (8, 15, 30))
        draw = ImageDraw.Draw(image)
        title_font = self._font(54, bold=True)
        body_font = self._font(34)
        small_font = self._font(22)
        draw.rounded_rectangle(
            (70, 70, 1210, 650), radius=28, fill=(15, 27, 48), outline=accent, width=3
        )
        draw.ellipse((92, 100, 132, 140), fill=accent)
        draw.text((155, 91), "CHEMISTRY IN 60 SECONDS", font=small_font, fill=(180, 196, 220))
        draw.text((110, 205), title, font=title_font, fill=(245, 248, 255))
        wrapped = textwrap.wrap(body, width=30)
        y = 330
        for line in wrapped:
            draw.text((110, y), line, font=body_font, fill=accent)
            y += 55
        self._draw_visual(draw, title.lower(), accent, body_font, small_font)
        draw.text((110, 590), f"SCENE {number}/{total}", font=small_font, fill=(140, 158, 186))
        for i in range(total):
            x = 930 + i * 55
            draw.rounded_rectangle(
                (x, 592, x + 40, 600), radius=4, fill=accent if i < number else (55, 68, 90)
            )
        image.save(path, optimize=True)

    def _draw_visual(self, draw, title, accent, body_font, small_font) -> None:
        """Render topic-linked diagrams instead of decorative stock imagery."""
        if "ph" in title or "neutral" in title or "logarithmic" in title or "comparison" in title:
            colors = [
                (239, 68, 68),
                (251, 146, 60),
                (250, 204, 21),
                (34, 197, 94),
                (56, 189, 248),
                (99, 102, 241),
                (168, 85, 247),
            ]
            for index, color in enumerate(colors):
                x = 790 + index * 53
                draw.rounded_rectangle((x, 345, x + 42, 455), radius=12, fill=color)
                label = str(index * 2 + 1)
                draw.text((x + 9, 470), label, font=small_font, fill=(190, 205, 228))
            draw.text(
                (790, 295), "ACID     pH SCALE      BASE", font=small_font, fill=(190, 205, 228)
            )
            draw.line((948, 330, 948, 465), fill=(245, 248, 255), width=4)
            return

        if "ionic" in title:
            draw.ellipse((790, 320, 930, 460), outline=(56, 189, 248), width=5)
            draw.ellipse((1050, 320, 1190, 460), outline=(251, 146, 60), width=5)
            draw.text((835, 360), "Na", font=body_font, fill=(245, 248, 255))
            draw.text((1090, 360), "Cl", font=body_font, fill=(245, 248, 255))
            draw.line((935, 350, 1040, 350), fill=accent, width=5)
            draw.polygon(((1040, 350), (1018, 337), (1018, 363)), fill=accent)
            draw.ellipse((965, 326, 984, 345), fill=(245, 248, 255))
            draw.text((815, 485), "+ ion", font=small_font, fill=(56, 189, 248))
            draw.text((1070, 485), "- ion", font=small_font, fill=(251, 146, 60))
            return

        # Covalent/shared-electron visual used for bond and general comparison scenes.
        draw.ellipse((800, 325, 960, 485), outline=accent, width=5)
        draw.ellipse((1020, 325, 1180, 485), outline=accent, width=5)
        draw.text((858, 370), "H", font=body_font, fill=(245, 248, 255))
        draw.text((1078, 370), "H", font=body_font, fill=(245, 248, 255))
        draw.ellipse((976, 382, 994, 400), fill=(245, 248, 255))
        draw.ellipse((996, 410, 1014, 428), fill=(245, 248, 255))
        draw.text((865, 510), "shared electron pair", font=small_font, fill=(190, 205, 228))

    @staticmethod
    def _font(size: int, bold: bool = False):
        names = [
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
            "arialbd.ttf" if bold else "arial.ttf",
        ]
        for name in names:
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                pass
        return ImageFont.load_default(size=size)

    def _speak(self, text: str, output: Path) -> None:
        if os.name == "nt":
            escaped_text = text.replace("'", "''")
            escaped_path = str(output.resolve()).replace("'", "''")
            script = f"Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate=1; $s.SetOutputToWaveFile('{escaped_path}'); $s.Speak('{escaped_text}'); $s.Dispose()"
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                timeout=60,
            )
        else:
            result = subprocess.run(
                ["espeak-ng", "-s", "155", "-w", str(output), text],
                capture_output=True,
                text=True,
                timeout=60,
            )
        if result.returncode != 0 or not output.exists():
            raise GenerationError(f"Narration provider failed: {result.stderr[-300:]}")

    @staticmethod
    def _wav_duration(path: Path) -> float:
        with wave.open(str(path), "rb") as audio:
            return audio.getnframes() / audio.getframerate()

    def _encode(self, work: Path, output: Path, durations: list[float]) -> None:
        output.parent.mkdir(parents=True, exist_ok=True)
        args = [self.ffmpeg, "-y"]
        for i, duration in enumerate(durations):
            args += [
                "-loop",
                "1",
                "-t",
                str(duration),
                "-i",
                str(work / f"scene-{i:02}.png"),
                "-i",
                str(work / f"scene-{i:02}.wav"),
            ]
        filters, video_labels, audio_labels = [], [], []
        for i, duration in enumerate(durations):
            filters.append(
                f"[{i * 2}:v]fps=25,format=yuv420p,fade=t=in:st=0:d=0.3,"
                f"fade=t=out:st={max(0, duration - 0.3)}:d=0.3[v{i}]"
            )
            filters.append(f"[{i * 2 + 1}:a]apad=pad_dur={duration},atrim=0:{duration}[a{i}]")
            video_labels.append(f"[v{i}]")
            audio_labels.append(f"[a{i}]")
        filters.append("".join(video_labels) + f"concat=n={len(durations)}:v=1:a=0[v]")
        filters.append("".join(audio_labels) + f"concat=n={len(durations)}:v=0:a=1[a]")
        args += [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(output),
        ]
        result = subprocess.run(args, capture_output=True, text=True, timeout=180)
        if result.returncode != 0:
            raise GenerationError(f"FFmpeg failed: {result.stderr[-800:]}")

    def validate(self, path: Path) -> None:
        if not path.exists() or path.stat().st_size < 20_000:
            raise GenerationError("Artifact is missing or unexpectedly small")
        result = subprocess.run(
            [
                self.ffprobe,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            raise GenerationError("Artifact could not be decoded")
        stream_types = {
            stream["codec_type"] for stream in json.loads(result.stdout).get("streams", [])
        }
        if not {"audio", "video"}.issubset(stream_types):
            raise GenerationError("Artifact must contain both audio and video streams")
