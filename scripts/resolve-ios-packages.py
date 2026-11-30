"""Resolve the iOS workspace before compiling the kernel, keeping upstream's pins."""
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile


PROJECT = Path("siyuan-ios.xcodeproj")
WORKSPACE = PROJECT / "project.xcworkspace"
LOCK = WORKSPACE / "xcshareddata/swiftpm/Package.resolved"
PACKAGE = "onnxruntime-swift-package-manager"
ORIGIN = f"https://github.com/microsoft/{PACKAGE}"
MIRROR = f"https://github.com/TypeWhisper/{PACKAGE}"
ARCHIVES = "https://download.onnxruntime.ai/"


def fetch_package(directory, pin):
    version, revision = pin["state"]["version"], pin["state"]["revision"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Expected a locked ONNX release version and commit")
    subprocess.run(["git", "init", "-q", directory], check=True)
    git = ["git", "-C", directory]
    for url in (ORIGIN, MIRROR):
        try:
            result = subprocess.run([*git, "-c", "fetch.fsckObjects=true", "fetch",
                                     "--depth=1", "--no-tags", url, revision],
                                    env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, timeout=90)
        except subprocess.TimeoutExpired:
            print(f"Timed out fetching {revision} from {url}", flush=True)
            continue
        if result.returncode == 0:
            break
    else:
        raise RuntimeError(f"Cannot fetch locked ONNX commit {revision} from either repository")
    if subprocess.check_output([*git, "rev-parse", "FETCH_HEAD^{commit}"], text=True).strip() != revision:
        raise ValueError(f"Fetched ONNX commit does not match {revision}")
    subprocess.run([*git, "checkout", "-q", "--detach", revision], check=True)
    print(f"Using ONNX {version} at upstream commit {revision} from {url}", flush=True)


def prepare_archives(directory, version):
    dump = ["swift", "package", "--package-path", directory, "dump-package"]
    expected = json.loads(subprocess.check_output(dump))
    manifest = directory / "Package.swift"
    source = manifest.read_text()
    for target in expected["targets"]:
        url = target.get("url") or ""
        if target["type"] != "binary" or not url.startswith(ARCHIVES):
            continue
        filename = url.removeprefix(ARCHIVES)
        if not re.fullmatch(r"[\w.-]+\.zip", filename) or not re.fullmatch(r"[a-f0-9]{64}", target["checksum"]):
            raise ValueError(f"Invalid locked ONNX binary target {target['name']}")
        available = subprocess.run(["curl", "--silent", "--fail", "--head", "--location",
                                    "--proto", "=https", "--proto-redir", "=https",
                                    "--max-time", "15", "--output", os.devnull, url])
        if available.returncode == 0:
            continue
        alternate = f"{MIRROR}/releases/download/{version}/{filename}"
        if source.count(f'"{url}"') != 1:
            raise ValueError(f"Cannot locate the original binary URL for {target['name']}")
        source = source.replace(f'"{url}"', f'"{alternate}"')
        target["url"] = alternate
        print(f"Recovering {filename} with upstream SHA-256 {target['checksum']}", flush=True)
    manifest.write_text(source)
    # SwiftPM checks the downloaded bytes against these original checksums.
    if json.loads(subprocess.check_output(dump)) != expected:
        raise ValueError("ONNX package changed beyond the intended binary download URLs")


def use_local_package(directory, pin):
    project_file = PROJECT / "project.pbxproj"
    project = plistlib.loads(subprocess.check_output(["plutil", "-convert", "xml1", "-o", "-", project_file]))
    refs = [ref for ref in project["objects"].values() if ref.get("isa") == "XCRemoteSwiftPackageReference"
            and ref["repositoryURL"].removesuffix(".git") == ORIGIN]
    if len(refs) != 1 or refs[0]["requirement"] != {"kind": "exactVersion", "version": pin["state"]["version"]}:
        raise ValueError("The iOS project's ONNX package requirement does not match its lockfile")
    refs[0].clear()
    refs[0].update(isa="XCLocalSwiftPackageReference", relativePath=os.path.relpath(directory, PROJECT.parent))
    project_file.write_bytes(plistlib.dumps(project, sort_keys=False))


def pins():
    entries = json.loads(LOCK.read_text()).get("pins", []) if LOCK.exists() else []
    return {entry["identity"]: entry for entry in entries}


def main():
    resolve = ["xcodebuild", "-resolvePackageDependencies", "-workspace", WORKSPACE, "-scheme", "siyuan-ios",
               "-sdk", "iphoneos", "-configuration", "Release", "-derivedDataPath", "../siyuan-ios-out"]
    # Older workspaces without a lockfile use Xcode's normal resolution.
    original = pins()
    first = subprocess.run(resolve + (["-disableAutomaticPackageResolution"] if LOCK.exists() else []),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(first.stdout, flush=True)
    if first.returncode == 0:
        return
    pin = original.get(PACKAGE)
    diagnostic = first.stdout.rsplit("xcodebuild: error:", 1)[-1]
    if not pin or pin.get("location", "").removesuffix(".git") != ORIGIN or not (
            PACKAGE in diagnostic or ARCHIVES in diagnostic):
        raise SystemExit(first.returncode)

    directory = Path(tempfile.mkdtemp(prefix="ios-packages-", dir="..")).resolve() / PACKAGE
    fetch_package(directory, pin)
    prepare_archives(directory, pin["state"]["version"])
    use_local_package(directory, pin)
    # Xcode may drop the local dependency from the lock. Every other pin must survive resolution intact.
    subprocess.run(resolve, check=True)
    resolved = pins()
    recovered = resolved.pop(PACKAGE, pin)
    other_pins = {name: item for name, item in original.items() if name != PACKAGE}
    if recovered != pin or resolved != other_pins:
        raise ValueError("Xcode changed an upstream pin while resolving the local ONNX package")


if __name__ == "__main__":
    main()
