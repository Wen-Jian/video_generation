"""Zero-dependency Web UI for the AI Short Drama Generation project."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import shutil
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .config import PROJECTS_ROOT, load_env_file
from .project_manager import (
    analyze_project,
    concat_shots,
    generate_shots,
    get_project_dir,
    init_project,
    load_project,
    upscale_final_video,
    upscale_shot,
    write_references_todo,
)

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>AI 短劇生成工作台 (MiniMax H3)</title>
<style>
  :root {
    --bg: #0f1117;
    --panel: #171a23;
    --panel-2: #1f2430;
    --border: #2c3344;
    --text: #e6e9f2;
    --muted: #9aa4b8;
    --accent: #6c8cff;
    --accent-hover: #839eff;
    --ok: #38c172;
    --warn: #f59e0b;
    --err: #ef4444;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif;
    background: var(--bg); color: var(--text); display: flex; min-height: 100vh;
  }
  aside {
    width: 260px; background: var(--panel); border-right: 1px solid var(--border);
    padding: 16px; display: flex; flex-direction: column; gap: 12px;
  }
  main { flex: 1; padding: 24px; overflow-y: auto; max-width: 1200px; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  h2 { font-size: 16px; margin: 0 0 12px; }
  .sub { font-size: 12px; color: var(--muted); }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  input[type="text"], textarea, select {
    background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 8px 10px; font-size: 13px; width: 100%;
  }
  textarea { min-height: 220px; font-family: ui-monospace, SFMono-Regular, monospace; line-height: 1.5; }
  button {
    background: var(--accent); color: #fff; border: none; border-radius: 6px;
    padding: 8px 12px; font-size: 13px; cursor: pointer; font-weight: 500;
  }
  button:hover { background: var(--accent-hover); }
  button.secondary { background: var(--panel-2); border: 1px solid var(--border); color: var(--text); }
  button.secondary:hover { background: #293040; }
  button.ok { background: var(--ok); color: #09130c; }
  .proj-item {
    padding: 8px 10px; border-radius: 6px; cursor: pointer; font-size: 13px;
    border: 1px solid transparent; color: var(--text);
  }
  .proj-item:hover { background: var(--panel-2); }
  .proj-item.active { background: #24304d; border-color: var(--accent); }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
    padding: 16px; margin-bottom: 16px;
  }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
  .ref-card {
    background: var(--panel-2); border: 1px solid var(--border); border-radius: 8px;
    padding: 12px; display: flex; flex-direction: column; gap: 8px;
  }
  .ref-img {
    width: 100%; height: 150px; object-fit: cover; border-radius: 6px;
    background: #10131a; border: 1px dashed var(--border); display: flex;
    align-items: center; justify-content: center; color: var(--muted); font-size: 12px;
  }
  .badge {
    font-size: 11px; padding: 2px 7px; border-radius: 999px; font-weight: 600;
  }
  .badge.ok { background: rgba(56,193,114,.18); color: var(--ok); }
  .badge.missing { background: rgba(245,158,11,.18); color: var(--warn); }
  .shot-card {
    background: var(--panel-2); border: 1px solid var(--border); border-radius: 8px;
    padding: 12px; margin-bottom: 10px;
  }
  video { width: 100%; max-width: 480px; border-radius: 6px; margin-top: 8px; background: #000; }
  .toast {
    position: fixed; bottom: 20px; right: 20px; background: var(--panel-2);
    border: 1px solid var(--accent); padding: 10px 14px; border-radius: 8px;
    font-size: 13px; max-width: 420px; display: none; z-index: 99;
  }
  .toast.err { border-color: var(--err); color: #fecaca; }
  .loading-overlay {
    position: fixed; inset: 0; background: rgba(15, 17, 23, 0.78);
    backdrop-filter: blur(3px); z-index: 200;
    display: none; flex-direction: column; align-items: center; justify-content: center; gap: 14px;
  }
  .loading-overlay.show { display: flex; }
  .spinner {
    width: 42px; height: 42px; border: 4px solid rgba(255,255,255,.15);
    border-top-color: var(--accent); border-radius: 50%;
    animation: spin 0.9s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  .proj-item-row { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
  .proj-item-row .proj-item { flex: 1; margin-bottom: 0; }
  .proj-del-btn {
    background: transparent; border: 1px solid var(--border); color: var(--muted);
    padding: 4px 8px; border-radius: 6px; font-size: 12px; cursor: pointer;
  }
  .proj-del-btn:hover { border-color: var(--err); color: #fecaca; }
  .env-box { font-size: 12px; color: var(--muted); border-top: 1px solid var(--border); padding-top: 10px; margin-top: auto; }
  code { font-size: 12px; background: #10131a; padding: 1px 4px; border-radius: 4px; }
</style>
</head>
<body>
<div class="loading-overlay" id="loadingOverlay">
  <div class="spinner"></div>
  <div id="loadingText" style="font-size:15px; font-weight:600;">處理中，請稍候...</div>
</div>
<aside>
  <div>
    <h1>AI 短劇生成工作台</h1>
    <div class="sub">MiniMax H3 + ComfyUI</div>
  </div>
  <div class="row">
    <input type="text" id="newProjName" placeholder="新專案名稱" />
    <button onclick="createProject()">建立</button>
  </div>
  <div class="sub">專案列表</div>
  <div id="projList"></div>
  <div class="env-box" id="envBox">讀取環境設定中...</div>
</aside>

<main>
  <div id="emptyState" class="card">請從左側選擇或建立一個短劇專案。</div>
  <div id="workspace" style="display:none;">
    <div class="card">
      <div class="row" style="justify-content:space-between;">
        <div>
          <h2 id="projTitle" style="margin:0;"></h2>
          <div class="sub" id="projMeta"></div>
        </div>
        <div class="row">
          <select id="workflowModeSelect" style="width:auto;" onchange="updateWorkflowMode(this.value)" title="切換生成模型與工作流">
            <option value="fl2va">模型：FL2VA（首尾幀 / I2V）</option>
            <option value="ref2va">模型：Ref2VA（多圖參考 / R2V）</option>
          </select>
          <button class="secondary" onclick="refreshProject()">重新整理</button>
          <button class="secondary" onclick="saveScript()">儲存腳本</button>
          <button onclick="analyze(false)">分析腳本（離線規則）</button>
          <button onclick="analyze(true)">分析腳本（LLM / .env）</button>
        </div>
      </div>
      <div style="margin-top:12px;">
        <textarea id="scriptBox" placeholder="在此輸入短劇腳本..."></textarea>
      </div>
    </div>

    <div class="card">
      <h2>角色參考圖 (Characters)</h2>
      <div class="grid" id="charGrid"></div>
    </div>

    <div class="card">
      <h2>場景參考圖 (Scenes)</h2>
      <div class="grid" id="sceneGrid"></div>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between; margin-bottom:10px;">
        <h2 style="margin:0;">分鏡與生成 (Shots)</h2>
        <div class="row">
          <button class="secondary" onclick="generateAll()">全部生成</button>
          <button class="ok" onclick="concatVideo()">串接成完整短劇</button>
        </div>
      </div>
      <div id="shotList"></div>
      <div id="finalVideoBox" style="margin-top:12px;"></div>
    </div>
  </div>
</main>

<div class="toast" id="toast"></div>

<script>
let currentProj = null;

function toast(msg, isErr=false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast" + (isErr ? " err" : "");
  el.style.display = "block";
  setTimeout(() => { el.style.display = "none"; }, 4500);
}

async function api(url, opts={}) {
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "API error");
  return data;
}

async function loadEnv() {
  try {
    const info = await api("/api/env");
    document.getElementById("envBox").innerHTML =
      `<div><b>LLM:</b> ${info.llm_model}</div>` +
      `<div><b>API Key:</b> ${info.llm_key_set ? "已設定" : "未設定 (.env)"}</div>` +
      `<div><b>ComfyUI:</b> ${info.comfy_base_url ? "已設定" : "未設定"}</div>`;
  } catch (e) {}
}

async function loadProjects() {
  const data = await api("/api/projects");
  const list = document.getElementById("projList");
  list.innerHTML = "";
  for (const name of data.projects) {
    const row = document.createElement("div");
    row.className = "proj-item-row";
    const div = document.createElement("div");
    div.className = "proj-item" + (name === currentProj ? " active" : "");
    div.textContent = name;
    div.onclick = () => openProject(name);
    const delBtn = document.createElement("button");
    delBtn.className = "proj-del-btn";
    delBtn.title = `刪除專案 ${name}`;
    delBtn.textContent = "刪除";
    delBtn.onclick = (e) => { e.stopPropagation(); deleteProject(name); };
    row.appendChild(div);
    row.appendChild(delBtn);
    list.appendChild(row);
  }
}

async function deleteProject(name) {
  if (!confirm(`確定要刪除專案「${name}」及其所有檔案嗎？此操作無法復原。`)) return;
  try {
    await api("/api/project/delete", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name})
    });
    if (currentProj === name) {
      currentProj = null;
      document.getElementById("workspace").style.display = "none";
      document.getElementById("emptyState").style.display = "block";
    }
    toast("已刪除專案：" + name);
    await loadProjects();
  } catch (e) { toast(e.message, true); }
}

async function createProject() {
  const name = document.getElementById("newProjName").value.trim();
  if (!name) return toast("請輸入專案名稱", true);
  try {
    await api("/api/projects", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name})
    });
    document.getElementById("newProjName").value = "";
    toast("已建立專案：" + name);
    await loadProjects();
    await openProject(name);
  } catch (e) { toast(e.message, true); }
}

async function openProject(name) {
  currentProj = name;
  await loadProjects();
  await refreshProject();
}

async function refreshProject() {
  if (!currentProj) return;
  try {
    const p = await api(`/api/project?name=${encodeURIComponent(currentProj)}`);
    document.getElementById("emptyState").style.display = "none";
    document.getElementById("workspace").style.display = "block";
    document.getElementById("projTitle").textContent = p.meta.name;
    const wfMode = (p.meta.comfy && p.meta.comfy.workflow_mode) || "fl2va";
    const wfSel = document.getElementById("workflowModeSelect");
    if (wfSel) wfSel.value = wfMode;
    document.getElementById("projMeta").textContent =
      `解析方式：${p.meta.analyzer || "尚未分析"} ｜ 模型：${wfMode.toUpperCase()} ｜ 角色：${p.meta.characters.length} ｜ 場景：${p.meta.scenes.length} ｜ 分鏡：${p.meta.shots.length}`;
    document.getElementById("scriptBox").value = p.script;
    renderRefs("charGrid", p.meta.characters, p.existing_files);
    renderRefs("sceneGrid", p.meta.scenes, p.existing_files);
    renderShots(p.meta.shots, p.existing_files);
    const finalPath = "outputs/final/final_drama.mp4";
    const finalUpPath = "outputs/final/final_drama_upscaled.mp4";
    const fb = document.getElementById("finalVideoBox");
    if (p.existing_files.includes(finalPath)) {
      const upHtml = p.existing_files.includes(finalUpPath)
        ? `<div class="sub" style="margin-top:8px;">完整短劇（後製放大版）：</div><video controls src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(finalUpPath)}&t=${Date.now()}"></video>`
        : "";
      fb.innerHTML = `<div class="row" style="justify-content:space-between;margin-bottom:6px;"><div class="sub">完整短劇預覽：</div><button class="secondary" onclick="upscaleFinal()">後製放大最終版</button></div><video controls src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(finalPath)}&t=${Date.now()}"></video>${upHtml}`;
    } else {
      fb.innerHTML = "";
    }
  } catch (e) { toast(e.message, true); }
}

function renderRefs(elId, items, existing) {
  const el = document.getElementById(elId);
  el.innerHTML = "";
  if (!items.length) {
    el.innerHTML = `<div class="sub">尚未解析出資料，請先點擊「分析腳本」。</div>`;
    return;
  }
  for (const it of items) {
    const has = existing.includes(it.ref_image);
    const card = document.createElement("div");
    card.className = "ref-card";
    const preview = has
      ? `<img class="ref-img" src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(it.ref_image)}&t=${Date.now()}" />`
      : `<div class="ref-img">尚未上傳參考圖</div>`;
    card.innerHTML = `
      <div class="row" style="justify-content:space-between;">
        <strong>${it.name}</strong>
        <span class="badge ${has ? "ok" : "missing"}">${has ? "已上傳" : "待上傳"}</span>
      </div>
      ${preview}
      <div class="sub"><code>${it.ref_image}</code></div>
      <div class="sub">${it.visual_prompt || ""}</div>
      <input type="file" accept="image/*" onchange="uploadRef(this, '${it.ref_image}')" />
    `;
    el.appendChild(card);
  }
}

function renderShots(shots, existing) {
  const el = document.getElementById("shotList");
  el.innerHTML = "";
  if (!shots.length) {
    el.innerHTML = `<div class="sub">尚無分鏡資料。</div>`;
    return;
  }
  for (let i = 0; i < shots.length; i++) {
    const sh = shots[i];
    const prev = i > 0 ? shots[i - 1] : null;
    const usePrev = Boolean(sh.continue_from_prev && prev);
    const prevReady = prev ? existing.includes(prev.output_video) : false;
    const refOk = usePrev ? prevReady : existing.includes(sh.ref_image);
    const refLabel = usePrev
      ? (prevReady ? `沿用 ${prev.id} 尾幀` : `待生成 ${prev.id}`)
      : (refOk ? "首幀圖OK" : "缺首幀圖");
    const outOk = existing.includes(sh.output_video);
    const upRel = sh.upscaled_video || `outputs/shots/${sh.id}_upscaled.mp4`;
    const upOk = existing.includes(upRel);
    const div = document.createElement("div");
    div.className = "shot-card";
    const t = Date.now();
    const videosHtml = (outOk && upOk)
      ? `<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:8px;">
           <div>
             <div class="sub" style="margin-bottom:4px;">原片（<code>${sh.output_video}</code>）：</div>
             <video controls style="width:100%;" src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(sh.output_video)}&t=${t}"></video>
           </div>
           <div>
             <div class="sub" style="margin-bottom:4px;">後製放大版（<code>${upRel}</code>）：</div>
             <video controls style="width:100%;" src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(upRel)}&t=${t}"></video>
           </div>
         </div>`
      : `${outOk ? `<div class="sub" style="margin-top:8px;">原片（<code>${sh.output_video}</code>）：</div><video controls src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(sh.output_video)}&t=${t}"></video>` : ""}
         ${upOk ? `<div class="sub" style="margin-top:8px;">後製放大版（<code>${upRel}</code>）：</div><video controls src="/api/file?name=${encodeURIComponent(currentProj)}&path=${encodeURIComponent(upRel)}&t=${t}"></video>` : ""}`;
    const upscaleBtn = outOk
      ? `<button class="secondary" onclick="upscaleShot('${sh.id}')">後製放大</button>`
      : "";
    const prevToggle = prev
      ? `<label class="sub" style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;margin-right:8px;">
           <input type="checkbox" ${usePrev ? "checked" : ""} onchange="toggleContinuePrev('${sh.id}', this.checked)" />
           連續上一幕尾幀
         </label>`
      : "";
    const refDetail = usePrev
      ? `<div class="sub" style="margin-top:6px;">首幀來源：自動擷取上一幕 <code>${prev.id}</code> 尾幀</div>`
      : `<div class="row" style="margin-top:6px;">
           <span class="sub">首幀圖：<code>${sh.ref_image}</code></span>
           <input type="file" accept="image/*" onchange="uploadRef(this, '${sh.ref_image}')" />
         </div>`;
    div.innerHTML = `
      <div class="row" style="justify-content:space-between;">
        <div>
          <strong>${sh.id}</strong> — ${sh.scene_name}
          <span class="badge ${refOk ? "ok" : "missing"}">${refLabel}</span>
          <span class="badge ${outOk ? "ok" : "missing"}">${outOk ? "已生成" : "待生成"}</span>
          ${upOk ? '<span class="badge ok">已放大</span>' : ''}
        </div>
        <div class="row">
          ${prevToggle}
          <button class="secondary" onclick="generateOne('${sh.id}', false)">生成此鏡</button>
          <button class="secondary" onclick="generateOne('${sh.id}', true)">換種子重生成</button>
          ${upscaleBtn}
        </div>
      </div>
      ${refDetail}
      <div class="sub" style="margin-top:4px;">${sh.prompt}</div>
      ${videosHtml}
    `;
    el.appendChild(div);
  }
}

async function updateWorkflowMode(mode) {
  if (!currentProj) return;
  try {
    await api("/api/comfy/update", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, workflow_mode: mode})
    });
    toast(mode === "ref2va" ? "已切換為 Ref2VA（多圖參考，自動帶入角色圖）" : "已切換為 FL2VA（首尾幀 / I2V）");
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

async function toggleContinuePrev(shotId, checked) {
  try {
    await api("/api/shot/update", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, shot_id: shotId, continue_from_prev: checked})
    });
    toast(checked ? `${shotId} 已改為沿用上一幕尾幀` : `${shotId} 已改為手動上傳首幀圖`);
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

async function saveScript() {
  try {
    await api("/api/script", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, content: document.getElementById("scriptBox").value})
    });
    toast("腳本已儲存");
  } catch (e) { toast(e.message, true); }
}

function showLoading(msg) {
  document.getElementById("loadingText").textContent = msg || "處理中，請稍候...";
  document.getElementById("loadingOverlay").classList.add("show");
}

function hideLoading() {
  document.getElementById("loadingOverlay").classList.remove("show");
}

async function analyze(useLlm) {
  await saveScript();
  if (useLlm) {
    showLoading("正在等待 LLM 分析腳本與生成分鏡，請稍候...");
  } else {
    toast("正在分析腳本...");
  }
  try {
    await api("/api/analyze", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, use_llm: useLlm})
    });
    toast("腳本分析完成！");
    await refreshProject();
  } catch (e) {
    toast(e.message, true);
  } finally {
    hideLoading();
  }
}

async function uploadRef(input, relPath) {
  const file = input.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = async () => {
    try {
      await api("/api/upload_ref", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name: currentProj, rel_path: relPath, data_url: reader.result})
      });
      toast("參考圖已上傳：" + relPath);
      await refreshProject();
    } catch (e) { toast(e.message, true); }
  };
  reader.readAsDataURL(file);
}

async function generateOne(shotId, randomizeSeed = false) {
  toast(randomizeSeed ? `正在換新種子並送出 ${shotId} 至 ComfyUI 生成（請稍候）...` : `正在送出 ${shotId} 至 ComfyUI 生成（請稍候）...`);
  try {
    await api("/api/generate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, shot_id: shotId, randomize_seed: randomizeSeed})
    });
    toast(`${shotId} 生成完成！`);
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

async function upscaleShot(shotId) {
  toast(`正在送出 ${shotId} 至 ComfyUI 進行後製放大（請稍候）...`);
  try {
    await api("/api/upscale", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, shot_id: shotId})
    });
    toast(`${shotId} 後製放大完成！`);
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

async function generateAll() {
  toast("正在批次生成所有已具備參考圖的分鏡（請稍候）...");
  try {
    await api("/api/generate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj, all: true})
    });
    toast("批次生成完成！");
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

async function upscaleFinal() {
  toast("正在送出完整短劇至 ComfyUI 進行後製放大（請稍候）...");
  try {
    await api("/api/upscale_final", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj})
    });
    toast("完整短劇後製放大完成！");
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

async function concatVideo() {
  toast("正在透過 ffmpeg 串接影片...");
  try {
    await api("/api/concat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: currentProj})
    });
    toast("完整短劇串接完成！");
    await refreshProject();
  } catch (e) { toast(e.message, true); }
}

loadEnv();
loadProjects();
</script>
</body>
</html>
"""


class DramaUIHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(body.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        try:
            if parsed.path == "/":
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if parsed.path == "/api/env":
                load_env_file()
                self._send_json({
                    "llm_model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
                    "llm_base_url": os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
                    "llm_key_set": bool(os.environ.get("LLM_API_KEY")),
                    "comfy_base_url": os.environ.get("COMFY_BASE_URL", ""),
                })
                return

            if parsed.path == "/api/projects":
                PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
                names = sorted(
                    p.name for p in PROJECTS_ROOT.iterdir()
                    if p.is_dir() and (p / "project.json").exists()
                )
                self._send_json({"projects": names})
                return

            if parsed.path == "/api/project":
                name = qs.get("name", [""])[0]
                pdir, meta = load_project(name)
                script_text = (pdir / meta.get("script", "script.md")).read_text(encoding="utf-8")
                existing = []
                for sub in ("refs/characters", "refs/scenes", "refs/shots", "outputs/shots", "outputs/final"):
                    d = pdir / sub
                    if d.exists():
                        for f in d.iterdir():
                            if f.is_file():
                                existing.append(f"{sub}/{f.name}")
                self._send_json({"meta": meta, "script": script_text, "existing_files": existing})
                return

            if parsed.path == "/api/file":
                name = qs.get("name", [""])[0]
                rel = unquote(qs.get("path", [""])[0])
                pdir = get_project_dir(name).resolve()
                target = (pdir / rel).resolve()
                if not str(target).startswith(str(pdir)) or not target.exists():
                    self.send_error(404)
                    return
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                blob = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(blob)))
                self.end_headers()
                self.wfile.write(blob)
                return

            self.send_error(404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            body = self._read_json()
            if parsed.path == "/api/projects":
                name = str(body.get("name", "")).strip()
                if not name:
                    self._send_json({"error": "專案名稱不可為空"}, status=400)
                    return
                pdir = init_project(name)
                self._send_json({"ok": True, "path": str(pdir)})
                return

            if parsed.path == "/api/project/delete":
                name = str(body.get("name", "")).strip()
                if not name or "/" in name or "\\" in name or name in (".", ".."):
                    self._send_json({"error": "無效的專案名稱"}, status=400)
                    return
                target = (PROJECTS_ROOT / name).resolve()
                root = PROJECTS_ROOT.resolve()
                if target.parent != root or not target.exists():
                    self._send_json({"error": "找不到該專案"}, status=404)
                    return
                shutil.rmtree(target)
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/script":
                pdir, meta = load_project(body["name"])
                (pdir / meta.get("script", "script.md")).write_text(body.get("content", ""), encoding="utf-8")
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/analyze":
                analyze_project(body["name"], use_llm=bool(body.get("use_llm")))
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/upload_ref":
                pdir, meta = load_project(body["name"])
                rel = str(body["rel_path"]).lstrip("/")
                target = (pdir / rel).resolve()
                if not str(target).startswith(str(pdir.resolve())):
                    self._send_json({"error": "Invalid path"}, status=400)
                    return
                data_url = str(body["data_url"])
                if "," in data_url:
                    _, b64 = data_url.split(",", 1)
                else:
                    b64 = data_url
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(base64.b64decode(b64))
                write_references_todo(pdir, meta)
                self._send_json({"ok": True, "path": rel})
                return

            if parsed.path == "/api/comfy/update":
                pdir, meta = load_project(body["name"])
                comfy = meta.setdefault("comfy", {})
                mode = str(body.get("workflow_mode", "fl2va")).lower()
                if mode not in ("fl2va", "ref2va"):
                    self._send_json({"error": f"不支援的工作流模式: {mode}"}, status=400)
                    return
                comfy["workflow_mode"] = mode
                if mode == "ref2va":
                    comfy.setdefault("ref2va_unet_name", "minimax_h3_ref2va_pruned_int8_convrot.safetensors")
                (pdir / "project.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                self._send_json({"ok": True, "workflow_mode": mode})
                return

            if parsed.path == "/api/shot/update":
                pdir, meta = load_project(body["name"])
                shot_id = body["shot_id"]
                found = False
                for sh in meta.get("shots", []):
                    if sh["id"] == shot_id:
                        sh["continue_from_prev"] = bool(body.get("continue_from_prev", False))
                        found = True
                        break
                if not found:
                    raise ValueError(f"Shot not found: {shot_id}")
                (pdir / "project.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/generate":
                generate_shots(
                    body["name"],
                    shot_id=body.get("shot_id"),
                    generate_all=bool(body.get("all")),
                    randomize_seed=bool(body.get("randomize_seed")),
                )
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/upscale":
                out_path = upscale_shot(
                    body["name"],
                    body["shot_id"],
                    upscale_model=body.get("upscale_model"),
                )
                self._send_json({"ok": True, "output": str(out_path)})
                return

            if parsed.path == "/api/upscale_final":
                out_path = upscale_final_video(
                    body["name"],
                    upscale_model=body.get("upscale_model"),
                )
                self._send_json({"ok": True, "output": str(out_path)})
                return

            if parsed.path == "/api/concat":
                out_path = concat_shots(body["name"])
                self._send_json({"ok": True, "output": str(out_path)})
                return

            self.send_error(404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"error": str(exc)}, status=500)


def run_ui(host: str = "127.0.0.1", port: int = 8787) -> None:
    load_env_file()
    server = ThreadingHTTPServer((host, port), DramaUIHandler)
    print(f"[INFO] AI 短劇生成 UI 已啟動: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[INFO] Shutting down UI server...")
        server.server_close()
