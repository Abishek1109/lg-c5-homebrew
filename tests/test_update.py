import importlib.util
import io
import json
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("update", Path(__file__).resolve().parents[1] / "scripts" / "update.py")
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)

def tar_blob(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, contents in files.items():
            item = tarfile.TarInfo(name)
            item.size = len(contents)
            tar.addfile(item, io.BytesIO(contents))
    return out.getvalue()

def ipk(id="org.test.app", ver="1.2.3", architecture="arm", info_id=None):
    control = f"Package: {id}\nVersion: {ver}\nArchitecture: {architecture}\n".encode()
    app = json.dumps({"id": info_id or id, "version": ver, "type": "native"}).encode()
    parts = {
        "debian-binary": b"2.0\n",
        "control.tar.gz": tar_blob({"./control": control}),
        "data.tar.gz": tar_blob({f"./usr/palm/applications/{id}/appinfo.json": app})
    }
    out = bytearray(b"!<arch>\n")
    for name, data in parts.items():
        out += f"{name+'/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode()
        out += data + (b"\n" if len(data) % 2 else b"")
    return bytes(out)

class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.config = {"id":"org.test.app","architecture":"arm","type":"native"}

    def test_valid_ipk(self):
        self.assertEqual(u.inspect_ipk(ipk(), self.config,"1.2.3")["id"], "org.test.app")

    def test_wrong_id(self):
        with self.assertRaisesRegex(ValueError,"ID changed"):
            u.inspect_ipk(ipk(info_id="org.other.app"), self.config,"1.2.3")

    def test_wrong_version(self):
        with self.assertRaisesRegex(ValueError,"version differs"):
            u.inspect_ipk(ipk(ver="1.2.2"), self.config,"1.2.3")

    def test_wrong_architecture(self):
        with self.assertRaisesRegex(ValueError,"architecture changed"):
            u.inspect_ipk(ipk(architecture="all"), self.config,"1.2.3")

    def test_checksum_mismatch(self):
        data = b"abc"
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            u.verify_asset(data,{"size":3,"digest":"sha256:"+"0"*64})

    def test_no_checksum(self):
        with self.assertRaisesRegex(ValueError,"No independent"):
            u.verify_asset(b"abc",{"size":3})

    def test_duplicate_release_assets(self):
        a = {"name":"x.ipk","state":"uploaded"}
        with self.assertRaises(ValueError):
            u.select_asset({"assets":[a,a]},"x.ipk")

    def test_tag_and_downgrade(self):
        self.assertLess(u.version("1.2.9"),u.version("1.10.0"))
        with self.assertRaises(ValueError):
            u.version("1.2.3-rc1")

    def test_prerelease_block(self):
        cfg = {"repo":"owner/repo"}
        with patch.object(u,"fetch",return_value=json.dumps({"draft":False,"prerelease":True}).encode()):
            with self.assertRaisesRegex(ValueError,"not stable"):
                u.update_app(cfg)

    def test_same_version_republish_block(self):
        cfg = {"id":"org.test.app","repo":"owner/repo","tagPattern":r"v?(\d+\.\d+\.\d+)","minimumVersion":"1.0.0","reviewAboveMajor":1,"asset":"org.test.app_{version}_arm.ipk","icon":"https://raw.githubusercontent.com/owner/repo/main/icon.png"}
        a = {"name":"org.test.app_1.2.3_arm.ipk","state":"uploaded","browser_download_url":"https://github.com/owner/repo/releases/download/v1.2.3/org.test.app_1.2.3_arm.ipk","size":100,"digest":"sha256:"+"0"*64}
        release = {"draft":False,"prerelease":False,"tag_name":"v1.2.3","assets":[a]}
        old = {"manifest":{"version":"1.2.3","ipkHash":{"sha256":"1"*64},"ipkUrl":a["browser_download_url"]}}
        with patch.object(u,"fetch",return_value=json.dumps(release).encode()):
            with self.assertRaisesRegex(ValueError,"Same-version asset changed"):
                u.update_app(cfg,old)

if __name__ == "__main__":
    unittest.main()
