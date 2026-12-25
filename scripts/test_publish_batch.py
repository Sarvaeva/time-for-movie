import copy
import io
import unittest
from unittest.mock import patch, Mock
import publish_batch as pub
from PIL import Image

class BatchTests(unittest.TestCase):
    def test_queue(self):
        q = pub.load_queue()
        self.assertEqual(len(q["posts"]), 10)
        self.assertEqual(sum(len(p["images"]) for p in q["posts"]), 30)

    def test_media(self):
        p = pub.load_queue()["posts"][0]
        out = io.BytesIO()
        Image.new("RGB",(640,360),"blue").save(out,"PNG")
        jpeg, size = pub.to_jpeg(out.getvalue())
        self.assertEqual(size,(640,360))
        refs, files = pub.media_payload(p,[jpeg]*3)
        self.assertEqual(len(refs),3)
        self.assertEqual(len(files),3)
        self.assertTrue(all(i["media"].startswith("attach://") for i in refs))
        self.assertIn("Источники",refs[0]["caption"])
        self.assertNotIn("caption",refs[1])

    def test_preflight_fail_before_send(self):
        q = pub.load_queue()
        with patch.object(pub, "fetch_image", side_effect=ValueError("bad image")), patch.object(pub,"api") as send:
            with self.assertRaises(SystemExit):
                pub.validate(q)
            send.assert_not_called()

    def test_rate_limit_retry(self):
        rejected = Mock(status_code=429, ok=False)
        rejected.json.return_value = {"ok": False, "error_code": 429, "parameters": {"retry_after": 5}}
        accepted = Mock(status_code=200, ok=True)
        accepted.json.return_value = {"ok": True, "result": {"message_id": 7}}
        with patch.dict(pub.os.environ, {"TELEGRAM_BOT_TOKEN":"test-only"}), patch("requests.post",side_effect=[rejected,accepted]) as send, patch.object(pub.time,"sleep") as wait:
            self.assertEqual(pub.api("sendMessage",data={}),{"message_id":7})
            self.assertEqual(send.call_count,2)
            wait.assert_called_once_with(7)

    def test_ambiguous_no_retry(self):
        import requests
        with patch.dict(pub.os.environ, {"TELEGRAM_BOT_TOKEN":"test-only"}), patch("requests.post",side_effect=requests.Timeout()) as send:
            with self.assertRaises(RuntimeError):
                pub.api("sendMessage",data={})
            send.assert_called_once()

    def test_link(self):
        self.assertIsNone(pub.link({"message_id":7,"chat":{"id":-1001234567890}}))

if __name__ == "__main__":
    unittest.main()
