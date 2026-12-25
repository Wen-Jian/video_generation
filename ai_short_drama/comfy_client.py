"""MiniMax H3 ComfyUI API client, refactored from testmmxh3.py."""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import requests


def ensure_blueprint(cfg: dict[str, Any]) -> Path:
    bp_path = Path(cfg["blueprint_path"])
    if bp_path.exists():
        return bp_path

    for cand in cfg.get("colab_blueprint_candidates", []):
        cand_path = Path(cand)
        if cand_path.exists() and cand_path.resolve() != bp_path.resolve():
            bp_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cand_path, bp_path)
            return bp_path

    raise FileNotFoundError(
        f"Blueprint not found at {bp_path}. Please place 'Image to Video (MiniMax H3).json' there."
    )


def ensure_ref2va_blueprint(cfg: dict[str, Any]) -> Path:
    default_bp = Path(__file__).resolve().parent.parent / "blueprints" / "Reference to Video (MiniMax H3).json"
    bp_path = Path(cfg.get("ref2va_blueprint_path") or default_bp)
    if bp_path.exists():
        return bp_path
    if default_bp.exists():
        return default_bp
    raise FileNotFoundError(
        f"Ref2VA blueprint not found at {bp_path}. Please place 'Reference to Video (MiniMax H3).json' there."
    )


def _iter_links(sg_links: Any) -> list[tuple[int, str, int, str, int]]:
    items = list(sg_links.values()) if isinstance(sg_links, dict) else (sg_links or [])
    parsed: list[tuple[int, str, int, str, int]] = []
    for idx, lk in enumerate(items):
        if isinstance(lk, dict):
            parsed.append((
                int(lk.get("id", idx)),
                str(lk.get("origin_id", "")),
                int(lk.get("origin_slot", 0)),
                str(lk.get("target_id", "")),
                int(lk.get("target_slot", 0)),
            ))
        elif isinstance(lk, list) and len(lk) >= 5:
            parsed.append((int(lk[0]), str(lk[1]), int(lk[2]), str(lk[3]), int(lk[4])))
    return parsed


def _slot_to_input_name(node: dict[str, Any], slot: int, info: dict[str, Any] | None = None) -> str | None:
    specs = node.get("inputs") or []
    for sp in specs:
        if sp.get("slot_index") == slot and sp.get("name"):
            return str(sp["name"])
    if 0 <= slot < len(specs) and specs[slot].get("name"):
        return str(specs[slot]["name"])

    ctype = node.get("type") or node.get("class_type")
    if info and ctype in info:
        req = list((info[ctype].get("input") or {}).get("required", {}).keys())
        if 0 <= slot < len(req):
            return req[slot]
    return None


def find_subgraph(raw: dict[str, Any], target_name: str) -> dict[str, Any]:
    for sg in (raw.get("definitions") or {}).get("subgraphs", []):
        if sg.get("name") == target_name:
            return sg
    raise KeyError(f"Subgraph not found: {target_name}")


