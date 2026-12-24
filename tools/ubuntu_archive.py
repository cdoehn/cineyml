"""Build the CineYML Ubuntu archive from the public, source-checked release wheel."""

import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from datetime import datetime, timezone
from email.parser import BytesParser
from email.utils import format_datetime
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIMARY = "2B635C7C53A81C09B3D93A9462241EB8BC607391"
SIGNER = "9AC74230987208432DABDA1CD9500D5311DAAAA4"
PUBLIC_DIGEST = "88a2f3c0960dfbd0b5bf42eb1bf70b8e479b9f92d215e9d939142a723615bcff"
KEYRING = "cineyml-archive-keyring.gpg"
REPOSITORY = "https://cdoehn.github.io/cineyml"
RELEASE = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
DEB_VERSION = RELEASE + "-1ubuntu26.04.1"
DEB = f"cineyml_{DEB_VERSION}_all.deb"
WHEEL = f"cineyml-{RELEASE}-py3-none-any.whl"
DIST = f"cineyml-{RELEASE}.dist-info"
SUITE = Path("dists/resolute")
BINARY = Path("main/binary-amd64")
POOL = Path("pool/main/c/cineyml")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(*args, data=b"", env=None):
    task = subprocess.run(args, input=data, capture_output=True, timeout=120, env=env, check=False)
    if task.returncode:
        # Never pass signing diagnostics or the environment to the workflow log.
        raise RuntimeError(f"{args[0]} failed with status {task.returncode}")
    return task.stdout


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_release(files):
    release = json.loads((files / "release.json").read_bytes())
    require(
        re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", RELEASE)
        and release["tag_name"] == "v" + RELEASE
        and not release["draft"]
        and not release["prerelease"],
        "Expected the latest stable release matching the checkout.",
    )
    wheel = files / WHEEL
    actual = digest(wheel)
    sums = files / "SHA256SUMS"
    for file in (wheel, sums):
        matches = [a for a in release["assets"] if a["name"] == file.name]
        require(
            len(matches) == 1
            and matches[0]["state"] == "uploaded"
            and matches[0]["digest"] == "sha256:" + digest(file),
            f"Release digest mismatch for {file.name}.",
        )
    rows = [r for r in sums.read_text().splitlines() if r.endswith("  " + WHEEL)]
    require(rows == [actual + "  " + WHEEL], "Wheel differs from the release checksums.")
    return int(datetime.fromisoformat(release["published_at"]).timestamp())


def install_tree(wheel, root):
    """Only copy reviewed modules, package metadata and the upstream license."""
    base = root / "usr/lib/python3/dist-packages"
    expected = {
        f.relative_to(ROOT / "src").as_posix(): f for f in (ROOT / "src/cineyml").rglob("*.py")
    }
    meta = {f"{DIST}/{k}" for k in ("METADATA", "WHEEL", "entry_points.txt", "top_level.txt")}
    license_path = f"{DIST}/licenses/LICENSE"
    names = set(expected) | meta | {license_path, f"{DIST}/RECORD"}
    with zipfile.ZipFile(wheel) as package:
        require(sorted(package.namelist()) == sorted(names), "Unexpected wheel layout.")
        metadata = BytesParser().parsebytes(package.read(f"{DIST}/METADATA"))
        require(
            metadata["Name"] == "cineyml" and metadata["Version"] == RELEASE,
            "Incorrect wheel identity.",
        )
        require(
            package.read(license_path) == (ROOT / "LICENSE").read_bytes(),
            "License differs from the source release.",
        )
        for name in sorted(set(expected) | meta):
            body = package.read(name)
            if name in expected:
                require(body == expected[name].read_bytes(), "Released modules differ from source.")
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
    copyright_file = root / "usr/share/doc/cineyml/copyright"
    copyright_file.parent.mkdir(parents=True)
    copyright_file.write_bytes((ROOT / "LICENSE").read_bytes())
    launcher = root / "usr/bin/cineyml"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(
        "#!/usr/bin/python3.14 -IB\nfrom cineyml.cli import main\nraise SystemExit(main())\n"
    )
    launcher.chmod(0o755)
    control = root / "DEBIAN/control"
    control.parent.mkdir()
    control.write_text(f"""Package: cineyml
Version: {DEB_VERSION}
Section: video
Priority: optional
Architecture: all
Maintainer: CineYML maintainers <cdoehn@users.noreply.github.com>
Homepage: https://github.com/cdoehn/cineyml
Depends: python3 (>= 3.14~), python3 (<< 3.15), python3.14, python3-ruamel.yaml (>= 0.18.6), python3-ruamel.yaml (<< 0.20), ffmpeg (>= 7:8), openssh-client, git
Recommends: python3-opencv, python3-numpy, bubblewrap, fonts-dejavu-core
Suggests: blender, povray, strace
Description: Write and render films from YAML projects
 Edit, preview and master video with a Python command-line interface
 for filmmakers and coding agents. Render locally with FFmpeg.
""")
    # Keep packaged file modes independent of the builder's umask.
    for path in [root, *root.rglob("*")]:
        path.chmod(0o755 if path.is_dir() or path == launcher else 0o644)


