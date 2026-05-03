import sys
import unittest
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from fastapi import HTTPException

    from api import routes
except ModuleNotFoundError as exc:
    HTTPException = None
    routes = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None
from services.model_config import resolve_model_config


async def fake_stream():
    for chunk in ("甲", "乙"):
        yield chunk


@unittest.skipIf(routes is None, f"FastAPI dependencies are not installed: {IMPORT_ERROR}")
class RouteUnitTests(unittest.IsolatedAsyncioTestCase):
    def test_upload_filename_validation(self):
        with self.assertRaises(HTTPException) as ctx:
            routes._validate_upload_name(SimpleNamespace(filename="paper.txt"), required_ext=".pdf", label="论文原文")

        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn(".pdf", ctx.exception.detail)

    def test_sample_extension_validation(self):
        with self.assertRaises(HTTPException) as ctx:
            routes._validate_sample_upload(SimpleNamespace(filename="sample.exe"))

        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn(".docx", ctx.exception.detail)

    async def test_collect_stream_pushes_content_chunks(self):
        task_id = str(uuid.uuid4())
        routes.tasks[task_id] = {"stream_chunks": []}
        try:
            text = await routes._collect_stream(task_id, fake_stream(), "1")

            self.assertEqual(text, "甲乙")
            self.assertEqual(
                routes.tasks[task_id]["stream_chunks"],
                [
                    {"type": "content", "step": "1", "text": "甲"},
                    {"type": "content", "step": "1", "text": "乙"},
                ],
            )
        finally:
            routes.tasks.pop(task_id, None)

    async def test_bundle_download_includes_existing_outputs_only(self):
        task_id = str(uuid.uuid4())
        task_dir = routes.OUTPUT_DIR / task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        spec_path = task_dir / "说明书.docx"
        claims_path = task_dir / "权利要求书.docx"
        figure_path = task_dir / "图1.png"
        spec_path.write_bytes(b"spec")
        claims_path.write_bytes(b"claims")
        figure_path.write_bytes(b"png")

        routes.tasks[task_id] = {
            "task_dir": str(task_dir),
            "files": {
                "specification": str(spec_path),
                "claims": str(claims_path),
                "missing": str(task_dir / "missing.docx"),
            },
            "figures": [str(figure_path)],
            "model_config": resolve_model_config(provider_id="dmxapi-cn", api_key="test-key"),
        }

        try:
            response = await routes.download_bundle(task_id)
            bundle_path = Path(response.path)

            self.assertTrue(bundle_path.exists())
            with zipfile.ZipFile(bundle_path) as zf:
                self.assertEqual(set(zf.namelist()), {"说明书.docx", "权利要求书.docx", "图1.png"})
        finally:
            routes.tasks.pop(task_id, None)
            for path in (spec_path, claims_path, figure_path, task_dir / "Paper2Patent-交付文件.zip"):
                if path.exists():
                    path.unlink()
            if task_dir.exists():
                task_dir.rmdir()


if __name__ == "__main__":
    unittest.main()
