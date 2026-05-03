"""API routes for uploads, streaming progress, and generated downloads."""
from __future__ import annotations

import asyncio
import json
import os
import traceback
import uuid
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from services.doc_generator import generator
from services.llm_engine import (
    parse_figure_prompts,
    step_1_basic_structure,
    step_2_embodiments,
    step_3_claims,
    step_4_abstract,
    step_5_visual_prompts,
    step_6_generate_figure,
)
from services.model_config import ModelConfig, resolve_model_config
from services.pdf_parser import parse_pdf


router = APIRouter()

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEMP_DIR = BACKEND_ROOT / "temp"
OUTPUT_DIR = BACKEND_ROOT / "output"
SAMPLES_DIR = BACKEND_ROOT / "samples"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
ALLOWED_SAMPLE_EXTS = {".docx", ".doc", ".pdf", ".txt"}

for directory in (TEMP_DIR, OUTPUT_DIR, SAMPLES_DIR):
    directory.mkdir(parents=True, exist_ok=True)

# task_id -> task state. This is intentionally in-memory for a local open-source tool.
tasks: dict[str, dict] = {}


class ConfigPayload(BaseModel):
    api_key: str


@router.post("/config")
async def set_config(_: ConfigPayload):
    """Compatibility endpoint. Upload now carries per-task model config."""
    return {
        "message": "配置端点仍可访问；当前版本会在上传任务时携带 API Key 和模型配置。",
        "deprecated": True,
    }


