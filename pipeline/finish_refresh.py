#!/usr/bin/env python3
"""Compare a weekly build with HEAD, assign the release version, then validate."""
import json
import os
from pathlib import Path
import subprocess
import sys

from dist_changed import catalog_changed, head_bytes, radiodb_changed


def checked_version(value, source):
    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid catalogVersion in {source}: {value!r}")
    return value


def run_script(filename):
    subprocess.run([sys.executable, f"pipeline/{filename}"], check=True)


def main():
    # Candidate was built with the checked-out version. Compare before bumping it.
    changed = catalog_changed() or radiodb_changed()
    if changed:
        version_file = Path("pipeline/VERSION")
        manifest = head_bytes("dist/manifest.json")
        if manifest is None:
            raise RuntimeError("Cannot read the published manifest from HEAD")
        published = checked_version(json.loads(manifest)["catalogVersion"], "HEAD manifest")
        upstream_path = Path("pipeline/.cache/upstream-catalog.json")
        upstream = checked_version(json.loads(upstream_path.read_bytes())["catalogVersion"], "upstream")
        current = checked_version(int(version_file.read_text(encoding="utf-8")), "pipeline/VERSION")
        next_version = max(current, published, upstream) + 1
        version_file.write_text(f"{next_version}\n", encoding="utf-8")
        print(f"Catalog version {next_version} (published={published}, upstream={upstream})", flush=True)
        # Reuse the same cached sources; build_catalog keeps the radiodb manifest entry.
        run_script("build_catalog.py")
    run_script("validate_catalog.py")
    result = f"changed={str(changed).lower()}"
    print(result)
    if output := os.getenv("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            print(result, file=stream)


if __name__ == "__main__":
    main()