def build_prompt_from_subgraph(
    raw: dict[str, Any],
    image_ref: str,
    prompt_text: str,
    cfg: dict[str, Any],
    object_info: dict[str, Any] | None = None,
    width: int | None = None,
    height: int | None = None,
    length: int | None = None,
    noise_seed: int | None = None,
    filename_prefix: str = "h3_drama_shot",
) -> dict[str, Any]:
    sg = find_subgraph(raw, "Image to Video (MiniMax H3)")
    sg_nodes = sg.get("nodes", [])
    parsed_links = _iter_links(sg.get("links", []))

    sentinel_bindings: dict[int, list[tuple[str, str]]] = {}
    nodes_by_id = {str(n["id"]): n for n in sg_nodes}
    for _, src_nid, src_slot, dst_nid, dst_slot in parsed_links:
        try:
            src_num = int(src_nid)
        except ValueError:
            continue
        if src_num < 0 and dst_nid in nodes_by_id:
            dst_name = _slot_to_input_name(nodes_by_id[dst_nid], dst_slot, info=object_info)
            if dst_name:
                sentinel_bindings.setdefault(src_slot, []).append((dst_nid, dst_name))

    sg_input_idx = {
        inp.get("name"): i
        for i, inp in enumerate(sg.get("inputs", []))
        if inp.get("name")
    }

    prompt: dict[str, Any] = {
        "img_first": {
            "class_type": "LoadImage",
            "inputs": {"image": image_ref},
        }
    }

    create_video_nid: str | None = None
    for node in sg_nodes:
        if node.get("mode") in (2, 4):
            continue
        nid = str(node["id"])
        ctype = node.get("type") or node.get("class_type")
        if not ctype:
            continue
        if ctype == "CreateVideo":
            create_video_nid = nid

        inputs: dict[str, Any] = {}
        widgets_values = node.get("widgets_values")
        node_inputs_spec = node.get("inputs") or []

        if isinstance(widgets_values, list):
            if ctype in ("PrimitiveInt", "PrimitiveFloat", "PrimitiveBoolean", "PrimitiveString", "PrimitiveStringMultiline") and widgets_values:
                inputs["value"] = widgets_values[0]
            elif object_info and ctype in object_info:
                meta_in = object_info[ctype].get("input", {})
                widget_names: list[str] = []
                for section in ("required", "optional"):
                    for in_name, in_spec in (meta_in.get(section) or {}).items():
                        if isinstance(in_spec, list) and in_spec:
                            first = in_spec[0]
                            if isinstance(first, list) or first in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"):
                                widget_names.append(in_name)
                for in_name, val in zip(widget_names, widgets_values):
                    inputs.setdefault(in_name, val)
            else:
                w_idx = 0
                for spec in node_inputs_spec:
                    if "widget" in spec and w_idx < len(widgets_values):
                        name = spec.get("widget", {}).get("name") or spec.get("name")
                        if name:
                            inputs[name] = widgets_values[w_idx]
                        w_idx += 1
        elif isinstance(widgets_values, dict):
            inputs.update(widgets_values)

        for _, src_nid, src_slot, dst_nid, dst_slot in parsed_links:
            if dst_nid != nid:
                continue
            try:
                if int(src_nid) < 0:
                    continue
            except ValueError:
                continue
            dst_name = _slot_to_input_name(node, dst_slot, info=object_info)
            if dst_name:
                inputs[dst_name] = [src_nid, src_slot]

        if ctype == "UNETLoader" and "unet_name" in inputs:
            inputs["unet_name"] = cfg["unet_name"]
        elif ctype == "CLIPLoader" and "clip_name" in inputs:
            inputs["clip_name"] = cfg["clip_name"]
        elif ctype == "VAELoader" and "vae_name" in inputs:
            v = str(inputs["vae_name"]).lower()
            inputs["vae_name"] = cfg["audio_vae_name"] if "audio" in v else cfg["video_vae_name"]
        elif ctype == "RandomNoise":
            seed_val = int(noise_seed if noise_seed is not None else cfg["noise_seed"])
            for k in ("noise_seed", "seed"):
                if k in inputs:
                    inputs[k] = seed_val
        elif ctype == "MiniMaxH3ImageToVideo":
            inputs["prompt"] = prompt_text
            inputs["width"] = int(width if width is not None else cfg["width"])
            inputs["height"] = int(height if height is not None else cfg["height"])
            inputs["length"] = int(length if length is not None else cfg["length"])
        elif ctype == "LoraLoaderModelOnly" and cfg.get("lora_name"):
            inputs["lora_name"] = cfg["lora_name"]
            if "strength_model" in inputs:
                inputs["strength_model"] = float(cfg["lora_strength"])

        prompt[nid] = {"class_type": ctype, "inputs": inputs}

    ff_idx = sg_input_idx.get("first_frame")
    if ff_idx is not None:
        for dst_nid, input_name in sentinel_bindings.get(ff_idx, []):
            if dst_nid in prompt:
                prompt[dst_nid]["inputs"][input_name] = ["img_first", 0]

    if create_video_nid is None:
        raise RuntimeError("CreateVideo not found inside subgraph")

    if "images" not in prompt[create_video_nid]["inputs"]:
        vae_decode_ids = [nid for nid, nd in prompt.items() if nd.get("class_type") == "VAEDecode"]
        if vae_decode_ids:
            prompt[create_video_nid]["inputs"]["images"] = [vae_decode_ids[0], 0]

    # Remove disabled LoraLoaderModelOnly nodes and bypass their connections
    if not cfg.get("lora_name"):
        lora_nids = [nid for nid, nd in prompt.items() if nd.get("class_type") == "LoraLoaderModelOnly"]
        for lora_nid in lora_nids:
            upstream_model = prompt[lora_nid]["inputs"].get("model")
            if upstream_model is not None:
                for other_nid, other_nd in prompt.items():
                    if other_nid == lora_nid:
                        continue
                    for k, v in list(other_nd.get("inputs", {}).items()):
                        if isinstance(v, list) and len(v) == 2 and str(v[0]) == lora_nid:
                            other_nd["inputs"][k] = upstream_model
            del prompt[lora_nid]

    save_inputs: dict[str, Any] = {
        "video": [create_video_nid, 0],
        "filename_prefix": filename_prefix,
    }
    preferred_fmt = cfg.get("save_video_format", "auto")
    save_inputs["format"] = preferred_fmt
    if object_info and "SaveVideo" in object_info:
        save_input_spec = object_info["SaveVideo"].get("input", {})
        fmt_spec = (
            (save_input_spec.get("required") or {}).get("format")
            or (save_input_spec.get("optional") or {}).get("format")
        )
        fmt_choices: list[str] = []
        is_dynamic_combo = False
        if isinstance(fmt_spec, list) and fmt_spec:
            if fmt_spec[0] == "COMFY_DYNAMICCOMBO_V3":
                is_dynamic_combo = True
            if isinstance(fmt_spec[0], list):
                fmt_choices = [str(c) for c in fmt_spec[0]]
            elif len(fmt_spec) > 1 and isinstance(fmt_spec[1], dict):
                raw_opts = fmt_spec[1].get("options") or []
                fmt_choices = [
                    str(o["key"]) if isinstance(o, dict) and "key" in o else str(o)
                    for o in raw_opts
                ]
        if fmt_choices and preferred_fmt not in fmt_choices:
            save_inputs["format"] = fmt_choices[0]
        if is_dynamic_combo:
            save_inputs["codec"] = "auto"

    prompt["save_video"] = {"class_type": "SaveVideo", "inputs": save_inputs}
    return prompt


