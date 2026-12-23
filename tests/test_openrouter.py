import json
import unittest
from unittest.mock import patch

import openrouter as router


def reply(intent, finish="stop"):
    return {
        "choices": [
            {"finish_reason": finish, "message": {"content": json.dumps({"intent": intent})}}
        ]
    }


class OpenRouterTests(unittest.TestCase):
    def test_invalid_decisions(self):
        for data in [
            reply("other"),
            reply("type"),
            reply("vscode", "length"),
            reply("confirm action"),
            {},
        ]:
            with self.assertRaises(router.RoutingError):
                router.decode(data)

    def test_text_only(self):
        with patch("openrouter.http.client.HTTPSConnection") as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(reply("zoom_in")).encode()
            self.assertEqual(router.decide("sk-or-test", "make this bigger"), ("zoom in", None))
            self.assertEqual(connect.call_args.args[0], "openrouter.ai")
            method, path, raw, headers = conn.request.call_args.args
            self.assertEqual((method, path), ("POST", "/api/v1/chat/completions"))
            self.assertNotIn("sk-or-test", raw)
            data = json.loads(raw)
            self.assertEqual(data["model"], "openrouter/free")
            self.assertEqual(data["messages"][-1], {"role": "user", "content": "make this bigger"})
            self.assertEqual(headers["Authorization"], "Bearer sk-or-test")

    def test_wrong_key(self):
        with patch("openrouter.http.client.HTTPSConnection") as connect:
            with self.assertRaises(router.RoutingError):
                router.decide("different-provider-key", "zoom in")
            connect.assert_not_called()

    def test_provider_errors(self):
        with patch("openrouter.http.client.HTTPSConnection") as connect:
            for status in (401, 403, 429, 500):
                connect.return_value.getresponse.return_value.status = status
                with self.assertRaises(router.RoutingError):
                    router.decide("sk-or-test", "test")


if __name__ == "__main__":
    unittest.main()