def build(files, site):
    epoch = verify_release(files)
    deb = site / POOL / DEB
    deb.parent.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "pkg"
        install_tree(files / WHEEL, root)
        command(
            "dpkg-deb",
            "--root-owner-group",
            "-Zxz",
            "--build",
            root,
            deb,
            env=dict(os.environ, SOURCE_DATE_EPOCH=str(epoch)),
        )
    fields = command("dpkg-deb", "-f", deb).decode().strip()
    require(f"Version: {DEB_VERSION}" in fields.splitlines(), "Incorrect Debian version.")
    packages = (
        f"{fields}\nFilename: {POOL.as_posix()}/{DEB}\n"
        f"Size: {deb.stat().st_size}\nSHA256: {digest(deb)}\n\n"
    ).encode()
    suite = site / SUITE
    folder = suite / BINARY
    hashes = folder / "by-hash/SHA256"
    hashes.mkdir(parents=True)
    release = f"""Origin: CineYML
Label: CineYML
Suite: resolute
Codename: resolute
Architectures: amd64
Components: main
Date: {format_datetime(datetime.now(timezone.utc), usegmt=True)}
Acquire-By-Hash: yes
SHA256:
"""
    for filename, body in (
        ("Packages", packages),
        ("Packages.gz", gzip.compress(packages, mtime=0)),
    ):
        (folder / filename).write_bytes(body)
        checksum = sha256(body).hexdigest()
        (hashes / checksum).write_bytes(body)
        release += f" {checksum} {len(body)} {BINARY.as_posix()}/{filename}\n"
    (suite / "Release").write_text(release)
    (site / "cineyml.sources").write_text(
        f"Types: deb\nURIs: {REPOSITORY}/\nSuites: resolute\nComponents: main\nArchitectures: amd64\n"
        f"Signed-By: /etc/apt/keyrings/cineyml.gpg {SIGNER}!\n"
    )
    (site / "index.html").write_text(landing_page())


