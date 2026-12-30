#!/usr/bin/env python3
"""Our images in the catalog, pinned to the release tag.

Chart values, their schemas and the dashboard definitions generated from
them name two images of this project: ghcr.io/tym83/amae/web (the labs and
the handbook) and ghcr.io/tym83/amae/runtime (the scheduler and the
operators, as repository and tag). In the tree they are tagged `dev`;
publishing rewrites every reference to the release tag, optionally with the
registry digest, so a release never ships a floating tag.

    python3 tools/pin-images.py                          # show what is set where
    python3 tools/pin-images.py --release v0.1.0         # rewrite to the tag
    python3 tools/pin-images.py --release v0.1.0 --pin   # and append the digest
    python3 tools/pin-images.py --check                  # every reference carries one tag
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import urllib.request

MARKET = pathlib.Path(__file__).resolve().parent.parent
REGISTRY = "ghcr.io/tym83/amae"
# web:dev or web:v0.1.0@sha256:...
REF = re.compile(re.escape(REGISTRY) + r"/(web):([A-Za-z0-9._-]+)(@sha256:[0-9a-f]{64})?")
# repository: ghcr.io/tym83/amae/runtime, then on the next line tag: dev
SPLIT = re.compile(r"(repository: " + re.escape(REGISTRY) + r"/(runtime)\n(\s*)tag: )([A-Za-z0-9._-]+(?:@sha256:[0-9a-f]{64})?)")
RELEASE = re.compile(r"^(v\d+\.\d+\.\d+|dev)$")


def registry_digest(name: str, tag: str) -> str:
    """The digest of a public ghcr image, with an anonymous token."""
    repo = f"tym83/amae/{name}"
    with urllib.request.urlopen(f"https://ghcr.io/token?scope=repository:{repo}:pull") as r:
        token = json.load(r)["token"]
    req = urllib.request.Request(f"https://ghcr.io/v2/{repo}/manifests/{tag}", method="HEAD", headers={
        "Authorization": f"Bearer {token}",
        "Accept": ", ".join(["application/vnd.oci.image.index.v1+json",
                             "application/vnd.docker.distribution.manifest.list.v2+json",
                             "application/vnd.oci.image.manifest.v1+json",
                             "application/vnd.docker.distribution.manifest.v2+json"])})
    with urllib.request.urlopen(req) as r:
        digest = r.headers["Docker-Content-Digest"]
    if not digest or not digest.startswith("sha256:"):
        sys.exit(f"{repo}:{tag}: the registry gave no digest")
    return digest


def files() -> list[pathlib.Path]:
    out = []
    for pattern in ("repos/*/packages/apps/*/values.yaml",
                    "repos/*/packages/apps/*/values.schema.json",
                    "repos/*/packages/system/*/cozyrds/*.yaml"):
        out += MARKET.glob(pattern)
    return sorted(out)


def refs(text: str) -> list[tuple[str, str]]:
    found = [(m.group(1), m.group(2) + (m.group(3) or "")) for m in REF.finditer(text)]
    found += [(m.group(2), m.group(4)) for m in SPLIT.finditer(text)]
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--release")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--pin", action="store_true", help="append the registry digest (when publishing)")
    a = ap.parse_args()
    if a.release and not RELEASE.match(a.release):
        sys.exit(f"release {a.release!r}: vX.Y.Z or dev required")
    digests: dict[str, str] = {}

    def pinned(name: str) -> str:
        tag = a.release
        if a.pin:
            if name not in digests:
                digests[name] = registry_digest(name, tag)
            tag += "@" + digests[name]
        return tag

    tags: dict[str, set[str]] = {}
    for p in files():
        text = p.read_text(encoding="utf-8")
        found = refs(text)
        if not found:
            continue
        rel = p.relative_to(MARKET)
        if a.release:
            text = REF.sub(lambda m: f"{REGISTRY}/{m.group(1)}:{pinned(m.group(1))}", text)
            text = SPLIT.sub(lambda m: m.group(1) + pinned(m.group(2)), text)
            p.write_text(text, encoding="utf-8")
            print(f"  {rel}: {len(found)} reference(s) → {a.release}")
        else:
            for name, tag in found:
                tags.setdefault(tag.split("@")[0], set()).add(f"{rel}: {name}")
                if not a.check:
                    print(f"  {rel}: {name}:{tag}")
    if a.check:
        if len(tags) != 1:
            for tag, where in sorted(tags.items()):
                print(f"  ❌ tag {tag}: " + ", ".join(sorted(where)))
            return 1
        print(f"  every image reference carries the tag {next(iter(tags))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
