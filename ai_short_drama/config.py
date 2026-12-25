from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = BASE_DIR.parent


def load_env_file(env_path: Path | None = None) -> None:
    """Zero-dependency .env loader. Existing os.environ values take precedence."""
    candidates = [env_path] if env_path else [BASE_DIR / ".env", WORKSPACE_DIR / ".env"]
    for path in candidates:
        if not path or not path.exists():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


load_env_file()


@dataclass
class ComfyConfig:
    base_url: str = field(
        default_factory=lambda: os.environ.get("COMFY_BASE_URL", "https://b5fb-34-143-215-173.ngrok-free.app")
    )
    username: str = field(default_factory=lambda: os.environ.get("COMFY_USERNAME", "dev"))
    password: str = field(default_factory=lambda: os.environ.get("COMFY_PASSWORD", "change-me"))
    blueprint_path: Path = WORKSPACE_DIR / "blueprints" / "Image to Video (MiniMax H3).json"
    ref2va_blueprint_path: Path = WORKSPACE_DIR / "blueprints" / "Reference to Video (MiniMax H3).json"
    workflow_mode: str = field(default_factory=lambda: os.environ.get("COMFY_WORKFLOW_MODE", "fl2va"))
    colab_blueprint_candidates: list[Path] = field(
        default_factory=lambda: [
            Path("/content/ComfyUI/blueprints/Image to Video (MiniMax H3).json"),
            Path("/content/ComfyUI/output/h3_blueprint.json"),
        ]
    )
    upload_subfolder: str = field(default_factory=lambda: os.environ.get("COMFY_UPLOAD_SUBFOLDER", "h3_drama_refs"))
    width: int = field(default_factory=lambda: int(os.environ.get("COMFY_WIDTH", "1280")))
    height: int = field(default_factory=lambda: int(os.environ.get("COMFY_HEIGHT", "704")))
    length: int = field(default_factory=lambda: int(os.environ.get("COMFY_LENGTH", "124")))
    noise_seed: int = field(default_factory=lambda: int(os.environ.get("COMFY_NOISE_SEED", "42")))
    unet_name: str = "minimax_h3_fl2va_pruned_w6a8.safetensors"
    ref2va_unet_name: str = "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
    clip_name: str = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
    video_vae_name: str = "minimax_h3_video_vae_int8_convrot.safetensors"
    audio_vae_name: str = "minimax_h3_audio_vae_fp32.safetensors"
    lora_name: str = ""
    lora_strength: float = 1.0
    save_video_format: str = "auto"
    poll_sec: int = 5
    timeout_sec: int = 1800

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "username": self.username,
            "password": self.password,
            "blueprint_path": str(self.blueprint_path),
            "ref2va_blueprint_path": str(self.ref2va_blueprint_path),
            "workflow_mode": self.workflow_mode,
            "colab_blueprint_candidates": [str(p) for p in self.colab_blueprint_candidates],
            "upload_subfolder": self.upload_subfolder,
            "width": self.width,
            "height": self.height,
            "length": self.length,
            "noise_seed": self.noise_seed,
            "unet_name": self.unet_name,
            "ref2va_unet_name": self.ref2va_unet_name,
            "clip_name": self.clip_name,
            "video_vae_name": self.video_vae_name,
            "audio_vae_name": self.audio_vae_name,
            "lora_name": self.lora_name,
            "lora_strength": self.lora_strength,
            "save_video_format": self.save_video_format,
            "poll_sec": self.poll_sec,
            "timeout_sec": self.timeout_sec,
        }


PROJECTS_ROOT = BASE_DIR / "projects"
