"""Check the APT distribution independently of production signing credentials."""

import gzip
import json
import os
import re
import tempfile
import unittest
import zipfile
from html import unescape
from pathlib import Path
from unittest.mock import patch

from tools import ubuntu_archive as apt


class UbuntuArchive(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.site = self.base / "site"
        self.wheel = self.base / apt.WHEEL
        self.sums = self.base / "SHA256SUMS"
        self.release = self.base / "release.json"
        with zipfile.ZipFile(self.wheel, "w") as archive:
            for path in (apt.ROOT / "src/cineyml").rglob("*.py"):
                archive.write(path, path.relative_to(apt.ROOT / "src"))
            archive.write(apt.ROOT / "LICENSE", apt.DIST + "/licenses/LICENSE")
            archive.writestr(apt.DIST + "/METADATA", f"Name: cineyml\nVersion: {apt.RELEASE}\n")
            for name in ("WHEEL", "entry_points.txt", "top_level.txt", "RECORD"):
                archive.writestr(apt.DIST + "/" + name, "")
        self.sums.write_text(f"{apt.digest(self.wheel)}  {apt.WHEEL}\n")
        self.save()

    def save(self, **overrides):
        data = dict(
            tag_name="v" + apt.RELEASE,
            draft=False,
            prerelease=False,
            published_at="2026-12-24T00:00:00Z",
            assets=[
                dict(name=p.name, state="uploaded", digest="sha256:" + apt.digest(p))
                for p in (self.wheel, self.sums)
            ],
        )
        self.release.write_text(json.dumps({**data, **overrides}))

    def test_exact_package_and_indexes(self):
        apt.build(self.base, self.site)
        deb = self.site / apt.POOL / apt.DEB
        packages = self.site / apt.SUITE / apt.BINARY / "Packages"
        self.assertIn(f"SHA256: {apt.digest(deb)}", packages.read_text())
        self.assertIn(f"Filename: {apt.POOL}/{apt.DEB}", packages.read_text())
        self.assertEqual(
            gzip.decompress(packages.with_suffix(".gz").read_bytes()), packages.read_bytes()
        )
        for idx in (packages, packages.with_suffix(".gz")):
            checksum = apt.digest(idx)
            self.assertIn(checksum, (self.site / apt.SUITE / "Release").read_text())
            self.assertEqual(
                idx.read_bytes(), (idx.parent / "by-hash/SHA256" / checksum).read_bytes()
            )
        dst = self.base / "unpacked"
        apt.command("dpkg-deb", "-x", deb, dst)
        self.assertTrue(os.access(dst / "usr/bin/cineyml", os.X_OK))
        self.assertEqual(
            (dst / "usr/lib/python3/dist-packages/cineyml/cli.py").read_bytes(),
            (apt.ROOT / "src/cineyml/cli.py").read_bytes(),
        )
        self.assertEqual(
            (dst / "usr/share/doc/cineyml/copyright").read_bytes(),
            (apt.ROOT / "LICENSE").read_bytes(),
        )
        self.assertFalse(any(dst.rglob("*.key")))
        script = unescape(re.search(r"<pre>(.*?)</pre>", apt.landing_page(), flags=re.S)[1])
        self.assertIn(script, (apt.ROOT / "README.md").read_text())
        self.assertIn((self.site / "cineyml.sources").read_text(), script)
        self.assertIn(apt.SIGNER + "!", script)
        self.assertIn(apt.PUBLIC_DIGEST, script)
        apt.command("bash", "-n", data=script.encode())

    def test_reject_ambiguous_or_mismatched_release(self):
        for bad in (
            dict(tag_name="v0.0.0"),
            dict(draft=True),
            dict(prerelease=True),
            dict(assets=[]),
        ):
            self.save(**bad)
            with self.assertRaises(ValueError):
                apt.build(self.base, self.site)
        self.save()
        self.sums.write_text("0" * 64 + "  " + apt.WHEEL + "\n")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            apt.verify_release(self.base)
        self.save()
        with self.assertRaisesRegex(ValueError, "release checksums"):
            apt.verify_release(self.base)
        with zipfile.ZipFile(self.wheel, "a") as archive:
            archive.writestr("unexpected.py", "")
        self.sums.write_text(f"{apt.digest(self.wheel)}  {apt.WHEEL}\n")
        self.save()
        with self.assertRaisesRegex(ValueError, "wheel layout"):
            apt.build(self.base, self.site)
        self.assertFalse(any(self.site.rglob("*.deb")))

    def test_signing_is_separate_and_requires_the_pinned_identity(self):
        with patch.dict(
            os.environ,
            {
                "APT_SIGNING_KEY": "not-a-signing-key",
                "APT_SIGNING_FINGERPRINT": "invalid",
                "APT_SIGNING_SUBKEY": apt.SIGNER,
            },
        ):
            with self.assertRaisesRegex(ValueError, "pinned"):
                apt.sign(self.site)
            self.assertNotIn("APT_SIGNING_KEY", os.environ)
        self.assertFalse(self.site.exists())