def landing_page():
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CineYML · Ubuntu packages</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f6f3eb;color:#192d36;font:17px/1.6 system-ui}}
main{{margin:auto;max-width:56rem;padding:clamp(18px,5vw,52px)}}
h1{{font:normal clamp(2.6rem,7vw,5rem)/1 Georgia,serif;margin:.4em 0}}
a{{color:#15625e;text-underline-offset:.2em}}pre{{padding:1.2rem;background:#192d36;color:white;
border-radius:.6rem;overflow:auto;font:14px/1.6 monospace}}code{{overflow-wrap:anywhere}}
small{{letter-spacing:.08em;font-weight:650}}p{{max-width:70ch}}</style></head>
<body><main><small>UBUNTU 26.04 LTS · AMD64</small>
<h1>CineYML {RELEASE}</h1>
<p>Write films in YAML, preview storyboards and render with FFmpeg.
<a href="https://github.com/cdoehn/cineyml/tree/v{RELEASE}">Read the guide</a>.</p>
<h2>Install from the signed archive</h2>
<p>Run the following in Bash with curl and sudo. Check the key against the
<a href="https://github.com/cdoehn/cineyml#ubuntu-archive">repository instructions</a>.
CineYML uses its own archive signing key.</p>
<pre>(set -eu
repo={REPOSITORY}
key=$(mktemp)
trap 'rm -f "$key"' EXIT
curl -fsSL "$repo/{KEYRING}" -o "$key"
echo '{PUBLIC_DIGEST}  '"$key" | sha256sum --check
sudo install -d -m 0755 /etc/apt/keyrings
sudo install -m 0644 "$key" /etc/apt/keyrings/cineyml.gpg
sudo tee /etc/apt/sources.list.d/cineyml.sources &gt;/dev/null &lt;&lt;'EOF'
Types: deb
URIs: {REPOSITORY}/
Suites: resolute
Components: main
Architectures: amd64
Signed-By: /etc/apt/keyrings/cineyml.gpg {SIGNER}!
EOF
sudo apt update
sudo apt install cineyml
/usr/bin/cineyml --version)</pre>
<h2>Package details</h2>
<p><a href="{POOL.as_posix()}/{DEB}">{DEB}</a> ·
<a href="dists/resolute/InRelease">Signed release index</a> ·
<a href="{KEYRING}">Public keyring</a></p>
<p>Signing subkey<br><code>{SIGNER}</code></p>
<p>Python 3.14 and FFmpeg are installed as dependencies. Optional renderers are separate.
An existing virtual environment may take precedence over the Ubuntu command.</p>
</main></body></html>
"""


def sign(site):
    key = os.environ.pop("APT_SIGNING_KEY", "").encode()
    require(
        key
        and os.environ.get("APT_SIGNING_FINGERPRINT") == PRIMARY
        and os.environ.get("APT_SIGNING_SUBKEY") == SIGNER,
        "Expected the pinned archive signing identity.",
    )
    release = site / SUITE / "Release"
    with tempfile.TemporaryDirectory(dir="/dev/shm") as home:
        gpg = [
            "gpg",
            "--homedir",
            home,
            "--no-options",
            "--batch",
            "--no-tty",
            "--pinentry-mode",
            "error",
        ]
        try:
            command(*gpg, "--import", data=key)
            del key
            lines = command(*gpg, "--with-colons", "--fingerprint", "--list-secret-keys")
            rows = [r.split(":") for r in lines.decode().splitlines()]
            require(
                [r[9] for r in rows if r[0] == "fpr"] == [PRIMARY, SIGNER]
                and [(r[0], r[14]) for r in rows if r[0] in ("sec", "ssb")]
                == [("sec", "#"), ("ssb", "+")],
                "Expected only the signing subkey with an offline primary.",
            )
            public = command(*gpg, "--export-options", "export-minimal", "--export", PRIMARY)
            require(sha256(public).hexdigest() == PUBLIC_DIGEST, "Unexpected public certificate.")
            keyring = site / KEYRING
            keyring.write_bytes(public)
            for name, args in (
                ("InRelease", ["--clearsign"]),
                ("Release.gpg", ["--armor", "--detach-sign"]),
            ):
                target = release.with_name(name)
                command(*gpg, "--local-user", SIGNER + "!", "--output", target, *args, release)
                verify = [target] if name == "InRelease" else [target, release]
                status = command(
                    "gpgv",
                    "--homedir",
                    home,
                    "--keyring",
                    keyring.resolve(),
                    "--status-fd",
                    "1",
                    *verify,
                )
                require(b"VALIDSIG " + SIGNER.encode() + b" " in status, "Bad archive signature.")
        finally:
            command("gpgconf", "--homedir", home, "--kill", "all")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["build", files, site]:
            build(Path(files), Path(site))
        case ["sign", site]:
            sign(Path(site))
        case _:
            raise SystemExit("Use build RELEASE_DIR SITE_DIR or sign SITE_DIR.")
