"""Analyze a short drama script to auto-generate character refs, scene refs, and shots."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

from .config import load_env_file


def _extract_json_object(text: str) -> dict[str, Any]:
    """Parse JSON strictly, or strip markdown code fences / surrounding prose."""
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", stripped, re.DOTALL)
    if fence_match:
        return json.loads(fence_match.group(1))

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(stripped[start : end + 1])

    raise ValueError(f"Model output is not valid JSON: {stripped[:300]}")


def _slugify(name: str, prefix: str, idx: int) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "_", name.strip()).strip("_").lower()
    if not cleaned:
        return f"{prefix}_{idx:02d}"
    return cleaned[:40]


def analyze_script_heuristic(script_text: str) -> dict[str, Any]:
    """Deterministic screenplay parser supporting Chinese & English short drama formats.

    Recognizes:
      - Scene headings: `【場景】...`, `## 場景 ...`, `第1場 ...`, `INT. ...` / `EXT. ...`
      - Character lists: `人物：甲、乙` or `角色：甲, 乙`
      - Dialogue lines: `角色名：台詞` or `角色名: 台詞`
      - Action lines: `△ 動作描述` or regular narrative lines
    """
    lines = [ln.strip() for ln in script_text.splitlines()]

    characters: dict[str, dict[str, Any]] = {}
    scenes: dict[str, dict[str, Any]] = {}
    shots: list[dict[str, Any]] = []

    current_scene_id = "scene_01"
    current_scene_name = "預設場景"
    current_scene_chars: list[str] = []

    scene_heading_re = re.compile(
        r"^(?:【\s*(?:場景|場次)\s*】\s*(.+)|#+\s*(?:場景|場次|Scene)\s*\d*[:：.\s]*(.+)|第\s*\d+\s*場\s*[:：.\s]*(.+)|((?:INT|EXT)\..+))$",
        re.IGNORECASE,
    )
    char_list_re = re.compile(r"^(?:人物|角色|Characters?)\s*[:：]\s*(.+)$", re.IGNORECASE)
    dialogue_re = re.compile(r"^([^\s:：△▲【#]{1,12})\s*[:：]\s*(.+)$")
    skip_speakers = {"場景", "場次", "時間", "地點", "備註", "標題", "title", "note", "scene", "time"}

    def ensure_scene(raw_name: str) -> tuple[str, str]:
        name = raw_name.strip()
        if name in scenes:
            return scenes[name]["id"], name
        sid = f"S{len(scenes) + 1:02d}_{_slugify(name, 'scene', len(scenes) + 1)}"
        ref_path = f"refs/scenes/{sid}.png"
        scenes[name] = {
            "id": sid,
            "name": name,
            "description": f"場景：{name}",
            "visual_prompt": f"cinematic establishing shot of {name}, short drama film still, detailed environment, natural lighting",
            "ref_image": ref_path,
        }
        return sid, name

    def ensure_character(raw_name: str) -> str:
        name = raw_name.strip()
        if name in characters:
            return characters[name]["id"]
        cid = f"C{len(characters) + 1:02d}_{_slugify(name, 'char', len(characters) + 1)}"
        ref_path = f"refs/characters/{cid}.png"
        characters[name] = {
            "id": cid,
            "name": name,
            "description": f"角色：{name}",
            "visual_prompt": f"portrait of {name}, consistent character design, studio lighting, short drama actor reference photo",
            "ref_image": ref_path,
        }
        return cid

    for ln in lines:
        if not ln or ln.startswith("---") or ln.startswith("```"):
            continue

        m_scene = scene_heading_re.match(ln)
        if m_scene:
            raw_name = next(g for g in m_scene.groups() if g)
            current_scene_id, current_scene_name = ensure_scene(raw_name)
            current_scene_chars = []
            continue

        m_chars = char_list_re.match(ln)
        if m_chars:
            names = [n.strip() for n in re.split(r"[、,，/]+", m_chars.group(1)) if n.strip()]
            for n in names:
                ensure_character(n)
                if n not in current_scene_chars:
                    current_scene_chars.append(n)
            continue

        if ln.startswith("#"):
            continue

        if ln.startswith(("△", "▲")):
            if current_scene_name not in scenes:
                current_scene_id, current_scene_name = ensure_scene(current_scene_name)
            action = ln.lstrip("△▲ ").strip()
            if not action:
                continue
            shot_id = f"SH{len(shots) + 1:03d}"
            primary_ref = (
                characters[current_scene_chars[0]]["ref_image"]
                if current_scene_chars
                else scenes[current_scene_name]["ref_image"]
            )
            shots.append({
                "id": shot_id,
                "scene_id": current_scene_id,
                "scene_name": current_scene_name,
                "characters": list(current_scene_chars),
                "type": "action",
                "dialogue": "",
                "action": action,
                "prompt": f"{current_scene_name}. {action}. cinematic short drama shot, smooth camera movement",
                "ref_image": primary_ref,
                "length": 124,
                "noise_seed": 42 + len(shots),
                "output_video": f"outputs/shots/{shot_id}.mp4",
            })
            continue

        m_dlg = dialogue_re.match(ln)
        if m_dlg:
            speaker, text = m_dlg.group(1).strip(), m_dlg.group(2).strip()
            if speaker.lower() in skip_speakers:
                continue
            if current_scene_name not in scenes:
                current_scene_id, current_scene_name = ensure_scene(current_scene_name)
            ensure_character(speaker)
            if speaker not in current_scene_chars:
                current_scene_chars.append(speaker)
            shot_id = f"SH{len(shots) + 1:03d}"
            shots.append({
                "id": shot_id,
                "scene_id": current_scene_id,
                "scene_name": current_scene_name,
                "characters": [speaker],
                "type": "dialogue",
                "speaker": speaker,
                "dialogue": text,
                "action": f"{speaker} speaking",
                "prompt": f"{current_scene_name}, {speaker} speaking emotionally, saying '{text}', close-up cinematic shot, natural facial expression",
                "ref_image": characters[speaker]["ref_image"],
                "length": 124,
                "noise_seed": 42 + len(shots),
                "output_video": f"outputs/shots/{shot_id}.mp4",
            })

    return {
        "characters": list(characters.values()),
        "scenes": list(scenes.values()),
        "shots": shots,
        "analyzer": "heuristic",
    }


def analyze_script_with_llm(script_text: str) -> dict[str, Any]:
    """Optional OpenAI-compatible LLM script analyzer.

    Reads env vars (automatically loaded from .env):
      - LLM_API_KEY (required)
      - LLM_BASE_URL (default: https://api.openai.com/v1)
      - LLM_MODEL (default: gpt-4o-mini)
    """
    load_env_file()
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        raise RuntimeError("LLM_API_KEY environment variable is not set.")

    base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

    system_prompt = (
        "You are an AI short drama director specializing in MiniMax H3 image-to-video storyboarding.\n"
        "Analyze the screenplay and return ONLY valid JSON (no markdown fences, no extra text) "
        "with top-level keys: characters, scenes, shots.\n\n"
        "Schema:\n"
        "- characters: [{id, name, description, visual_prompt, ref_image}]\n"
        "  - id: C01, C02, ...\n"
        "  - ref_image: 'refs/characters/C01_<slug>.png'\n"
        "  - visual_prompt: concise English portrait/appearance prompt for generating a character reference image.\n"
        "- scenes: [{id, name, description, visual_prompt, ref_image}]\n"
        "  - id: S01, S02, ...\n"
        "  - ref_image: 'refs/scenes/S01_<slug>.png'\n"
        "  - IMPORTANT: Deduplicate locations! Camera/framing notes in headings such as '（特寫切雙人）' or '(close-up)' "
        "are NOT new scenes—reuse the existing scene_id and scene_name.\n"
        "- shots: [{id, scene_id, scene_name, characters, type, speaker, dialogue, action, prompt, ref_image, "
        "continue_from_prev, length, noise_seed, output_video}]\n"
        "  - id: SH001, SH002, ...\n"
        "  - ref_image: 'refs/shots/SH001.png' (unique first-frame path per shot).\n"
        "  - output_video: 'outputs/shots/SH001.mp4'.\n"
        "  - continue_from_prev: boolean. ALWAYS false for SH001. Set true ONLY when this shot seamlessly continues "
        "the previous shot's exact moment/framing in the same location so the previous shot's last frame can be reused "
        "as this shot's first frame. Set false for scene changes, angle jumps, or new subjects needing a manual first frame.\n"
        "  - length: INTEGER FRAME COUNT (NOT seconds!). Default to 124 (MiniMax H3 standard). "
        "Never output small numbers like 4, 5, or 6.\n"
        "  - noise_seed: integer (e.g., 42, 43, ...).\n"
        "  - prompt: concise English MiniMax H3 video prompt focusing on camera movement, subject motion, lighting, and mood. "
        "If continue_from_prev is true, start the prompt with ONE brief sentence describing the previous shot's ending visual state "
        "(character pose, position, held object, expression, or camera framing) — e.g., "
        "'Continuing seamlessly from the previous shot where <visual state>, ...' — "
        "so the model maintains continuity without replaying past plot events."
    )

    resp = requests.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": script_text},
            ],
        },
        timeout=120,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    data = _extract_json_object(content)

    # Safeguard: ensure MiniMax H3 frame counts and SH001 continuity flag
    for idx, sh in enumerate(data.get("shots", [])):
        try:
            length_val = int(sh.get("length", 124))
        except (TypeError, ValueError):
            length_val = 124
        if length_val < 24:
            sh["length"] = 124
        else:
            sh["length"] = length_val
        if idx == 0:
            sh["continue_from_prev"] = False
        else:
            sh["continue_from_prev"] = bool(sh.get("continue_from_prev", False))

    data["analyzer"] = f"llm:{model}"
    return data
