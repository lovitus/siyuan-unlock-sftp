"""Recover an unavailable Linux ARM64 OCR runtime from the same official release."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

TARGET = "linux-arm64"


def official_package(tag):
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("Expected a stable release tag")
    release = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/siyuan-note/siyuan/releases/tags/{tag}"], text=True))
    if release["tag_name"] != tag or release["draft"] or release["prerelease"]:
        raise ValueError(f"Expected the official published release {tag}")
    package = f"siyuan-{tag[1:]}-{TARGET}"
    name = package + ".tar.gz"
    url = f"https://github.com/siyuan-note/siyuan/releases/download/{tag}/{name}"
    assets = [asset for asset in release["assets"] if asset["name"] == name and asset["state"] == "uploaded"]
    if len(assets) != 1 or assets[0]["browser_download_url"] != url:
        raise ValueError(f"Expected one uploaded official {name}")
    digest = assets[0].get("digest") or ""
    if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"No SHA-256 for {name}")
    return {"url": url, "sha256": digest.split(":")[1], "format": "tar.gz",
            "path": f"{package}/resources/stage/ocr/runtime/{TARGET}"}


def prepare(ocr, tag):
    recovery = ocr.MANIFEST.get("runtimeRecovery")
    entry = ocr.MANIFEST.get("runtime", {}).get(TARGET)
    if recovery is None or TARGET in recovery or not entry:
        return
    directory = ocr.STAGE / "runtime" / TARGET
    if ocr.runtime_is_verified(entry, directory):
        return
    try:
        ocr.download(entry, ocr.CACHE / entry["url"].rsplit("/", 1)[-1])
        return
    except Exception as error:
        if not ocr.is_download_unavailable(error):
            raise
        print(f"OCR archive unavailable ({error}); checking the official {tag} {TARGET} package.", flush=True)
    package = official_package(tag)
    recovery[TARGET] = dict(package, runtimeSource=ocr.runtime_source(entry))
    directory.mkdir(parents=True, exist_ok=True)
    ocr.recover_published_runtime(TARGET, entry, directory)
    print(f"Verified {TARGET} OCR runtime from {package['url']} (sha256:{package['sha256']})", flush=True)


if __name__ == "__main__":
    script = Path(sys.argv[1]).resolve() / "scripts/prepare-ocr.py"
    if script.is_file():
        spec = importlib.util.spec_from_file_location("upstream_ocr", script)
        upstream = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upstream)
        prepare(upstream, sys.argv[2])
