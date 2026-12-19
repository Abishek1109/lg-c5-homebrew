#!/usr/bin/env python3
"""Build a version-specific webOS Homebrew feed; never execute downloaded IPKs."""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
from urllib.parse import urlparse, unquote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "apps.json"
OUTPUT = ROOT / "docs" / "apps.json"
MAX_IPK = 200 * 1024 * 1024
HEX = re.compile(r"[a-f0-9]{64}")
SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
USER_AGENT = "lg-c5-homebrew-catalog/1.0"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def version(value):
    require(isinstance(value, str) and SEMVER.fullmatch(value), f"Invalid stable version: {value!r}")
    return tuple(map(int, value.split(".")))


def fetch(url, limit, api=False):
    parsed = urlparse(url)
    require(parsed.scheme == "https", "HTTPS required")
    require(parsed.hostname == ("api.github.com" if api else "github.com"), "Unexpected source host")
    headers = {"User-Agent": USER_AGENT}
    if api:
        headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        if os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urlopen(Request(url, headers=headers), timeout=120) as response:
        end = urlparse(response.geturl())
        require(end.scheme == "https", "Non-HTTPS redirect")
        if api:
            require(end.hostname == "api.github.com", "Unexpected API redirect")
        else:
            require(end.hostname in {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}, "Unexpected asset redirect")
        data = response.read(limit + 1)
    require(len(data) <= limit, "Download exceeds safety limit")
    return data


def asset_url(asset, repo, tag):
    url = asset["browser_download_url"]
    parsed = urlparse(url)
    expected = f"/{repo}/releases/download/{tag}/{asset['name']}"
    require(parsed.scheme == "https" and parsed.netloc == "github.com"
            and unquote(parsed.path) == expected and not parsed.query and not parsed.fragment,
            f"Unexpected download URL for {asset['name']}")
    return url


def select_asset(release, name):
    matches = [a for a in release["assets"] if a["name"] == name and a.get("state") == "uploaded"]
    require(len(matches) == 1, f"Expected exactly one uploaded asset named {name}")
    return matches[0]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verify_asset(data, asset, expected=None):
    digest = sha256(data)
    require(len(data) == asset["size"], "Asset length differs from GitHub release")
    advertised = asset.get("digest")
    if advertised:
        require(advertised == "sha256:" + digest, "GitHub release digest mismatch")
    if expected is not None:
        require(isinstance(expected, str) and HEX.fullmatch(expected) and expected == digest,
                "Developer manifest checksum mismatch")
    require(bool(advertised) or expected is not None, "No independent upstream SHA-256 supplied")
    return digest


def ar_members(blob):
    # IPK archive is a standard ar file, containing control/data tarballs.
    require(blob.startswith(b"!<arch>\n"), "IPK is not a valid ar archive")
    offset, result = 8, {}
    while offset < len(blob):
        h = blob[offset:offset+60]
        require(len(h) == 60 and h[58:60] == b"`\n", "Invalid ar header")
        name = h[:16].decode("ascii").strip().rstrip("/")
        size = int(h[48:58].decode("ascii").strip())
        require(size >= 0 and offset + 60 + size <= len(blob), "Invalid ar member size")
        require(name not in result, "Duplicate ar member")
        result[name] = blob[offset+60:offset+60+size]
        offset += 60 + size + size % 2
    require(offset == len(blob), "Invalid ar archive padding")
    require(result.get("debian-binary", b"").strip() == b"2.0", "Unexpected IPK format")
    return result


def tar_member(archive, wanted):
    # Read a specific regular file only, with bounded decompression and no extraction.
    count, total, found = 0, 0, None
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r|*") as tar:
        for member in tar:
            count += 1
            total += member.size
            require(count <= 100000 and total <= 1024 * 1024 * 1024, "IPK unpacked size/count exceeds limit")
            raw = member.name
            path = PurePosixPath(raw)
            require(not path.is_absolute() and ".." not in path.parts, "Unsafe archive path")
            if str(path) == wanted:
                require(found is None and member.isfile() and member.size <= 1024 * 1024, "Unsafe or duplicate metadata")
                found = tar.extractfile(member).read()
    require(found is not None, f"Missing IPK metadata: {wanted}")
    return found


def inspect_ipk(blob, config, ver):
    members = ar_members(blob)
    def archive(prefix):
        names = [name for name in members if name.startswith(prefix + ".tar.")]
        require(len(names) == 1, f"Missing or ambiguous {prefix} archive")
        return members[names[0]]
    control = {}
    for line in tar_member(archive("control"), "control").decode("utf-8").splitlines():
        if line and not line.startswith((" ", "\t")) and ":" in line:
            key, value = line.split(":", 1)
            require(key not in control, f"Duplicate control field: {key}")
            control[key] = value.strip()
    app = json.loads(tar_member(archive("data"), f"usr/palm/applications/{config['id']}/appinfo.json"))
    require(control.get("Package") == config["id"] and app.get("id") == config["id"], "Package ID changed")
    require(control.get("Version") == ver and app.get("version") == ver, "Package version differs from release")
    require(control.get("Architecture") == config["architecture"], "Package architecture changed")
    require(app.get("type") == config["type"], "Application type changed")
    return app


