import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("release_ocr", Path(__file__).with_name("prepare-release-ocr.py"))
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)


class DesktopOCRTest(unittest.TestCase):
    def test_donor_is_not_used_for_valid_download_native_recovery_or_bad_checksum(self):
        for native, failure in [(False, None), (True, None), (False, ValueError("Checksum mismatch"))]:
            with self.subTest(native=native, failure=failure), patch.object(resolver, "official_package") as donor:
                ocr = Mock(STAGE=Path("stage"), CACHE=Path("cache"))
                ocr.MANIFEST = {"runtime": {"linux-arm64": {"url": "https://example.org/pinned.tgz"}},
                                "runtimeRecovery": {"linux-arm64": {}} if native else {}}
                ocr.runtime_is_verified.return_value = False
                ocr.is_download_unavailable.return_value = False
                ocr.download.side_effect = failure
                if failure:
                    with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                        resolver.prepare(ocr, "v1.2.3")
                else:
                    resolver.prepare(ocr, "v1.2.3")
                self.assertEqual(ocr.download.call_count, int(not native))
                donor.assert_not_called()
                ocr.recover_published_runtime.assert_not_called()

    def test_unpinned_or_wrong_release_is_rejected(self):
        name = "siyuan-1.2.3-linux-arm64.tar.gz"
        asset = {"name": name, "state": "uploaded", "digest": None,
                 "browser_download_url": f"https://github.com/siyuan-note/siyuan/releases/download/v1.2.3/{name}"}
        for tag, digest in [("v1.2.3", None), ("v1.2.2", "sha256:" + "a" * 64)]:
            release = {"tag_name": tag, "draft": False, "prerelease": False, "assets": [dict(asset, digest=digest)]}
            with self.subTest(tag=tag), patch.object(resolver.subprocess, "check_output", return_value=json.dumps(release)):
                with self.assertRaises(ValueError):
                    resolver.official_package("v1.2.3")


if __name__ == "__main__":
    unittest.main()
