"""LLM and image generation helpers for OpenAI-compatible providers."""
from __future__ import annotations

import base64
import os
import re
from typing import AsyncGenerator, Dict, List, Optional

from openai import AsyncOpenAI

from services.model_config import ModelConfig, resolve_model_config


SITE_URL = os.getenv("SITE_URL", "http://localhost:3000")
SITE_NAME = os.getenv("SITE_NAME", "Paper2Patent")

# Backward-compatible defaults for scripts that import these names.
MODEL_GEMINI_PRO = "google/gemini-3-pro-preview"
MODEL_GPT = "openai/gpt-5.2"
MODEL_IMAGE_GEN = "google/gemini-3-pro-image-preview"

OUTPUT_CONSTRAINT = """

【重要输出要求】
1. 请直接输出最终成果正文，不要输出你的思考过程、分析步骤或任何解释性说明。
2. 不要使用 Markdown 格式标记（如 **加粗**、# 标题、- 列表符号、```代码块```），请用纯文本输出。
3. 章节标题请直接写文字，不要加任何标记符号。
4. 输出内容应可直接粘贴到 Word 文档中使用。"""


def _default_config(api_key: Optional[str] = None) -> ModelConfig:
    return resolve_model_config(
        provider_id=os.getenv("MODEL_PROVIDER", "dmxapi-cn"),
        api_key=api_key,
        base_url=os.getenv("MODEL_BASE_URL", ""),
        text_model=os.getenv("TEXT_MODEL", ""),
        visual_model=os.getenv("VISUAL_MODEL", ""),
        enable_figures=os.getenv("ENABLE_FIGURES", "false"),
        image_model=os.getenv("IMAGE_MODEL", ""),
        image_mode=os.getenv("IMAGE_MODE", ""),
    )


def get_client(config: Optional[ModelConfig] = None, api_key: Optional[str] = None) -> AsyncOpenAI:
    """Create an OpenAI-compatible client for a task-scoped provider config."""
    cfg = config or _default_config(api_key)
    return AsyncOpenAI(
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        default_headers={
            "HTTP-Referer": SITE_URL,
            "X-Title": SITE_NAME,
        },
    )