def build_prompt_from_ref2va_workflow(
    raw: dict[str, Any],
    image_refs: list[str],
    prompt_text: str,
    cfg: dict[str, Any],
    object_info: dict[str, Any] | None = None,
    width: int | None = None,
    height: int | None = None,
    length: int | None = None,
    noise_seed: int | None = None,
    filename_prefix: str = "h3_drama_shot",
) -> dict[str, Any]:
    """Convert flat 'Reference to Video (MiniMax H3).json' workflow into ComfyUI API prompt."""
    nodes = raw.get("nodes", [])
    parsed_links = _iter_links(raw.get("links", []))

    prompt: dict[str, Any] = {}
    ref_node_id: str | None = None
    prompt_text_node_id: str | None = None

    for node in nodes:
        if node.get("mode") in (2, 4):
            continue
        nid = str(node["id"])
        ctype = node.get("type") or node.get("class_type")
        if not ctype or ctype in ("MarkdownNote", "Note"):
            continue
        if ctype == "MiniMaxH3ReferenceToVideo":
            ref_node_id = nid
        if ctype == "PrimitiveStringMultiline":
            prompt_text_node_id = nid

        inputs: dict[str, Any] = {}
        widgets_values = node.get("widgets_values")
        node_inputs_spec = node.get("inputs") or []

        if isinstance(widgets_values, list):
            if ctype in ("PrimitiveInt", "PrimitiveFloat", "PrimitiveBoolean", "PrimitiveString", "PrimitiveStringMultiline") and widgets_values:
                inputs["value"] = widgets_values[0]
            elif object_info and ctype in object_info:
                meta_in = object_info[ctype].get("input", {})
                widget_names: list[str] = []
                for section in ("required", "optional"):
                    for in_name, in_spec in (meta_in.get(section) or {}).items():
                        if isinstance(in_spec, list) and in_spec:
                            first = in_spec[0]
                            if isinstance(first, list) or first in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"):
                                widget_names.append(in_name)
                for in_name, val in zip(widget_names, widgets_values):
                    inputs.setdefault(in_name, val)
            else:
                w_idx = 0
                for spec in node_inputs_spec:
                    if "widget" in spec and w_idx < len(widgets_values):
                        name = spec.get("widget", {}).get("name") or spec.get("name")
                        if name:
                            inputs[name] = widgets_values[w_idx]
                        w_idx += 1
        elif isinstance(widgets_values, dict):
            inputs.update(widgets_values)

        for _, src_nid, src_slot, dst_nid, dst_slot in parsed_links:
            if dst_nid != nid:
                continue
            dst_name = _slot_to_input_name(node, dst_slot, info=object_info)
            if dst_name:
                inputs[dst_name] = [src_nid, src_slot]

        if ctype == "UNETLoader":
            inputs["unet_name"] = cfg.get("ref2va_unet_name") or "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
            inputs.setdefault("weight_dtype", "default")
        elif ctype == "CLIPLoader":
            inputs["clip_name"] = cfg["clip_name"]
            if isinstance(widgets_values, list) and len(widgets_values) >= 2:
                inputs.setdefault("type", widgets_values[1])
            inputs.setdefault("device", "default")
        elif ctype == "VAELoader":
            v = str(widgets_values[0] if isinstance(widgets_values, list) and widgets_values else inputs.get("vae_name", "")).lower()
            inputs["vae_name"] = cfg["audio_vae_name"] if "audio" in v else cfg["video_vae_name"]
        elif ctype == "RandomNoise":
            seed_val = int(noise_seed if noise_seed is not None else cfg["noise_seed"])
            inputs["noise_seed"] = seed_val
        elif ctype == "SaveVideo":
            inputs["filename_prefix"] = filename_prefix
            inputs.setdefault("format", "auto")
            inputs.setdefault("codec", "auto")
        elif ctype == "LoraLoaderModelOnly" and cfg.get("lora_name"):
            inputs["lora_name"] = cfg["lora_name"]
            inputs["strength_model"] = float(cfg["lora_strength"])

        prompt[nid] = {"class_type": ctype, "inputs": inputs}

    if ref_node_id is None:
        raise RuntimeError("MiniMaxH3ReferenceToVideo node not found in Ref2VA workflow")

    # Set prompt text directly on the ref node (and PrimitiveStringMultiline if present)
    if prompt_text_node_id and prompt_text_node_id in prompt:
        prompt[prompt_text_node_id]["inputs"]["value"] = prompt_text
    r_inputs = prompt[ref_node_id]["inputs"]
    r_inputs["prompt"] = prompt_text
    r_inputs["width"] = int(width if width is not None else cfg["width"])
    r_inputs["height"] = int(height if height is not None else cfg["height"])
    r_inputs["length"] = int(length if length is not None else cfg["length"])

    # Remove old LoadImage nodes and bind our uploaded reference images
    for old_nid in [k for k, v in list(prompt.items()) if v.get("class_type") == "LoadImage"]:
        del prompt[old_nid]
    for k in list(r_inputs.keys()):
        if k.startswith("ref_images.ref_image_"):
            del r_inputs[k]

    for i, ref in enumerate(image_refs[:9]):
        img_nid = f"ref_img_{i}"
        prompt[img_nid] = {"class_type": "LoadImage", "inputs": {"image": ref}}
        r_inputs[f"ref_images.ref_image_{i}"] = [img_nid, 0]

    # Bypass LoraLoaderModelOnly when no lora_name is configured
    if not cfg.get("lora_name"):
        lora_nids = [nid for nid, nd in prompt.items() if nd.get("class_type") == "LoraLoaderModelOnly"]
        for lora_nid in lora_nids:
            upstream_model = prompt[lora_nid]["inputs"].get("model")
            if upstream_model is not None:
                for other_nid, other_nd in prompt.items():
                    if other_nid == lora_nid:
                        continue
                    for k, v in list(other_nd.get("inputs", {}).items()):
                        if isinstance(v, list) and len(v) == 2 and str(v[0]) == lora_nid:
                            other_nd["inputs"][k] = upstream_model
            del prompt[lora_nid]

    return prompt


