import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from constants import APP_VERSION
from scripts import conferir_pacotes as packages
from scripts import procedencia, release


class OriginTests(unittest.TestCase):
    def setUp(self):
        self.tag = "v" + APP_VERSION
        self.sha = "a" * 40
        self.env = {
            "GITHUB_REPOSITORY": release.SOURCE,
            "GITHUB_REF": "refs/tags/" + self.tag,
            "GITHUB_REF_NAME": self.tag,
            "GITHUB_REF_PROTECTED": "true",
            "GITHUB_SHA": self.sha,
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "RUN_ID": "123",
        }
        self.tag_ref = f"git/ref/tags/{self.tag}"
        self.run = {
            "id": 123,
            "path": ".github/workflows/build_and_release.yml",
            "repository": {"full_name": release.SOURCE},
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "head_branch": self.tag,
            "head_sha": self.sha,
        }
        self.data = {
            self.tag_ref: {"object": {"type": "commit", "sha": self.sha}},
            "branches/main": {"protected": True, "commit": {"sha": self.sha}},
            "actions/runs/123": self.run,
        }
        self.enterContext(patch.object(release, "check_channel"))
        self.api = self.enterContext(patch.object(procedencia, "api", side_effect=self.data.__getitem__))

    def test_tag_build_needs_no_manual_run(self):
        procedencia.check(dict(self.env, GITHUB_EVENT_NAME="push", RUN_ID=""))
        self.assertEqual(self.api.call_count, 2)

    def test_manual_run_for_same_tag_and_commit(self):
        procedencia.check(self.env)
        self.api.assert_called_with("actions/runs/123")

    def test_annotated_tag_and_advanced_main(self):
        tagsha = "b" * 40
        head = "c" * 40
        self.data["git/tags/" + tagsha] = self.data[self.tag_ref]
        self.data[self.tag_ref] = {"object": {"type": "tag", "sha": tagsha}}
        self.data["branches/main"]["commit"]["sha"] = head
        comparison = f"compare/{self.sha}...{head}"
        self.data[comparison] = {"status": "ahead"}
        procedencia.check(self.env)
        for status in ("diverged", "behind"):
            self.data[comparison]["status"] = status
            with self.assertRaises(ValueError):
                procedencia.check(self.env)

    def test_wrong_reference_fails_before_api(self):
        for field, value in (
            ("GITHUB_REPOSITORY", release.PUBLIC),
            ("GITHUB_REF", "refs/heads/" + self.tag),
            ("GITHUB_REF_PROTECTED", "false"),
            ("GITHUB_SHA", "incompleto"),
            ("GITHUB_EVENT_NAME", "pull_request"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                procedencia.check({**self.env, field: value})
        self.api.assert_not_called()

    def test_main_unprotected_or_tag_moved(self):
        self.data["branches/main"]["protected"] = False
        with self.assertRaises(ValueError):
            procedencia.check(self.env)
        self.data["branches/main"]["protected"] = True
        self.data[self.tag_ref]["object"]["sha"] = "f" * 40
        with self.assertRaises(ValueError):
            procedencia.check(self.env)

    def test_reject_another_run_or_rehearsal(self):
        for key, value in (
            ("id", 999),
            ("path", ".github/workflows/validar_distribuicao.yml"),
            ("event", "workflow_dispatch"),
            ("status", "in_progress"),
            ("conclusion", "failure"),
            ("head_branch", "main"),
            ("head_sha", "d" * 40),
            ("repository", {"full_name": release.PUBLIC}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.data["actions/runs/123"] = {**self.run, key: value}
                procedencia.check(self.env)
        for number in ("0", "12.3", "", "1/2", "1" * 21):
            with self.assertRaises(ValueError):
                procedencia.check(dict(self.env, RUN_ID=number))


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.linux = self.root / packages.LINUX
        self.binary = self.root / packages.ELF
        self.data = b"fixture"
        self.sums = (hashlib.sha256(self.data).hexdigest() + "  " + packages.ELF + "\n").encode()

    def write_tar(self, entries):
        with tarfile.open(self.linux, "w:gz") as archive:
            for name, content in entries:
                item = tarfile.TarInfo(name)
                if content is None:
                    item.type = tarfile.SYMTYPE
                    item.linkname = "outro"
                    archive.addfile(item)
                else:
                    item.size = len(content)
                    archive.addfile(item, io.BytesIO(content))

    def test_valid_internal_checksum(self):
        self.write_tar([("SHA256SUMS", self.sums), (packages.ELF, self.data)])
        packages.read_linux(self.linux, self.binary)
        self.assertEqual(self.binary.read_bytes(), self.data)

    def test_reject_missing_changed_extra_duplicate_or_link(self):
        exe, sums = (packages.ELF, self.data), ("SHA256SUMS", self.sums)
        for entries in (
            [sums],
            [exe],
            [exe, ("SHA256SUMS", b"incorreto")],
            [exe, exe, sums],
            [exe, sums, ("../extra", b"item")],
            [exe, ("SHA256SUMS", None)],
            [exe, ("SHA256SUMS", b"a" * 129)],
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.write_tar(entries)
                packages.read_linux(self.linux, self.binary)
            self.binary.unlink(missing_ok=True)

    def test_extra_package_fails_without_creating_output(self):
        for name in (*release.PACKAGES, "chave.pem"):
            (self.root / name).write_bytes(b"fixture")
        output = self.root / "out"
        with self.assertRaises(ValueError):
            packages.review(self.root, self.root, output)
        self.assertFalse(output.exists())

    def test_wrong_report_fails_before_reading_binary(self):
        self.binary.write_bytes(b"fixture")
        path = self.root / "inventario.json"
        path.write_text(json.dumps({"arquivo": self.binary.name, "sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "outro executável"):
            packages.verify_inventory(self.binary, path)
