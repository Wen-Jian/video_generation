# AI 短劇生成專案 (MiniMax H3)

參考 `testmmxh3.py` 的 ComfyUI MiniMax H3 生圖/生影流程所建置的 AI 短劇生成專案。

## 功能特色

- **腳本企劃管理**：每個專案獨立管理 `script.md` 與 `project.json`。
- **自動腳本分析**：自動從腳本解析出：
  - **角色參考 (`refs/characters/`)**：角色清單、建議視覺提示詞、參考圖路徑。
  - **場景參考 (`refs/scenes/`)**：場景清單、建議視覺提示詞、參考圖路徑。
  - **分鏡表 (`shots`)**：每個鏡頭的提示詞、對應參考圖、長度、seed、輸出路徑。
  - 預設使用內建離線規則解析器；若設定 `LLM_API_KEY`，可加 `--llm` 使用 OpenAI 相容模型分析。
- **參考圖上傳清單**：自動產生 `REFERENCES_TODO.md`，方便你對照上傳實際參考圖片。
- **批次生影與串接**：重構自 `testmmxh3.py` 的 `comfy_client.py`，支援單鏡/全鏡生成及 `ffmpeg` 影片合併。

## 快速開始

在 `/home/wen/Desktop/programming/video-generation` 目錄下執行：

```bash
# 1. 建立專案（會產生範例腳本 script.md）
python3 -m ai_short_drama.cli init demo_drama

# 2. 分析腳本，自動產生角色參考、場景參考、分鏡與 REFERENCES_TODO.md
python3 -m ai_short_drama.cli analyze demo_drama
# 若要使用 LLM 分析（需設定 LLM_API_KEY，可選 LLM_BASE_URL / LLM_MODEL）：
# python3 -m ai_short_drama.cli analyze demo_drama --llm

# 3. 查看目前參考圖上傳與分鏡進度
python3 -m ai_short_drama.cli status demo_drama

# 4. 將實際參考圖片上傳至：
#    ai_short_drama/projects/demo_drama/refs/characters/*.png
#    ai_short_drama/projects/demo_drama/refs/scenes/*.png

# 5. 預覽生成計畫（不呼叫 ComfyUI）
python3 -m ai_short_drama.cli generate demo_drama --all --dry-run

# 6. 正式呼叫 MiniMax H3 生成影片
python3 -m ai_short_drama.cli generate demo_drama --shot SH001
python3 -m ai_short_drama.cli generate demo_drama --all

# 7. 將已生成的分鏡影片串接成完整短劇
python3 -m ai_short_drama.cli concat demo_drama
```

## 目錄結構

```text
ai_short_drama/
├── __init__.py
├── cli.py              # 命令列入口
├── comfy_client.py     # MiniMax H3 ComfyUI API（自 testmmxh3.py 重構）
├── config.py           # 預設設定（base_url、blueprint、模型名稱等）
├── project_manager.py  # 專案建立、參考圖清單、批次生成、ffmpeg 串接
├── script_analyzer.py  # 腳本分析器（離線規則解析 + 可選 LLM 模式）
└── projects/           # 各短劇專案資料夾
    └── <project_name>/
        ├── script.md
        ├── project.json
        ├── REFERENCES_TODO.md
        ├── refs/
        │   ├── characters/
        │   ├── scenes/
        │   └── shots/
        └── outputs/
            ├── shots/
            └── final/
```
