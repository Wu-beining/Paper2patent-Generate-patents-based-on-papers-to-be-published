"""Manual image-generation probe for OpenAI-compatible providers."""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from services.llm_engine import step_6_generate_figure
from services.model_config import resolve_model_config


def parse_args():
    parser = argparse.ArgumentParser(description="Generate one sample image and save it locally.")
    parser.add_argument("--provider", default=os.getenv("MODEL_PROVIDER", "dmxapi-cn"))
    parser.add_argument("--api-key", default=os.getenv("DMXAPI_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("OPENROUTER_API_KEY") or "")
    parser.add_argument("--base-url", default=os.getenv("MODEL_BASE_URL", ""))
    parser.add_argument("--text-model", default=os.getenv("TEXT_MODEL", "gpt-4o-mini"))
    parser.add_argument("--visual-model", default=os.getenv("VISUAL_MODEL", "gpt-4o-mini"))
    parser.add_argument("--image-model", default=os.getenv("IMAGE_MODEL", "gpt-image-1"))
    parser.add_argument("--image-mode", default=os.getenv("IMAGE_MODE", "images_generations"), choices=["images_generations", "chat_completions"])
    parser.add_argument("--output", default="output/test-image.png")
    return parser.parse_args()


async def main():
    args = parse_args()
    config = resolve_model_config(
        provider_id=args.provider,
        api_key=args.api_key,
        base_url=args.base_url,
        text_model=args.text_model,
        visual_model=args.visual_model,
        enable_figures=True,
        image_model=args.image_model,
        image_mode=args.image_mode,
    )

    data = await step_6_generate_figure(
        "输入模块、处理模块、输出模块依次连接，使用黑白流程图和中文标签。",
        0,
        config,
    )
    if not data:
        print("未获取到图片数据。请检查图片模型和 image_mode 是否匹配。")
        return 1

    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    print(f"图片已保存: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