def _upload_image(session: requests.Session, base_url: str, headers: dict[str, str], image_path: Path, subfolder: str) -> str:
    mime = "image/jpeg" if image_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    with image_path.open("rb") as f:
        up = session.post(
            f"{base_url}/upload/image",
            headers=headers,
            files={"image": (image_path.name, f, mime)},
            data={"subfolder": subfolder, "overwrite": "true"},
            timeout=60,
        )
    up.raise_for_status()
    up_data = up.json()
    return f"{up_data['subfolder']}/{up_data['name']}" if up_data.get("subfolder") else up_data["name"]


def _upload_video(session: requests.Session, base_url: str, headers: dict[str, str], video_path: Path, subfolder: str) -> str:
    with video_path.open("rb") as f:
        up = session.post(
            f"{base_url}/upload/image",
            headers=headers,
            files={"image": (video_path.name, f, "video/mp4")},
            data={"subfolder": subfolder, "overwrite": "true"},
            timeout=180,
        )
    up.raise_for_status()
    up_data = up.json()
    return f"{up_data['subfolder']}/{up_data['name']}" if up_data.get("subfolder") else up_data["name"]


def build_upscale_prompt(
    video_ref: str,
    upscale_model: str,
    *,
    fps: float = 24.0,
    filename_prefix: str = "h3_upscaled",
) -> dict[str, Any]:
    return {
        "1": {
            "class_type": "VHS_LoadVideo",
            "inputs": {
                "video": video_ref,
                "force_rate": 0,
                "force_size": "Disabled",
                "custom_width": 0,
                "custom_height": 0,
                "frame_load_cap": 0,
                "skip_first_frames": 0,
                "select_every_nth": 1,
            },
        },
        "2": {
            "class_type": "UpscaleModelLoader",
            "inputs": {
                "model_name": upscale_model,
            },
        },
        "3": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {
                "upscale_model": ["2", 0],
                "image": ["1", 0],
            },
        },
        "4": {
            "class_type": "VHS_VideoCombine",
            "inputs": {
                "images": ["3", 0],
                "audio": ["1", 2],
                "frame_rate": fps,
                "loop_count": 0,
                "filename_prefix": filename_prefix,
                "format": "video/h264-mp4",
                "pingpong": False,
                "save_output": True,
            },
        },
    }