def update_app(config, previous=None):
    repo = config["repo"]
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "Invalid configured repository")
    release = json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/latest", 8 * 1024 * 1024, api=True))
    require(release.get("draft") is False and release.get("prerelease") is False, "Release is not stable")
    tag = release["tag_name"]
    match = re.fullmatch(config["tagPattern"], tag)
    require(match is not None, "Unexpected or experimental release tag")
    ver = match.group(1)
    require(version(ver) >= version(config["minimumVersion"]), "Release below verified baseline")
    require(version(ver)[0] <= config["reviewAboveMajor"], "New major release: review compatibility before enabling")
    name = config["asset"].format(version=ver)
    ipk = select_asset(release, name)
    url = asset_url(ipk, repo, tag)
    upstream_hash = None
    icon = config.get("icon")
    if config.get("manifest"):
        asset = select_asset(release, config["manifest"])
        raw = fetch(asset_url(asset, repo, tag), 1024 * 1024)
        verify_asset(raw, asset)
        manifest = json.loads(raw)
        require(manifest.get("id") == config["id"], "Developer manifest ID changed")
        require(manifest.get("version") == ver and manifest.get("type") == config["type"], "Manifest version/type mismatch")
        require(manifest.get("rootRequired", False) is False, "Root requirement changed")
        require(manifest.get("ipkUrl") in {name, url}, "Manifest refers to a different package")
        upstream_hash = manifest.get("ipkHash", {}).get("sha256")
        require(isinstance(upstream_hash, str) and HEX.fullmatch(upstream_hash), "Missing manifest SHA-256")
        icon = manifest.get("iconUri")
    require(isinstance(icon, str) and urlparse(icon).scheme == "https"
            and urlparse(icon).hostname in {"github.com", "raw.githubusercontent.com"}, "Unexpected icon URL")
    require(0 < ipk["size"] <= MAX_IPK, "IPK size outside limits")
    # Compare against previous catalog: forbid downgrade and republished same-version bytes.
    if previous:
        old = previous["manifest"]
        require(version(ver) >= version(old["version"]), "Refusing downgrade")
        if ver == old["version"]:
            advertised = ipk.get("digest")
            require(advertised == "sha256:" + old["ipkHash"]["sha256"] or advertised is None,
                    "Same-version asset changed; manual review required")
            require(upstream_hash in {None, old["ipkHash"]["sha256"]}, "Same-version manifest hash changed")
            require(url == old["ipkUrl"], "Same-version download URL changed")
    blob = fetch(url, MAX_IPK)
    digest = verify_asset(blob, ipk, upstream_hash)
    if previous and ver == previous["manifest"]["version"]:
        require(digest == previous["manifest"]["ipkHash"]["sha256"], "Same-version content changed")
    inspect_ipk(blob, config, ver)
    manifest = {
        "id": config["id"], "title": config["title"], "version": ver,
        "type": config["type"], "appDescription": config["description"],
        "sourceUrl": "https://github.com/" + repo, "iconUri": icon,
        "rootRequired": False, "ipkUrl": url, "ipkHash": {"sha256": digest},
        "ipkSize": len(blob)
    }
    return {"id": config["id"], "title": config["title"], "description": config["description"],
            "iconUri": icon, "manifest": manifest}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Validate sources without changing files")
    args = parser.parse_args()
    configs = json.loads(CONFIG.read_text())
    ids = [c["id"] for c in configs]
    require(len(ids) == len(set(ids)) and len(ids) > 0, "Empty or duplicate application IDs")
    previous = {}
    if OUTPUT.exists():
        previous = {entry["id"]: entry for entry in json.loads(OUTPUT.read_text())["packages"]}
    entries, failures = [], []
    for app in configs:
        try:
            entry = update_app(app, previous.get(app["id"]))
            entries.append(entry)
            print(f"Verified {app['id']} {entry['manifest']['version']} ({entry['manifest']['ipkHash']['sha256']})", flush=True)
        except Exception as exc:
            failures.append(f"{app['id']}: {exc}")
            print(f"BLOCKED {failures[-1]}", file=sys.stderr, flush=True)
    require(not failures, "No catalog published; previous deployment remains. " + "; ".join(failures))
    document = {"paging": {"page": 1, "count": len(entries), "maxPage": 1, "itemsTotal": len(entries)},
                "packages": entries}
    if not args.check_only:
        write_json(OUTPUT, document)
        # One meaningful validation record per UTC day, keeping the project visibly maintained.
        write_json(OUTPUT.parent / "status.json", {"last_successful_validation_utc": dt.datetime.now(dt.timezone.utc).date().isoformat(),
                                                    "packages": {a["id"]: a["manifest"]["version"] for a in entries}})
    print(f"Validated {len(entries)} apps; " + ("no files changed" if args.check_only else f"wrote {OUTPUT}"))

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
