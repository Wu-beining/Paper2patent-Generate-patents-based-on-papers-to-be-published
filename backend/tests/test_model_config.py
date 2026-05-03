import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.model_config import resolve_model_config


class ModelConfigTests(unittest.TestCase):
    def test_dmxapi_cn_defaults(self):
        cfg = resolve_model_config(provider_id="dmxapi-cn", api_key="test-key")

        self.assertEqual(cfg.provider_id, "dmxapi-cn")
        self.assertEqual(cfg.base_url, "https://www.dmxapi.cn/v1")
        self.assertEqual(cfg.text_model, "gpt-4o-mini")
        self.assertEqual(cfg.visual_model, "gpt-4o-mini")
        self.assertFalse(cfg.enable_figures)
        self.assertEqual(cfg.image_mode, "images_generations")

    def test_openrouter_uses_chat_image_mode(self):
        cfg = resolve_model_config(provider_id="openrouter", api_key="test-key", enable_figures="true")

        self.assertEqual(cfg.base_url, "https://openrouter.ai/api/v1")
        self.assertEqual(cfg.image_mode, "chat_completions")
        self.assertTrue(cfg.enable_figures)

    def test_custom_requires_base_url_and_model(self):
        with self.assertRaises(ValueError):
            resolve_model_config(provider_id="custom", api_key="test-key", text_model="gpt-4o-mini")

        cfg = resolve_model_config(
            provider_id="custom",
            api_key="test-key",
            base_url="http://localhost:1234/v1/",
            text_model="local-model",
        )
        self.assertEqual(cfg.base_url, "http://localhost:1234/v1")
        self.assertEqual(cfg.text_model, "local-model")

    def test_missing_api_key_is_clear(self):
        with self.assertRaisesRegex(ValueError, "API Key"):
            resolve_model_config(provider_id="dmxapi-cn", api_key="")


if __name__ == "__main__":
    unittest.main()
