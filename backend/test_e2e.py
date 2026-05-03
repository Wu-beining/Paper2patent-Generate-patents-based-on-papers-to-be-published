"""Manual end-to-end smoke test for a running backend server."""
from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path

import requests


def parse_args():
    parser = argparse.ArgumentParser(description="Upload a PDF and watch Paper2Patent SSE output.")
    parser.add_argument("--api-base", default="http://localhost:8000/api", help="Backend API base URL.")
    parser.add_argument("--paper", required=True, help="Path to the source paper PDF.")
    parser.add_argument("--spec-sample", help="Optional specification sample file.")
    parser.add_argument("--claims-sample", help="Optional claims sample file.")
    parser.add_argument("--abstract-sample", help="Optional abstract sample file.")
    parser.add_argument("--provider", default="dmxapi-cn", help="Provider id: dmxapi-cn, dmxapi-com, openrouter, openai, custom.")
    parser.add_argument("--api-key", default=os.getenv("DMXAPI_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("OPENROUTER_API_KEY") or "")
    parser.add_argument("--base-url", default="", help="Required for custom providers; optional override for presets.")
    parser.add_argument("--text-model", default="", help="Text model id. Defaults to the selected provider preset.")
    parser.add_argument("--visual-model", default="", help="Figure prompt model id.")
    parser.add_argument("--enable-figures", action="store_true", help="Also generate figure prompts and images.")
    parser.add_argument("--image-model", default="", help="Image model id.")
    parser.add_argument("--image-mode", default="", choices=["", "images_generations", "chat_completions"], help="Image API mode.")
    return parser.parse_args()


def add_file(files, stack: ExitStack, field: str, path_value: str | None, content_type: str):
    if not path_value:
        return
    path = Path(path_value)
    if not path.exists():
        raise FileNotFoundError(path)
    files[field] = (path.name, stack.enter_context(path.open("rb")), content_type)


def main():
    args = parse_args()
    if not args.api_key:
        print("缺少 API Key。请传入 --api-key，或设置 DMXAPI_API_KEY / OPENAI_API_KEY / OPENROUTER_API_KEY。")
        return 1

    form = {
        "provider_id": args.provider,
        "api_key": args.api_key,
        "base_url": args.base_url,
        "text_model": args.text_model,
        "visual_model": args.visual_model,
        "enable_figures": str(args.enable_figures).lower(),
        "image_model": args.image_model,
        "image_mode": args.image_mode,
    }

    with ExitStack() as stack:
        files = {}
        add_file(files, stack, "file", args.paper, "application/pdf")
        add_file(files, stack, "spec_sample", args.spec_sample, "application/octet-stream")
        add_file(files, stack, "claims_sample", args.claims_sample, "application/octet-stream")
        add_file(files, stack, "abstract_sample", args.abstract_sample, "application/octet-stream")

        print("[1/2] 上传文件并创建任务...")
        response = requests.post(f"{args.api_base}/upload", data=form, files=files, timeout=120)
        if not response.ok:
            print(f"上传失败: {response.status_code} {response.text}")
            return 1

    task_id = response.json()["task_id"]
    print(f"任务 ID: {task_id}")
    print("[2/2] 监听 SSE 输出...")
    print("=" * 72)

    try:
        with requests.get(f"{args.api_base}/stream/{task_id}", stream=True, timeout=1800) as stream:
            stream.raise_for_status()
            for line in stream.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                try:
                    msg = json.loads(line[6:])
                except json.JSONDecodeError:
                    continue

                if msg["type"] == "step":
                    print(f"\n\n>>> 进入步骤 {msg['step']}: {msg['label']}")
                    print("-" * 72)
                elif msg["type"] == "content":
                    sys.stdout.write(msg["text"])
                    sys.stdout.flush()
                elif msg["type"] == "file_ready":
                    print(f"\n[文件就绪: {msg['doc_type']}]")
                elif msg["type"] == "figure_ready":
                    print(f"\n[附图就绪: 图{msg['index'] + 1}/{msg['total']}]")
                elif msg["type"] == "warning":
                    print(f"\n[警告] {msg['message']}")
                elif msg["type"] == "log":
                    print(f"\n[LOG] {msg['message']}")
                elif msg["type"] == "error":
                    print(f"\n[错误] {msg['message']}")
                elif msg["type"] == "done":
                    print(f"\n\n完成，状态: {msg['status']}")
                    print(f"文件: {list((msg.get('files') or {}).keys())}")
                    print(f"附图: {msg.get('figures', 0)} 张")
                    if msg.get("warnings"):
                        print(f"警告: {msg['warnings']}")
                    if msg.get("error"):
                        print(f"错误: {msg['error']}")
                    break
    except KeyboardInterrupt:
        print("\n用户中断")
    except Exception as exc:
        print(f"\n连接错误: {exc}")
        return 1

    print("\n测试完毕。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
