# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from xiaovmao_publish import check_batch, convert_to_short, flatten_delivery


class XiaovmaoPublishTests(unittest.TestCase):
    def _make_batch(self, root: Path, name: str = "261125-斯拉普") -> Path:
        batch = root / name
        (batch / "03-成片").mkdir(parents=True)
        (batch / "工程").mkdir(parents=True)
        return batch

    def test_valid_silapu_check_and_in_place_short_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = self._make_batch(Path(tmp))
            d03 = batch / "03-成片"
            (d03 / "261125-001-情侣泡温泉选私汤小院.mp4").write_bytes(b"mp4-1")
            (d03 / "261125-001-情侣泡温泉选私汤小院.txt").write_text(
                "261125-001 两个人在斯拉普泡温泉，平时常去鲅鱼圈泡汤的情侣来这也挺自在。\n\n"
                "#斯拉普温泉 #情侣泡温泉 #私汤温泉 #温泉小院 #鲅鱼圈私汤\n",
                encoding="utf-8",
            )
            (d03 / "261125-002-斯拉普小院慢住两天一晚.mp4").write_bytes(b"mp4-2")
            (d03 / "261125-002-斯拉普小院慢住两天一晚.txt").write_text(
                "261125-002 周末想放慢节奏，来斯拉普住一晚，习惯在鲅鱼圈找去处的可以顺路体验。\n\n"
                "#斯拉普温泉 #温泉小院 #两天一晚 #私汤小住 #鲅鱼圈温泉小院\n",
                encoding="utf-8",
            )

            res = check_batch(batch)
            self.assertEqual(res["brand"], "斯拉普")
            self.assertEqual(res["errors"], [])

            count, manifest = convert_to_short(batch)
            self.assertEqual(count, 2)
            self.assertFalse((batch / "04-发布").exists())
            self.assertTrue((d03 / "25001-情侣泡温泉选私汤小院.mp4").is_file())
            txt1 = (d03 / "25001-情侣泡温泉选私汤小院.txt").read_text(encoding="utf-8")
            self.assertTrue(txt1.startswith("25001 "))
            self.assertEqual(len(json.loads(manifest.read_text(encoding="utf-8"))), 2)

            # Re-checking after short conversion still passes
            res2 = check_batch(batch)
            self.assertEqual(res2["errors"], [])
            self.assertEqual(res2["modes"], ["short"])

    def test_detects_forbidden_words_duplicates_and_subdirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = self._make_batch(Path(tmp))
            d03 = batch / "03-成片"
            sub = d03 / "261125-001-两天一晚含三餐"
            sub.mkdir()
            (sub / "261125-001-两天一晚含三餐.mp4").write_bytes(b"x")
            (sub / "261125-001-两天一晚含三餐.txt").write_text(
                "261125-001 168元含三餐，点赞预约周边游。\n\n#斯拉普温泉 #私汤\n",
                encoding="utf-8",
            )
            res = check_batch(batch)
            self.assertTrue(any("子目录" in e for e in res["errors"]))

            moved = flatten_delivery(batch)
            self.assertEqual(moved, 2)
            res2 = check_batch(batch)
            joined = "\n".join(res2["errors"])
            self.assertIn("话题数量不是 5 个", joined)
            self.assertIn("旅游禁词", joined)
            self.assertIn("行动引导词", joined)
            self.assertIn("价格表述", joined)
            self.assertIn("套餐权益词", joined)


if __name__ == "__main__":
    unittest.main()