async def stream_completion(
    model: str,
    messages: List[Dict],
    config: Optional[ModelConfig] = None,
    api_key: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """Stream a chat completion and yield text chunks."""
    client = get_client(config, api_key)
    stream = await client.chat.completions.create(
        model=model,
        messages=messages,
        stream=True,
    )
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


async def collect_completion(
    model: str,
    messages: List[Dict],
    config: Optional[ModelConfig] = None,
    api_key: Optional[str] = None,
) -> str:
    result = []
    async for chunk in stream_completion(model, messages, config, api_key):
        result.append(chunk)
    return "".join(result)


async def step_1_basic_structure(
    paper_md: str, patent_sample: str, config: ModelConfig
) -> AsyncGenerator[str, None]:
    prompt = f"""我希望你完成以下任务：
1.详细阅读理解这篇文章
2.我会给你个发明专利说明书的范本，请你仔细阅读模仿他的语言风格、段落安排，为我撰写我们论文的发明专利名称（25个字以内）、说明书技术领域、背景技术、发明内容、有益效果部分、说明书附图说明（尽量是可以用框线图展示的流程）（不需要撰写具体实施例）。所有公式都要讲清楚里面包含的字母，不能有解释不清或者凭空出现的未知量。

请从"发明名称"开始输出，不要输出任何前言、分析或思考过程。

【论文内容】
{paper_md}

【范本】
{patent_sample}{OUTPUT_CONSTRAINT}"""
    messages = [{"role": "user", "content": prompt}]
    async for chunk in stream_completion(config.text_model, messages, config):
        yield chunk


async def step_2_embodiments(
    doc_part_1: str, terms: str, sample: str, config: ModelConfig
) -> AsyncGenerator[str, None]:
    prompt = f"""请根据说明书范本和"说明书前半部分"帮我思考编写我们"说明书前半部分"专利详细的具体实施例。

请直接输出"具体实施方式"正文内容，不要输出任何前言、分析或思考过程。

【说明书前半部分】
{doc_part_1}

【术语表】
{terms}

【范本】
{sample}{OUTPUT_CONSTRAINT}"""
    messages = [{"role": "user", "content": prompt}]
    async for chunk in stream_completion(config.text_model, messages, config):
        yield chunk


async def step_3_claims(
    spec_full: str, claims_sample: str, config: ModelConfig
) -> AsyncGenerator[str, None]:
    prompt = f"""请根据我给你的权利要求书范本帮我编写我们"说明书"专利的权利要求书。

请直接从"1."开始输出权利要求条目，不要输出任何前言、标题、分析或思考过程。

【说明书】
{spec_full}

【权利要求书范本】
{claims_sample}{OUTPUT_CONSTRAINT}"""
    messages = [{"role": "user", "content": prompt}]
    async for chunk in stream_completion(config.text_model, messages, config):
        yield chunk


async def step_4_abstract(
    spec_full: str, abstract_sample: str, config: ModelConfig
) -> AsyncGenerator[str, None]:
    prompt = f"""请根据我给你的说明书摘要范本帮我编写我们"说明书"专利的说明书摘要。

请直接输出摘要正文（一段话，300字以内），不要输出任何前言、标题、分析或思考过程。

【说明书】
{spec_full}

【说明书摘要范本】
{abstract_sample}{OUTPUT_CONSTRAINT}"""
    messages = [{"role": "user", "content": prompt}]
    async for chunk in stream_completion(config.text_model, messages, config):
        yield chunk


async def step_5_visual_prompts(
    spec_full: str, num_figures: int, config: ModelConfig
) -> AsyncGenerator[str, None]:
    prompt = f"""现在我需要你仔细阅读理解我的专利，并帮我生成绘制专利 {num_figures} 张附图的提示词，都需要中文图片，简洁高级的黑白流程图即可，4K 高清，16：9。帮我详细生成 {num_figures} 幅图的绘图提示词。

请直接输出每幅图的提示词，格式为"图1：xxx"，不要输出任何前言或分析。

【说明书】
{spec_full}{OUTPUT_CONSTRAINT}"""
    messages = [{"role": "user", "content": prompt}]
    async for chunk in stream_completion(config.visual_model, messages, config):
        yield chunk


def parse_figure_prompts(prompts_text: str) -> List[str]:
    """Parse figure prompts from text shaped like 图1：xxx."""
    pattern = r"图\s*\d+\s*[：:]"
    splits = re.split(pattern, prompts_text)
    prompts = [s.strip() for s in splits if s.strip()]
    return prompts


def _decode_image_payload(value: str) -> Optional[bytes]:
    if not value:
        return None
    data_url_match = re.search(r"base64,([A-Za-z0-9+/=\s]+)", value, re.DOTALL)
    raw_b64 = data_url_match.group(1) if data_url_match else value
    raw_b64 = raw_b64.replace("\n", "").replace("\r", "").replace(" ", "")
    if len(raw_b64) < 100:
        return None
    try:
        return base64.b64decode(raw_b64)
    except Exception:
        return None


def extract_image_from_chat_message(msg_data: dict) -> Optional[bytes]:
    images = msg_data.get("images", [])
    for img_item in images:
        if isinstance(img_item, dict):
            image_url = img_item.get("image_url", "")
            if isinstance(image_url, dict):
                image_url = image_url.get("url", "")
            data = _decode_image_payload(str(image_url))
            if data:
                return data
        elif isinstance(img_item, str):
            data = _decode_image_payload(img_item)
            if data:
                return data

    content = msg_data.get("content", "")
    if isinstance(content, str):
        return _decode_image_payload(content)

    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "image_url":
                    image_url = part.get("image_url", "")
                    if isinstance(image_url, dict):
                        image_url = image_url.get("url", "")
                    data = _decode_image_payload(str(image_url))
                    if data:
                        return data
                if part.get("type") in {"output_image", "image"}:
                    data = _decode_image_payload(str(part.get("b64_json", "") or part.get("data", "")))
                    if data:
                        return data
    return None


async def generate_figure_via_chat(
    prompt: str, figure_index: int, config: ModelConfig
) -> Optional[bytes]:
    client = get_client(config)
    full_prompt = f"""请根据以下描述生成一张专利附图。
要求：黑白流程图风格，简洁高级，中文标注，4K高清，16:9比例。

图{figure_index + 1}的内容描述：
{prompt}"""

    response = await client.chat.completions.create(
        model=config.image_model,
        messages=[{"role": "user", "content": full_prompt}],
        extra_body={"modalities": ["image", "text"]},
    )
    raw = response.model_dump()
    msg_data = raw.get("choices", [{}])[0].get("message", {})
    return extract_image_from_chat_message(msg_data)


async def generate_figure_via_images_api(
    prompt: str, figure_index: int, config: ModelConfig
) -> Optional[bytes]:
    client = get_client(config)
    full_prompt = f"""黑白专利附图，中文标注，简洁高级的流程图风格，16:9。

图{figure_index + 1}的内容描述：
{prompt}"""

    response = await client.images.generate(
        model=config.image_model,
        prompt=full_prompt,
        size="1792x1024",
        response_format="b64_json",
    )
    raw = response.model_dump()
    data = raw.get("data", [])
    for item in data:
        img_data = _decode_image_payload(str(item.get("b64_json", "")))
        if img_data:
            return img_data
        img_data = _decode_image_payload(str(item.get("url", "")))
        if img_data:
            return img_data
    return None


async def step_6_generate_figure(
    prompt: str, figure_index: int, config: ModelConfig
) -> Optional[bytes]:
    """Generate one patent figure. Returning None lets the pipeline continue."""
    try:
        if config.image_mode == "chat_completions":
            return await generate_figure_via_chat(prompt, figure_index, config)
        return await generate_figure_via_images_api(prompt, figure_index, config)
    except Exception as e:
        print(f"[Image Gen] 图{figure_index + 1} 生成失败: {e}")
        return None
