"""MLX/Qwen local TTS client via subprocess command."""

import shlex
import subprocess
from pathlib import Path
from typing import List

from src.config import settings


def _candidate_commands(text: str, output_path: str) -> List[str]:
    """Return candidate commands to synthesize WAV with MLX/Qwen."""
    model = settings.mlx_tts_model or ""
    voice = settings.mlx_tts_voice or ""
    sample_rate = str(settings.mlx_tts_sample_rate or 24000)

    output_prefix = str(Path(output_path).with_suffix(""))

    # User-provided command template has highest priority.
    # Supported placeholders: {text}, {output}, {output_prefix}, {model}, {voice}, {sample_rate}
    if settings.mlx_tts_command:
        return [
            settings.mlx_tts_command.format(
                text=text,
                output=output_path,
                output_prefix=output_prefix,
                model=model,
                voice=voice,
                sample_rate=sample_rate,
            )
        ]

    # Best-effort defaults for common CLI wrappers.
    candidates = [
        (
            f'mlx_audio.tts.generate --text {shlex.quote(text)} '
            f'--file_prefix {shlex.quote(output_prefix)} --join_audio'
        ),
        (
            f'"venv/bin/mlx_audio.tts.generate" --text {shlex.quote(text)} '
            f'--file_prefix {shlex.quote(output_prefix)} --join_audio'
        ),
        f'qwen3-tts --text {shlex.quote(text)} --output {shlex.quote(output_path)}',
    ]
    if model:
        candidates.insert(
            0,
            (
                f'mlx_audio.tts.generate --model {shlex.quote(model)} '
                f'--text {shlex.quote(text)} --file_prefix {shlex.quote(output_prefix)} --join_audio'
            ),
        )
    if model and voice:
        candidates.insert(
            0,
            (
                f'mlx_audio.tts.generate --model {shlex.quote(model)} --voice {shlex.quote(voice)} '
                f'--text {shlex.quote(text)} --file_prefix {shlex.quote(output_prefix)} --join_audio'
            ),
        )
    return candidates


def synthesize_speech_wav(text: str, output_path: str) -> str:
    """
    Synthesize speech with MLX/Qwen into a WAV file.

    Raises RuntimeError if no candidate command succeeds.
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    errors: List[str] = []
    for cmd in _candidate_commands(text, str(out)):
        try:
            proc = subprocess.run(
                cmd,
                shell=True,
                check=False,
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0 and out.exists() and out.stat().st_size > 0:
                return str(out)
            msg = (
                f"cmd={cmd}\n"
                f"exit={proc.returncode}\n"
                f"stdout={proc.stdout[-400:] if proc.stdout else ''}\n"
                f"stderr={proc.stderr[-400:] if proc.stderr else ''}"
            )
            errors.append(msg)
        except Exception as e:
            errors.append(f"cmd={cmd}\nerror={e}")

    joined = "\n---\n".join(errors[-3:]) if errors else "No command attempts executed."
    hint = (
        "MLX/Qwen TTS synthesis failed. "
        "Check MLX_TTS_COMMAND and MLX_TTS_MODEL. "
        "If logs mention 'Repository Not Found' or 'Invalid username or password', "
        "use a public model (e.g. mlx-community/Kokoro-82M-bf16) or authenticate to Hugging Face. "
        "If logs mention 'Model type ... not supported' for Kokoro, install missing deps: loguru and misaki."
    )
    raise RuntimeError(f"{hint}\nDetails:\n{joined}")

