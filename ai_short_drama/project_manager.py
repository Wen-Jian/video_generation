"""Project layout, reference checklist, generation, and video concatenation."""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .comfy_client import generate_video_from_ref, upscale_video
from .config import PROJECTS_ROOT, ComfyConfig, load_env_file
from .script_analyzer import analyze_script_heuristic, analyze_script_with_llm

SAMPLE_SCRIPT = """# AI 短劇企劃範例：雨夜咖啡館

【場景】雨夜霓虹街頭
人物：林澈、蘇晴
△ 傾盆大雨打在濕漉漉的柏油路上，霓虹燈倒影閃爍，林澈撐著黑傘快步走過街角。

【場景】深夜咖啡館內
人物：林澈、蘇晴
△ 推開玻璃門，門鈴輕響。蘇晴坐在靠窗的位置，手指輕敲咖啡杯。
蘇晴：你遲到了三十分鐘，還以為你不會來了。
林澈：抱歉，路上出了點狀況。你剛剛說要給我看的東西呢？
△ 蘇晴從風衣口袋取出一個舊信封，緩緩推到桌面中央。
"""


def get_project_dir(name: str) -> Path:
    return PROJECTS_ROOT / name


def init_project(name: str, script_path: Path | None = None) -> Path:
    pdir = get_project_dir(name)
    for sub in ("refs/characters", "refs/scenes", "refs/shots", "outputs/shots", "outputs/final"):
        (pdir / sub).mkdir(parents=True, exist_ok=True)

    target_script = pdir / "script.md"
    if script_path is not None:
        shutil.copy2(script_path, target_script)
    elif not target_script.exists():
        target_script.write_text(SAMPLE_SCRIPT, encoding="utf-8")

    meta_path = pdir / "project.json"
    if not meta_path.exists():
        meta: dict[str, Any] = {
            "name": name,
            "script": "script.md",
            "comfy": ComfyConfig().to_dict(),
            "characters": [],
            "scenes": [],
            "shots": [],
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return pdir


def load_project(name: str) -> tuple[Path, dict[str, Any]]:
    pdir = get_project_dir(name)
    meta_path = pdir / "project.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Project not found: {pdir}")
    return pdir, json.loads(meta_path.read_text(encoding="utf-8"))


