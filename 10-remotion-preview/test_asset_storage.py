import errno
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from asset_storage import ensure_media_reference


class MediaReferenceTests(unittest.TestCase):
    def test_identical_copy_is_replaced_without_changing_content(self):
        with tempfile.TemporaryDirectory()as temporary:
            source=Path(temporary)/'source.mp4';alias=Path(temporary)/'alias.mp4'
            source.write_bytes(b'immutable media');alias.write_bytes(source.read_bytes())
            self.assertFalse(os.path.samefile(source,alias))
            self.assertTrue(ensure_media_reference(source,alias))
            self.assertTrue(os.path.samefile(source,alias))
            self.assertFalse(ensure_media_reference(source,alias))
            self.assertEqual(alias.read_bytes(),b'immutable media')

    def test_different_content_is_not_overwritten(self):
        with tempfile.TemporaryDirectory()as temporary:
            source=Path(temporary)/'source';alias=Path(temporary)/'alias'
            source.write_bytes(b'new');alias.write_bytes(b'old')
            with self.assertRaises(ValueError):ensure_media_reference(source,alias)
            self.assertEqual(alias.read_bytes(),b'old')

    def test_cross_volume_failure_does_not_fall_back_to_copying(self):
        with tempfile.TemporaryDirectory()as temporary:
            source=Path(temporary)/'source';alias=Path(temporary)/'alias';source.write_bytes(b'data')
            with patch('asset_storage.os.link',side_effect=OSError(errno.EXDEV,'cross-volume')):
                with self.assertRaises(OSError):ensure_media_reference(source,alias)
            self.assertFalse(alias.exists())


if __name__=='__main__':unittest.main()
