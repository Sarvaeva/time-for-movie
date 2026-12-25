import copy
import io
import unittest
from unittest.mock import patch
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

    def test_link(self):
        self.assertEqual(pub.link({"message_id":7,"chat":{"id":-1001234567890}}),"https://t.me/c/1234567890/7")

if __name__ == "__main__":
    unittest.main()