def save_project(pdir: Path, meta: dict[str, Any]) -> None:
    (pdir / "project.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def write_references_todo(pdir: Path, meta: dict[str, Any]) -> Path:
    lines = [
        f"# 參考圖上傳清單 — {meta['name']}",
        "",
        "請依照以下路徑上傳實際的參考圖片（支援 `.png` / `.jpg` / `.jpeg`）。",
        "",
        "## 角色參考圖 (Characters)",
        "",
    ]
    for ch in meta.get("characters", []):
        exists = (pdir / ch["ref_image"]).exists()
        mark = "x" if exists else " "
        lines.append(f"- [{mark}] **{ch['name']}** (`{ch['ref_image']}`)")
        lines.append(f"  - 建議提示詞: `{ch['visual_prompt']}`")

    lines.extend(["", "## 場景參考圖 (Scenes)", ""])
    for sc in meta.get("scenes", []):
        exists = (pdir / sc["ref_image"]).exists()
        mark = "x" if exists else " "
        lines.append(f"- [{mark}] **{sc['name']}** (`{sc['ref_image']}`)")
        lines.append(f"  - 建議提示詞: `{sc['visual_prompt']}`")

    lines.extend(["", "## 分鏡清單 (Shots)", ""])
    for sh in meta.get("shots", []):
        out_exists = (pdir / sh["output_video"]).exists()
        mark = "x" if out_exists else " "
        lines.append(
            f"- [{mark}] **{sh['id']}** ({sh['scene_name']}) — 參考圖: `{sh['ref_image']}` | 輸出: `{sh['output_video']}`"
        )
        lines.append(f"  - 影片提示詞: `{sh['prompt']}`")

    todo_path = pdir / "REFERENCES_TODO.md"
    todo_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return todo_path


def analyze_project(name: str, use_llm: bool = False) -> Path:
    pdir, meta = load_project(name)
    script_text = (pdir / meta.get("script", "script.md")).read_text(encoding="utf-8")

    result = analyze_script_with_llm(script_text) if use_llm else analyze_script_heuristic(script_text)
    meta["analyzer"] = result.get("analyzer", "unknown")
    meta["characters"] = result.get("characters", [])
    meta["scenes"] = result.get("scenes", [])
    meta["shots"] = result.get("shots", [])

    save_project(pdir, meta)
    return write_references_todo(pdir, meta)


def extract_last_frame(video_path: Path, out_image_path: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH; cannot extract last frame.")
    out_image_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-sseof",
            "-0.1",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_image_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out_image_path


def print_status(name: str) -> None:
    pdir, meta = load_project(name)
    print(f"=== Project: {meta['name']} ({pdir}) ===")
    print(f"Analyzer: {meta.get('analyzer', 'not run yet')}")

    chars = meta.get("characters", [])
    char_ready = sum(1 for c in chars if (pdir / c["ref_image"]).exists())
    print(f"\nCharacters ({char_ready}/{len(chars)} uploaded):")
    for c in chars:
        ok = "OK" if (pdir / c["ref_image"]).exists() else "MISSING"
        print(f"  [{ok}] {c['name']} -> {c['ref_image']}")

    scenes = meta.get("scenes", [])
    scene_ready = sum(1 for s in scenes if (pdir / s["ref_image"]).exists())
    print(f"\nScenes ({scene_ready}/{len(scenes)} uploaded):")
    for s in scenes:
        ok = "OK" if (pdir / s["ref_image"]).exists() else "MISSING"
        print(f"  [{ok}] {s['name']} -> {s['ref_image']}")

    shots = meta.get("shots", [])
    shot_done = sum(1 for sh in shots if (pdir / sh["output_video"]).exists())
    print(f"\nShots ({shot_done}/{len(shots)} generated):")
    for idx, sh in enumerate(shots):
        ok = "DONE" if (pdir / sh["output_video"]).exists() else "PENDING"
        if sh.get("continue_from_prev") and idx > 0:
            prev_out = pdir / shots[idx - 1]["output_video"]
            ref_ok = f"ref:FROM_PREV({shots[idx - 1]['id']})" if prev_out.exists() else f"ref:WAIT_PREV({shots[idx - 1]['id']})"
        else:
            ref_ok = "ref:OK" if (pdir / sh["ref_image"]).exists() else "ref:MISSING"
        print(f"  [{ok}] {sh['id']} ({ref_ok}) -> {sh['output_video']}")


def generate_shots(
    name: str,
    shot_id: str | None = None,
    generate_all: bool = False,
    dry_run: bool = False,
    randomize_seed: bool = False,
) -> None:
    pdir, meta = load_project(name)
    load_env_file()
    cfg = dict(meta.get("comfy", ComfyConfig().to_dict()))
    for env_key, cfg_key in (
        ("COMFY_BASE_URL", "base_url"),
        ("COMFY_USERNAME", "username"),
        ("COMFY_PASSWORD", "password"),
        ("COMFY_UPLOAD_SUBFOLDER", "upload_subfolder"),
    ):
        if os.environ.get(env_key):
            cfg[cfg_key] = os.environ[env_key]
    shots = meta.get("shots", [])
    if not shots:
        raise RuntimeError("No shots found. Run 'analyze' first.")

    if shot_id:
        targets = [sh for sh in shots if sh["id"] == shot_id]
        if not targets:
            raise ValueError(f"Shot not found: {shot_id}")
    elif generate_all:
        targets = shots
    else:
        targets = [shots[0]]

    index_by_id = {sh["id"]: i for i, sh in enumerate(shots)}
    for sh in targets:
        idx = index_by_id[sh["id"]]
        out_path = pdir / sh["output_video"]
        if generate_all and not shot_id and out_path.exists():
            print(f"[SKIP] {sh['id']}: already generated {out_path}")
            continue
        use_prev = bool(sh.get("continue_from_prev")) and idx > 0

        if use_prev:
            prev_sh = shots[idx - 1]
            prev_video = pdir / prev_sh["output_video"]
            ref_path = pdir / "refs" / "shots" / f"{sh['id']}_prev_last.png"
            if dry_run:
                status = f"FROM_PREV({prev_sh['id']})" if prev_video.exists() else f"WAIT_PREV({prev_sh['id']})"
                print(f"[DRY-RUN] {sh['id']} | ref={ref_path} ({status}) | out={out_path}")
                print(f"          prompt={sh['prompt']}")
                continue
            if not prev_video.exists():
                print(f"[SKIP] {sh['id']}: waiting for previous shot video {prev_video}")
                continue
            print(f"[INFO] Extracting last frame from {prev_sh['id']} -> {ref_path}")
            extract_last_frame(prev_video, ref_path)
        else:
            ref_path = pdir / sh["ref_image"]
            if dry_run:
                exists = "OK" if ref_path.exists() else "MISSING"
                print(f"[DRY-RUN] {sh['id']} | ref={ref_path} ({exists}) | out={out_path}")
                print(f"          prompt={sh['prompt']}")
                continue
            if not ref_path.exists():
                print(f"[SKIP] {sh['id']}: missing reference image {ref_path}")
                continue

        wf_mode = (cfg.get("workflow_mode") or "fl2va").lower()
        extra_refs: list[Path] = []
        if wf_mode == "ref2va":
            for ch in meta.get("characters", []):
                ch_path = pdir / ch["ref_image"]
                if ch_path.exists():
                    extra_refs.append(ch_path)

        if randomize_seed:
            new_seed = random.randint(1, 2_147_483_647)
            sh["noise_seed"] = new_seed
            save_project(pdir, meta)
            print(f"[INFO] Randomized seed for {sh['id']} -> {new_seed}")

        print(f"[RUN] Generating {sh['id']} (mode={wf_mode}, extra_refs={len(extra_refs)}, seed={sh.get('noise_seed', cfg.get('noise_seed', 42))}) -> {out_path}")
        generate_video_from_ref(
            image_path=ref_path,
            prompt_text=sh["prompt"],
            out_path=out_path,
            cfg=cfg,
            extra_image_paths=extra_refs,
            workflow_mode=wf_mode,
            length=int(sh.get("length", cfg.get("length", 124))),
            noise_seed=int(sh.get("noise_seed", cfg.get("noise_seed", 42))),
        )


def _resolve_comfy_cfg(meta: dict[str, Any]) -> dict[str, Any]:
    cfg = dict(meta.get("comfy", ComfyConfig().to_dict()))
    for env_key, cfg_key in (
        ("COMFY_BASE_URL", "base_url"),
        ("COMFY_USERNAME", "username"),
        ("COMFY_PASSWORD", "password"),
        ("COMFY_UPLOAD_SUBFOLDER", "upload_subfolder"),
    ):
        if os.environ.get(env_key):
            cfg[cfg_key] = os.environ[env_key]
    return cfg


def upscale_shot(name: str, shot_id: str, upscale_model: str | None = None) -> Path:
    load_env_file()
    pdir, meta = load_project(name)
    cfg = _resolve_comfy_cfg(meta)
    if not cfg.get("base_url"):
        raise RuntimeError("COMFY_BASE_URL is not configured. Set it in ai_short_drama/.env or project.json.")

    target = next((sh for sh in meta.get("shots", []) if sh["id"] == shot_id), None)
    if not target:
        raise ValueError(f"Shot not found: {shot_id}")

    in_path = pdir / target["output_video"]
    if not in_path.exists():
        raise FileNotFoundError(f"Shot video not generated yet: {in_path}")

    rel_out = f"outputs/shots/{shot_id}_upscaled.mp4"
    out_path = pdir / rel_out
    print(f"[RUN] Upscaling {shot_id} -> {out_path}")
    upscale_video(
        video_path=in_path,
        out_path=out_path,
        cfg=cfg,
        upscale_model=upscale_model,
    )
    target["upscaled_video"] = rel_out
    save_project(pdir, meta)
    return out_path


def upscale_final_video(name: str, upscale_model: str | None = None) -> Path:
    load_env_file()
    pdir, meta = load_project(name)
    cfg = _resolve_comfy_cfg(meta)
    if not cfg.get("base_url"):
        raise RuntimeError("COMFY_BASE_URL is not configured. Set it in ai_short_drama/.env or project.json.")

    in_path = pdir / "outputs" / "final" / "final_drama.mp4"
    if not in_path.exists():
        raise FileNotFoundError(f"Final video not generated yet: {in_path}")

    out_path = pdir / "outputs" / "final" / "final_drama_upscaled.mp4"
    print(f"[RUN] Upscaling final video -> {out_path}")
    upscale_video(
        video_path=in_path,
        out_path=out_path,
        cfg=cfg,
        upscale_model=upscale_model,
    )
    return out_path


def concat_shots(name: str, output_name: str = "final_drama.mp4") -> Path:
    pdir, meta = load_project(name)
    ready_shots = [sh for sh in meta.get("shots", []) if (pdir / sh["output_video"]).exists()]
    if not ready_shots:
        raise RuntimeError("No generated shot videos found to concatenate.")

    video_paths = [pdir / sh["output_video"] for sh in ready_shots]

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH.")

    list_file = pdir / "outputs" / "final" / "concat_list.txt"
    list_file.parent.mkdir(parents=True, exist_ok=True)
    list_file.write_text("\n".join(f"file '{p.resolve()}'" for p in video_paths) + "\n", encoding="utf-8")

    out_path = pdir / "outputs" / "final" / output_name
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_path)],
        check=True,
    )
    print(f"[INFO] Final video saved: {out_path}")
    return out_path