def upscale_video(
    video_path: Path,
    out_path: Path,
    cfg: dict[str, Any],
    *,
    upscale_model: str | None = None,
    fps: float = 24.0,
) -> Path:
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    session = requests.Session()
    if cfg.get("username") or cfg.get("password"):
        session.auth = (cfg["username"], cfg["password"])
    headers = {"ngrok-skip-browser-warning": "true"}
    base_url = cfg["base_url"].rstrip("/")
    subfolder = cfg.get("upload_subfolder", "h3_drama_refs")

    model_name = (upscale_model or cfg.get("upscale_model") or "RealESRGAN_x2plus.pth").strip()
    video_ref = _upload_video(session, base_url, headers, video_path, subfolder)
    graph = build_upscale_prompt(
        video_ref=video_ref,
        upscale_model=model_name,
        fps=fps,
        filename_prefix=out_path.stem,
    )

    resp = session.post(f"{base_url}/prompt", headers=headers, json={"prompt": graph}, timeout=30)
    if resp.status_code >= 400:
        detail = resp.text[:1500]
        print(detail, file=sys.stderr)
        raise RuntimeError(f"ComfyUI /prompt HTTP {resp.status_code}: {detail}")

    payload = resp.json()
    if payload.get("node_errors"):
        raise RuntimeError(f"node_errors: {json.dumps(payload['node_errors'], ensure_ascii=False)}")

    prompt_id = payload["prompt_id"]
    print(f"[INFO] Submitted upscale prompt_id: {prompt_id} (model={model_name}, video={video_ref})")

    deadline = time.time() + int(cfg.get("timeout_sec", 1800))
    poll_sec = int(cfg.get("poll_sec", 5))
    while time.time() < deadline:
        try:
            hist_resp = session.get(f"{base_url}/history/{prompt_id}", headers=headers, timeout=30)
            hist_resp.raise_for_status()
            hist = hist_resp.json()
        except Exception as exc:
            print(f"[WARN] Polling /history/{prompt_id} failed: {exc}", file=sys.stderr)
            time.sleep(poll_sec)
            continue
        if prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(json.dumps(status, indent=2, ensure_ascii=False))
            for out in entry.get("outputs", {}).values():
                for key in ("gifs", "videos", "images"):
                    items = out.get(key) or []
                    if items:
                        it = items[0]
                        view_resp = session.get(
                            f"{base_url}/view",
                            headers=headers,
                            params={
                                "filename": it["filename"],
                                "subfolder": it.get("subfolder", ""),
                                "type": it.get("type", "output"),
                            },
                            timeout=180,
                        )
                        view_resp.raise_for_status()
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        out_path.write_bytes(view_resp.content)
                        print(f"[INFO] Saved upscaled [{key}]: {out_path} ({len(view_resp.content)} bytes)")
                        return out_path
            raise RuntimeError(f"No video output: {json.dumps(entry.get('outputs', {}), ensure_ascii=False)}")
        time.sleep(poll_sec)

    raise TimeoutError(f"Timed out waiting for upscale {prompt_id}")


