import unittest

from phonedive.deepseek import DeepSeekReview


class StandaloneReview(unittest.IsolatedAsyncioTestCase):
    async def test_reject_foreign_state_and_cross_provider(self):
        model = DeepSeekReview("test", lambda *args, **fields: None)
        url = "https://api.openai.com/v1/responses"
        payload = {"model": "deepseek-flash", "input": "screen"}
        async with model:
            self.assertEqual(model.endpoint, "https://api.deepseek.com/responses")
            self.assertIs(model.prepare(url, payload)["store"], False)
            for patch in [
                {"model": "gpt-6.1-terra"},
                {"previous_response_id": "other"},
                {"tools": [{}]},
            ]:
                with self.assertRaises(ValueError):
                    model.prepare(url, {**payload, **patch})
            with self.assertRaises(ValueError):
                model.prepare("https://example.org", payload)
            with self.assertRaises(ValueError):
                model.stream("GET", url, json=payload, timeout=5)
        self.assertTrue(model.client.is_closed)
