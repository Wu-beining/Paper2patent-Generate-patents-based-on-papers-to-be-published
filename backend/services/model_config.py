"""Model provider presets and per-task model configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal


ImageMode = Literal["images_generations", "chat_completions"]


@dataclass(frozen=True)
class ProviderPreset:
    id: str
    label: str
    base_url: str
    default_text_model: str
    default_visual_model: str
    default_image_model: str
    default_image_mode: ImageMode


@dataclass(frozen=True)
class ModelConfig:
    provider_id: str
    provider_label: str
    api_key: str
    base_url: str
    text_model: str
    visual_model: str
    enable_figures: bool
    image_model: str
    image_mode: ImageMode


PROVIDER_PRESETS: dict[str, ProviderPreset] = {
    "dmxapi-cn": ProviderPreset(
        id="dmxapi-cn",
        label="DMXAPI 国内线路",
        base_url="https://www.dmxapi.cn/v1",
        default_text_model="gpt-4o-mini",
        default_visual_model="gpt-4o-mini",
        default_image_model="gpt-image-1",
        default_image_mode="images_generations",
    ),
    "dmxapi-com": ProviderPreset(
        id="dmxapi-com",
        label="DMXAPI 国际线路",
        base_url="https://www.dmxapi.com/v1",
        default_text_model="gpt-4o-mini",
        default_visual_model="gpt-4o-mini",
        default_image_model="gpt-image-1",
        default_image_mode="images_generations",
    ),
    "openrouter": ProviderPreset(
        id="openrouter",
        label="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        default_text_model="google/gemini-3-pro-preview",
        default_visual_model="openai/gpt-5.2",
        default_image_model="google/gemini-3-pro-image-preview",
        default_image_mode="chat_completions",
    ),
    "openai": ProviderPreset(
        id="openai",
        label="OpenAI 官方",
        base_url="https://api.openai.com/v1",
        default_text_model="gpt-4o-mini",
        default_visual_model="gpt-4o-mini",
        default_image_model="gpt-image-1",
        default_image_mode="images_generations",
    ),
}


def parse_bool(value: str | bool | None, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return value.strip().lower() in {"1", "true", "yes", "on", "y"}


def normalize_base_url(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    if not normalized:
        raise ValueError("Base URL 不能为空。")
    if not normalized.startswith(("http://", "https://")):
        raise ValueError("Base URL 必须以 http:// 或 https:// 开头。")
    return normalized


def get_provider_preset(provider_id: str) -> ProviderPreset | None:
    return PROVIDER_PRESETS.get(provider_id)


def resolve_model_config(
    *,
    provider_id: str | None,
    api_key: str | None,
    base_url: str | None = None,
    text_model: str | None = None,
    visual_model: str | None = None,
    enable_figures: str | bool | None = None,
    image_model: str | None = None,
    image_mode: str | None = None,
) -> ModelConfig:
    provider = (provider_id or "dmxapi-cn").strip()
    preset = get_provider_preset(provider)

    if provider == "custom":
        provider_label = "自定义 OpenAI 兼容源"
        resolved_base_url = normalize_base_url(base_url or "")
        default_text_model = ""
        default_visual_model = ""
        default_image_model = ""
        default_image_mode: ImageMode = "images_generations"
    elif preset:
        provider_label = preset.label
        resolved_base_url = normalize_base_url(base_url or preset.base_url)
        default_text_model = preset.default_text_model
        default_visual_model = preset.default_visual_model
        default_image_model = preset.default_image_model
        default_image_mode = preset.default_image_mode
    else:
        raise ValueError(f"不支持的模型来源：{provider}")

    key = (api_key or os.getenv("OPENAI_API_KEY") or os.getenv("DMXAPI_API_KEY") or os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not key:
        raise ValueError("API Key 未配置。请在页面中输入您的模型服务 API Key。")

    resolved_text_model = (text_model or default_text_model).strip()
    if not resolved_text_model:
        raise ValueError("文本模型不能为空。")

    resolved_visual_model = (visual_model or resolved_text_model or default_visual_model).strip()
    figures_enabled = parse_bool(enable_figures, default=False)
    resolved_image_model = (image_model or default_image_model).strip()

    mode = (image_mode or default_image_mode).strip()
    if mode not in {"images_generations", "chat_completions"}:
        raise ValueError("图片接口模式必须是 images_generations 或 chat_completions。")
    resolved_image_mode = mode  # type: ignore[assignment]

    if figures_enabled and not resolved_image_model:
        raise ValueError("启用附图生成时，图片模型不能为空。")

    return ModelConfig(
        provider_id=provider,
        provider_label=provider_label,
        api_key=key,
        base_url=resolved_base_url,
        text_model=resolved_text_model,
        visual_model=resolved_visual_model,
        enable_figures=figures_enabled,
        image_model=resolved_image_model,
        image_mode=resolved_image_mode,
    )
