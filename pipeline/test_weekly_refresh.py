#!/usr/bin/env python3
"""Offline regression tests: python3 -m unittest discover -s pipeline."""
from contextlib import chdir, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import call, patch

import fetch_sources
import finish_refresh

ROOT = Path(__file__).resolve().parent.parent


class WeeklyVersionTest(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(scratch))
        Path("pipeline/.cache").mkdir(parents=True)
        self.version = Path("pipeline/VERSION")
        self.version.write_text("102\n")
        self.output = Path("step-output")
        self.enterContext(patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.output)}))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.catalog_changed = self.enterContext(patch.object(finish_refresh, "catalog_changed", return_value=True))
        self.radio_changed = self.enterContext(patch.object(finish_refresh, "radiodb_changed", return_value=False))
        self.head_bytes = self.enterContext(patch.object(finish_refresh, "head_bytes", return_value=b'{"catalogVersion":102}'))
        self.run_script = self.enterContext(patch.object(finish_refresh, "run_script"))
        self.upstream = Path("pipeline/.cache/upstream-catalog.json")
        self.upstream.write_text(json.dumps({"catalogVersion": 141}))

    def test_changed_uses_version_above_upstream(self):
        finish_refresh.main()
        self.assertEqual(self.version.read_text(), "142\n")
        self.assertEqual(self.output.read_text(), "changed=true\n")
        self.assertEqual(self.run_script.call_args_list, [call("build_catalog.py"), call("validate_catalog.py")])

    def test_radiodb_only_uses_version_above_published(self):
        self.catalog_changed.return_value = False
        self.radio_changed.return_value = True
        self.upstream.write_text('{"catalogVersion":80}')
        finish_refresh.main()
        self.assertEqual(self.version.read_text(), "103\n")
        self.assertEqual(self.output.read_text(), "changed=true\n")

    def test_unchanged_still_validates_but_does_not_bump(self):
        self.catalog_changed.return_value = False
        finish_refresh.main()
        self.run_script.assert_called_once_with("validate_catalog.py")
        self.assertEqual(self.version.read_text(), "102\n")
        self.assertEqual(self.output.read_text(), "changed=false\n")

    def test_failed_validation_writes_no_pr_flag(self):
        self.run_script.side_effect = [None, subprocess.CalledProcessError(1, "validate_catalog.py")]
        with self.assertRaises(subprocess.CalledProcessError):
            finish_refresh.main()
        self.assertFalse(self.output.exists())


class FetchTest(unittest.TestCase):
    def test_theengs_reads_one_snapshot_and_drops_stale_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            dest = cache / "theengs-devices"
            dest.mkdir()
            (dest / "removed.h").touch()
            archive = cache / "theengs-development.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                header = tarfile.TarInfo("decoder-development/src/devices/device.h")
                header.size = 4
                tar.addfile(header, io.BytesIO(b"test"))
                link = tarfile.TarInfo("decoder-development/src/devices/link.h")
                link.type, link.linkname = tarfile.SYMTYPE, "/not-a-header"
                tar.addfile(link)
                tar.addfile(tarfile.TarInfo("decoder-development/other/ignored.h"))
            with patch.object(fetch_sources, "fetch", return_value=str(archive)) as fetch:
                self.assertEqual(fetch_sources.fetch_theengs(tmp), 1)
            fetch.assert_called_once_with(fetch_sources.THEENGS_ARCHIVE, str(archive))
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["device.h"])
            self.assertEqual((dest / "device.h").read_bytes(), b"test")

    def test_required_fetch_failure_stops_weekly_entry_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            args = scratch / "calls"
            output = scratch / "output"
            fake_python = scratch / "python3"
            fake_python.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$TEST_CALLS"\nexit 9\n')
            fake_python.chmod(0o700)
            env = dict(os.environ, PATH=f"{scratch}:{os.environ['PATH']}",
                       GITHUB_OUTPUT=str(output), TEST_CALLS=str(args))
            result = subprocess.run(["sh", str(ROOT / "pipeline/build_all.sh"), "--weekly"], env=env)
            self.assertEqual(result.returncode, 9)
            self.assertEqual(args.read_text(), "pipeline/fetch_sources.py\n")
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