@router.post("/upload")
async def upload_pdf(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    spec_sample: Optional[UploadFile] = File(None),
    claims_sample: Optional[UploadFile] = File(None),
    abstract_sample: Optional[UploadFile] = File(None),
    provider_id: str = Form("dmxapi-cn"),
    api_key: str = Form(""),
    base_url: str = Form(""),
    text_model: str = Form(""),
    visual_model: str = Form(""),
    enable_figures: str = Form("false"),
    image_model: str = Form(""),
    image_mode: str = Form(""),
):
    """Upload a paper PDF, optional samples, and task-scoped model configuration."""
    try:
        model_config = resolve_model_config(
            provider_id=provider_id,
            api_key=api_key,
            base_url=base_url,
            text_model=text_model,
            visual_model=visual_model,
            enable_figures=enable_figures,
            image_model=image_model,
            image_mode=image_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if file is None:
        raise HTTPException(status_code=400, detail="请上传论文 PDF 文件。")

    _validate_upload_name(file, required_ext=".pdf", label="论文原文")

    task_id = str(uuid.uuid4())
    task_dir = OUTPUT_DIR / task_id
    task_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = TEMP_DIR / f"{task_id}.pdf"
    await _save_upload(file, pdf_path, label="论文原文")

    samples: dict[str, str] = {}
    for name, upload in [
        ("spec_sample", spec_sample),
        ("claims_sample", claims_sample),
        ("abstract_sample", abstract_sample),
    ]:
        if upload:
            _validate_sample_upload(upload)
            ext = Path(upload.filename or ".txt").suffix.lower() or ".txt"
            sample_path = SAMPLES_DIR / f"{task_id}_{name}{ext}"
            await _save_upload(upload, sample_path, label="范本文件")
            samples[name] = str(sample_path)

    tasks[task_id] = {
        "status": "queued",
        "step": "0",
        "step_label": "排队中",
        "content": "",
        "error": "",
        "warnings": [],
        "pdf_path": str(pdf_path),
        "task_dir": str(task_dir),
        "samples": samples,
        "model_config": model_config,
        "files": {},
        "figures": [],
        "stream_chunks": [],
    }

    background_tasks.add_task(process_patent_pipeline, task_id)
    return {
        "task_id": task_id,
        "figures_enabled": model_config.enable_figures,
        "provider": model_config.provider_id,
    }


@router.get("/status/{task_id}")
async def get_status(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    t = tasks[task_id]
    return {
        "task_id": task_id,
        "status": t["status"],
        "step": t["step"],
        "step_label": t["step_label"],
        "error": t["error"],
        "warnings": t.get("warnings", []),
        "files": t["files"],
        "figures": len(t.get("figures", [])),
        "figures_enabled": t["model_config"].enable_figures,
    }


@router.get("/stream/{task_id}")
async def stream_output(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    async def event_generator():
        last_index = 0
        heartbeat_interval = 10
        last_heartbeat = asyncio.get_event_loop().time()

        while True:
            t = tasks.get(task_id)
            if not t:
                break

            chunks = t["stream_chunks"]
            if last_index < len(chunks):
                for i in range(last_index, len(chunks)):
                    data = json.dumps(chunks[i], ensure_ascii=False)
                    yield f"data: {data}\n\n"
                last_index = len(chunks)
                last_heartbeat = asyncio.get_event_loop().time()

            if t["status"] in ("completed", "failed"):
                final = {
                    "type": "done",
                    "status": t["status"],
                    "files": t["files"],
                    "figures": len(t.get("figures", [])),
                    "figures_enabled": t["model_config"].enable_figures,
                    "warnings": t.get("warnings", []),
                    "error": t["error"],
                }
                yield f"data: {json.dumps(final, ensure_ascii=False)}\n\n"
                break

            now = asyncio.get_event_loop().time()
            if now - last_heartbeat >= heartbeat_interval:
                yield ": heartbeat\n\n"
                last_heartbeat = now

            await asyncio.sleep(0.3)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/download/{task_id}/bundle")
async def download_bundle(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    t = tasks[task_id]
    task_dir = Path(t["task_dir"])
    bundle_path = task_dir / "Paper2Patent-交付文件.zip"

    entries: list[tuple[str, Path]] = []
    filename_map = {
        "specification": "说明书.docx",
        "claims": "权利要求书.docx",
        "abstract": "说明书摘要.docx",
        "visual_prompts": "附图提示词.txt",
    }

    for key, stored_path in t["files"].items():
        path = Path(stored_path)
        if path.exists():
            entries.append((filename_map.get(key, path.name), path))

    for idx, stored_path in enumerate(t.get("figures", []), start=1):
        path = Path(stored_path)
        if path.exists():
            entries.append((f"图{idx}.png", path))

    if not entries:
        raise HTTPException(status_code=404, detail="暂无可打包下载的文件。")

    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, path in entries:
            zf.write(path, arcname)

    return FileResponse(
        path=str(bundle_path),
        filename="Paper2Patent-交付文件.zip",
        media_type="application/zip",
    )


@router.get("/download/{task_id}/{doc_type}")
async def download_doc(task_id: str, doc_type: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    t = tasks[task_id]
    file_path = t["files"].get(doc_type)
    if not file_path or not Path(file_path).exists():
        raise HTTPException(status_code=404, detail=f"文件 {doc_type} 尚未生成")

    filename_map = {
        "specification": ("说明书.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "claims": ("权利要求书.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "abstract": ("说明书摘要.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "visual_prompts": ("附图提示词.txt", "text/plain; charset=utf-8"),
    }
    filename, media_type = filename_map.get(doc_type, (f"{doc_type}.docx", "application/octet-stream"))
    return FileResponse(path=file_path, filename=filename, media_type=media_type)


@router.get("/image/{task_id}/{index}")
async def get_figure_image(task_id: str, index: int):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    figures = tasks[task_id].get("figures", [])
    if index < 0 or index >= len(figures):
        raise HTTPException(status_code=404, detail=f"附图 {index} 不存在")

    fig_path = Path(figures[index])
    if not fig_path.exists():
        raise HTTPException(status_code=404, detail="附图文件不存在")

    return FileResponse(path=str(fig_path), media_type="image/png", filename=f"图{index + 1}.png")


def _validate_upload_name(upload: UploadFile, *, required_ext: str, label: str) -> None:
    filename = upload.filename or ""
    if Path(filename).suffix.lower() != required_ext:
        raise HTTPException(status_code=400, detail=f"{label} 必须是 {required_ext} 文件。")


def _validate_sample_upload(upload: UploadFile) -> None:
    filename = upload.filename or ""
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SAMPLE_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"范本文件仅支持 {', '.join(sorted(ALLOWED_SAMPLE_EXTS))}。",
        )


async def _save_upload(upload: UploadFile, path: Path, *, label: str) -> None:
    data = await upload.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail=f"{label} 超过 {MAX_UPLOAD_MB}MB 限制。")
    if not data:
        raise HTTPException(status_code=400, detail=f"{label} 为空文件。")
    path.write_bytes(data)


def _push_chunk(task_id: str, chunk_type: str, **kwargs):
    if task_id in tasks:
        msg = {"type": chunk_type, **kwargs}
        tasks[task_id]["stream_chunks"].append(msg)


def _push_log(task_id: str, message: str):
    _push_chunk(task_id, "log", message=message)


def _push_warning(task_id: str, message: str):
    if task_id in tasks:
        tasks[task_id].setdefault("warnings", []).append(message)
    _push_chunk(task_id, "warning", message=message)
    _push_log(task_id, f"警告: {message}")


def _update_step(task_id: str, step: str, label: str):
    if task_id in tasks:
        tasks[task_id]["step"] = step
        tasks[task_id]["step_label"] = label
        _push_chunk(task_id, "step", step=step, label=label)
        _push_log(task_id, f">>> 进入步骤 {step}: {label}")


async def _collect_stream(task_id: str, gen, step_id: str):
    full_text = []
    async for chunk in gen:
        full_text.append(chunk)
        _push_chunk(task_id, "content", step=step_id, text=chunk)
    return "".join(full_text)


async def _read_sample(path: str) -> str:
    sample_path = Path(path)
    if sample_path.suffix.lower() in {".docx", ".doc"}:
        from docx import Document as DocxDocument

        doc = DocxDocument(path)
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    if sample_path.suffix.lower() == ".pdf":
        return await parse_pdf(path)

    for enc in ["utf-8", "gbk", "gb2312", "latin-1"]:
        try:
            return sample_path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return sample_path.read_text(encoding="utf-8", errors="ignore")


async def process_patent_pipeline(task_id: str):
    t = tasks[task_id]
    model_config: ModelConfig = t["model_config"]
    task_dir = Path(t["task_dir"])
    samples = t["samples"]

    try:
        t["status"] = "processing"
        _push_log(task_id, f"管道启动，模型来源: {model_config.provider_label}")
        _push_log(task_id, f"Base URL: {model_config.base_url}")

        _update_step(task_id, "0", "PDF 预处理")
        _push_log(task_id, f"开始解析 PDF: {t['pdf_path']}")
        pdf_text = await parse_pdf(t["pdf_path"])
        _push_chunk(task_id, "content", step="0", text=f"PDF 解析完成，共 {len(pdf_text)} 字符\n")
        _push_log(task_id, f"PDF 解析完成，提取 {len(pdf_text)} 字符")

        spec_sample_text = ""
        claims_sample_text = ""
        abstract_sample_text = ""

        if "spec_sample" in samples:
            spec_sample_text = await _read_sample(samples["spec_sample"])
            _push_log(task_id, f"已读取说明书范本: {len(spec_sample_text)} 字符")
        if "claims_sample" in samples:
            claims_sample_text = await _read_sample(samples["claims_sample"])
            _push_log(task_id, f"已读取权利要求书范本: {len(claims_sample_text)} 字符")
        if "abstract_sample" in samples:
            abstract_sample_text = await _read_sample(samples["abstract_sample"])
            _push_log(task_id, f"已读取说明书摘要范本: {len(abstract_sample_text)} 字符")

        spec_sample_text = spec_sample_text or "（无范本提供，请按照标准专利说明书格式撰写）"
        claims_sample_text = claims_sample_text or "（无范本提供，请按照标准权利要求书格式撰写）"
        abstract_sample_text = abstract_sample_text or "（无范本提供，请按照标准说明书摘要格式撰写）"

        _update_step(task_id, "1", "基础构建与术语锁定")
        _push_log(task_id, f"调用文本模型: {model_config.text_model}")
        doc_part_1 = await _collect_stream(
            task_id,
            step_1_basic_structure(pdf_text, spec_sample_text, model_config),
            "1",
        )
        _push_log(task_id, f"Step 1 完成，生成 {len(doc_part_1)} 字符")

        terms = doc_part_1[:500]

        _update_step(task_id, "2", "实施例深度撰写")
        _push_log(task_id, f"调用文本模型: {model_config.text_model}")
        doc_part_2 = await _collect_stream(
            task_id,
            step_2_embodiments(doc_part_1, terms, spec_sample_text, model_config),
            "2",
        )
        _push_log(task_id, f"Step 2 完成，生成 {len(doc_part_2)} 字符")

        full_spec = doc_part_1 + "\n\n具体实施方式\n\n" + doc_part_2

        spec_title = full_spec.split("\n")[0][:25] if full_spec else "发明专利说明书"
        spec_path = task_dir / "说明书.docx"
        generator.generate_specification(spec_title, full_spec, str(spec_path))
        t["files"]["specification"] = str(spec_path)
        _push_chunk(task_id, "file_ready", doc_type="specification")
        _push_log(task_id, f"说明书已保存: {spec_path}")

        _update_step(task_id, "3", "权利要求书生成")
        _push_log(task_id, f"调用文本模型: {model_config.text_model}")
        claims_text = await _collect_stream(
            task_id,
            step_3_claims(full_spec, claims_sample_text, model_config),
            "3",
        )
        _push_log(task_id, f"Step 3 完成，生成 {len(claims_text)} 字符")

        claims_path = task_dir / "权利要求书.docx"
        generator.generate_claims(claims_text, str(claims_path))
        t["files"]["claims"] = str(claims_path)
        _push_chunk(task_id, "file_ready", doc_type="claims")
        _push_log(task_id, f"权利要求书已保存: {claims_path}")

        _update_step(task_id, "4", "说明书摘要生成")
        _push_log(task_id, f"调用文本模型: {model_config.text_model}")
        abstract_text = await _collect_stream(
            task_id,
            step_4_abstract(full_spec, abstract_sample_text, model_config),
            "4",
        )
        _push_log(task_id, f"Step 4 完成，生成 {len(abstract_text)} 字符")

        abstract_path = task_dir / "说明书摘要.docx"
        generator.generate_abstract(abstract_text, str(abstract_path))
        t["files"]["abstract"] = str(abstract_path)
        _push_chunk(task_id, "file_ready", doc_type="abstract")
        _push_log(task_id, f"说明书摘要已保存: {abstract_path}")

        if model_config.enable_figures:
            await _run_optional_figure_pipeline(task_id, full_spec, model_config, task_dir)
        else:
            _push_log(task_id, "未启用附图生成，文书生成后直接完成。")

        t["status"] = "completed"
        t["step_label"] = "全部完成"
        _push_log(task_id, "管道执行完毕")

    except Exception as e:
        t["status"] = "failed"
        t["error"] = str(e)
        _push_chunk(task_id, "error", message=str(e))
        _push_log(task_id, f"管道异常: {str(e)}")
        traceback.print_exc()


async def _run_optional_figure_pipeline(
    task_id: str, full_spec: str, model_config: ModelConfig, task_dir: Path
) -> None:
    _update_step(task_id, "5", "附图提示词生成")
    _push_log(task_id, f"调用附图提示词模型: {model_config.visual_model}")
    visual_prompts = await _collect_stream(
        task_id,
        step_5_visual_prompts(full_spec, 5, model_config),
        "5",
    )
    _push_log(task_id, f"Step 5 完成，生成 {len(visual_prompts)} 字符")

    prompts_path = task_dir / "附图提示词.txt"
    prompts_path.write_text(visual_prompts, encoding="utf-8")
    tasks[task_id]["files"]["visual_prompts"] = str(prompts_path)
    _push_chunk(task_id, "file_ready", doc_type="visual_prompts")

    _update_step(task_id, "6", "附图生成")
    _push_log(task_id, f"调用图片模型: {model_config.image_model} ({model_config.image_mode})")

    figure_prompts = parse_figure_prompts(visual_prompts)
    _push_log(task_id, f"解析出 {len(figure_prompts)} 张附图提示词")
    if not figure_prompts:
        _push_warning(task_id, "未解析到附图提示词，已跳过附图生成。")
        return

    for i, fig_prompt in enumerate(figure_prompts):
        _push_log(task_id, f"正在生成图 {i + 1}/{len(figure_prompts)}...")
        _push_chunk(task_id, "content", step="6", text=f"\n正在生成 图{i + 1}/{len(figure_prompts)}...\n")

        img_data = await step_6_generate_figure(fig_prompt, i, model_config)

        if img_data:
            fig_path = task_dir / f"图{i + 1}.png"
            fig_path.write_bytes(img_data)
            tasks[task_id]["figures"].append(str(fig_path))
            _push_chunk(task_id, "figure_ready", index=i, total=len(figure_prompts))
            _push_log(task_id, f"图 {i + 1} 生成成功，保存至 {fig_path}")
        else:
            _push_warning(task_id, f"图 {i + 1} 生成失败，已跳过；文书文件仍可下载。")
            _push_chunk(task_id, "content", step="6", text=f"  ⚠ 图{i + 1} 生成失败，已跳过\n")

    _push_log(task_id, f"附图生成结束，共 {len(tasks[task_id]['figures'])} 张")