def generate_video_from_ref(
    image_path: Path,
    prompt_text: str,
    out_path: Path,
    cfg: dict[str, Any],
    *,
    extra_image_paths: list[Path] | None = None,
    workflow_mode: str | None = None,
    width: int | None = None,
    height: int | None = None,
    length: int | None = None,
    noise_seed: int | None = None,
) -> Path:
    mode = (workflow_mode or cfg.get("workflow_mode") or "fl2va").lower()
    bp_path = ensure_ref2va_blueprint(cfg) if mode == "ref2va" else ensure_blueprint(cfg)
    if not image_path.exists():
        raise FileNotFoundError(f"Reference image not found: {image_path}")

    session = requests.Session()
    if cfg.get("username") or cfg.get("password"):
        session.auth = (cfg["username"], cfg["password"])
    headers = {"ngrok-skip-browser-warning": "true"}
    base_url = cfg["base_url"].rstrip("/")
    subfolder = cfg.get("upload_subfolder", "h3_drama_refs")

    object_info: dict[str, Any] | None = None
    try:
        info_resp = session.get(f"{base_url}/object_info", headers=headers, timeout=60)
        if info_resp.ok:
            object_info = info_resp.json()
    except Exception as exc:
        print(f"[WARN] /object_info skipped: {exc}", file=sys.stderr)

    image_ref = _upload_image(session, base_url, headers, image_path, subfolder)
    raw = json.loads(bp_path.read_text(encoding="utf-8"))

    if mode == "ref2va":
        all_refs = [image_ref]
        for extra in (extra_image_paths or []):
            if extra.exists() and extra.resolve() != image_path.resolve():
                all_refs.append(_upload_image(session, base_url, headers, extra, subfolder))
        graph = build_prompt_from_ref2va_workflow(
            raw,
            image_refs=all_refs,
            prompt_text=prompt_text,
            cfg=cfg,
            object_info=object_info,
            width=width,
            height=height,
            length=length,
            noise_seed=noise_seed,
            filename_prefix=out_path.stem,
        )
    else:
        graph = build_prompt_from_subgraph(
            raw,
            image_ref=image_ref,
            prompt_text=prompt_text,
            cfg=cfg,
            object_info=object_info,
            width=width,
            height=height,
            length=length,
            noise_seed=noise_seed,
            filename_prefix=out_path.stem,
        )

    resp = session.post(f"{base_url}/prompt", headers=headers, json={"prompt": graph}, timeout=30)
    if resp.status_code >= 400:
        detail = resp.text[:1500]
        print(detail, file=sys.stderr)
        raise RuntimeError(f"ComfyUI /prompt HTTP {resp.status_code}: {detail}")

    payload = resp.json()
    if payload.get("node_errors"):
        raise RuntimeError(f"node_errors: {json.dumps(payload['node_errors'], ensure_ascii=False)}")

    prompt_id = payload["prompt_id"]
    print(f"[INFO] Submitted prompt_id: {prompt_id} (mode={mode}, ref={image_ref})")

    deadline = time.time() + int(cfg.get("timeout_sec", 1800))
    poll_sec = int(cfg.get("poll_sec", 5))
    while time.time() < deadline:
        try:
            hist_resp = session.get(f"{base_url}/history/{prompt_id}", headers=headers, timeout=30)
            hist_resp.raise_for_status()
            hist = hist_resp.json()
        except Exception as exc:
            print(f"[WARN] Polling /history/{prompt_id} failed: {exc}", file=sys.stderr)
            time.sleep(poll_sec)
            continue
        if prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(json.dumps(status, indent=2, ensure_ascii=False))
            for out in entry.get("outputs", {}).values():
                for key in ("videos", "gifs", "images"):
                    items = out.get(key) or []
                    if items:
                        it = items[0]
                        view_resp = session.get(
                            f"{base_url}/view",
                            headers=headers,
                            params={
                                "filename": it["filename"],
                                "subfolder": it.get("subfolder", ""),
                                "type": it.get("type", "output"),
                            },
                            timeout=180,
                        )
                        view_resp.raise_for_status()
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        out_path.write_bytes(view_resp.content)
                        print(f"[INFO] Saved [{key}]: {out_path} ({len(view_resp.content)} bytes)")
                        return out_path
            raise RuntimeError(f"No video output: {json.dumps(entry.get('outputs', {}), ensure_ascii=False)}")
        time.sleep(poll_sec)

    raise TimeoutError(f"Timed out waiting for {prompt_id}")
