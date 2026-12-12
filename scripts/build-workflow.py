"""Build the settled Superpowers skill tree from a verified upstream checkout."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def git(directory, *args):
    return subprocess.check_output(["git", "-C", directory, *args])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(directory):
    return {
        file.relative_to(directory).as_posix(): {
            "sha256": digest(file),
            "mode": "100755" if file.stat().st_mode & 0o111 else "100644",
        }
        for file in sorted(directory.rglob("*"))
        if file.is_file()
    }


def build(upstream, output):
    manifest = json.loads((ROOT / "workflows/manifest.json").read_text())
    if git(upstream, "rev-parse", "HEAD").decode().strip() != manifest["upstream"]:
        raise ValueError("Superpowers checkout differs from the recorded commit")
    if git(upstream, "status", "--porcelain", "--untracked-files=all", "--", "skills"):
        raise ValueError("Superpowers skills contain local changes")
    if output.exists():
        raise FileExistsError(output)
    patch = ROOT / "workflows/settled-requirements.patch"
    expected = manifest["variants"]["settled"]
    if digest(patch) != expected["patch_sha256"]:
        raise ValueError("Settled-requirements patch digest mismatch")
    if any(path.is_symlink() for path in (upstream / "skills").rglob("*")):
        raise ValueError("Unexpected symlink in the skill tree")

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory:
        temp = Path(directory)
        shutil.copytree(upstream / "skills", temp / "skills")
        if inventory(temp) != manifest["pristine"]:
            raise ValueError("Unexpected content in the source skill tree")
        # Use a fresh repository root so git apply does not infer a prefix from the caller.
        git(temp, "init", "--quiet", "--template=")
        git(temp, "apply", "--whitespace=error-all", str(patch))
        target = {**manifest["pristine"], **expected["changed"]}
        actual = {path: meta for path, meta in inventory(temp).items() if path.startswith("skills/")}
        if actual != target:
            raise ValueError("Built skill tree differs from the archived inventory")
        (temp / "skills").rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("output", type=Path, help="Fresh directory that will contain the skill files")
    args = parser.parse_args()
    build(args.upstream.resolve(), args.output.resolve())
