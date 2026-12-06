"""Offline release contract tests using synthetic Maven artifacts."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("contract", Path(__file__).with_name("release-contract.py"))
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)


class ReleaseContractTests(unittest.TestCase):
    def setUp(self):
        self.meta = contract.metadata("gradle-plugin-trivy", "io.github.pitinga.trivy", "0.1.6", "a"*40, "123")
        self.repo = "pitinga/example"
        self.run = dict(id=123, path=contract.CI_PATH, name="Gradle CI", head_sha="a"*40,
                        head_branch="main", event="push", status="completed", conclusion="success",
                        head_repository={"full_name": self.repo}, repository={"full_name": self.repo})

    def test_stable_version_only(self):
        self.assertEqual(contract.version_from("version = '0.1.6'\n"), "0.1.6")
        for text in ("version = '0.1.6-SNAPSHOT'", "version = '00.1.6'", "",
                     "version = '0.1.6'\nversion = '0.1.7'"):
            with self.assertRaises(ValueError):
                contract.version_from(text)

    def test_complete_ci_exact_commit(self):
        contract.check_ci(self.run, self.repo, "a"*40, "123")
        for key, value in (("conclusion", "failure"), ("status", "in_progress"),
                           ("head_sha", "b"*40), ("head_branch", "feature"),
                           ("event", "pull_request"), ("path", ".github/workflows/gradle.yml"),
                           ("head_repository", {"full_name": "other/fork"}), ("id", 456)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                contract.check_ci(dict(self.run, **{key: value}), self.repo, "a"*40, "123")

    def test_release_metadata_rejects_missing_and_ambiguous(self):
        release = dict(tag_name="v0.1.6", draft=False, prerelease=False,
                       body="CI run: 123\nSource commit: " + "a"*40 + "\nSHA-256: " + "b"*64)
        self.assertEqual(contract.release_metadata(release, "v0.1.6")["CI run"], "123")
        for bad in (dict(release, draft=True), dict(release, prerelease=True),
                    dict(release, tag_name="v0.1.5"), dict(release, body="legacy"),
                    dict(release, body=release["body"] + "\nCI run: 456")):
            with self.assertRaises(ValueError):
                contract.release_metadata(bad, "v0.1.6")

    def test_bundle_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            maven = root / "maven"
            version = self.meta["version"]
            name = self.meta["project"]
            plugin = self.meta["plugin"]
            def pom(group, artifact, extra=""):
                return ('<project xmlns="http://maven.apache.org/POM/4.0.0">'
                        + "<groupId>" + group + "</groupId><artifactId>" + artifact
                        + "</artifactId><version>" + version + "</version>" + extra + "</project>")
            for member in contract.members(self.meta):
                path = maven / member
                path.parent.mkdir(parents=True, exist_ok=True)
                if member.endswith(".gradle.plugin-" + version + ".pom"):
                    extra = ("<dependencies><dependency><groupId>io.github.pitinga</groupId><artifactId>"
                             + name + "</artifactId><version>" + version + "</version></dependency></dependencies>")
                    path.write_text(pom(plugin, plugin + ".gradle.plugin", extra))
                elif member.endswith(".pom"):
                    path.write_text(pom("io.github.pitinga", name))
                else:
                    with zipfile.ZipFile(path, "w") as jar:
                        jar.writestr("META-INF/gradle-plugins/" + plugin + ".properties", "implementation-class=Fixture")
                        jar.writestr(plugin.replace(".", "/") + "/plugin.properties", "version=" + version + "\n")
            out = root / "out"
            contract.package(maven, out, self.meta)
            contract.verify_bundle(out, self.meta)
            with self.assertRaises(ValueError):
                contract.verify_bundle(out, dict(self.meta, source_commit="b"*40))
            asset = out / contract.asset_name(self.meta)
            with asset.open("ab") as handle:
                handle.write(b"tampered")
            with self.assertRaises(ValueError):
                contract.verify_bundle(out, self.meta)

    def test_existing_release_checks_tag_and_ci_before_download(self):
        release = dict(tag_name="v0.1.6", draft=False, prerelease=False,
                       body="CI run: 123\nSource commit: " + "a"*40 + "\nSHA-256: " + "b"*64)
        with tempfile.TemporaryDirectory() as tmp, patch.object(contract, "tag_commit", return_value="b"*40):
            with self.assertRaisesRegex(ValueError, "Tag and release"):
                contract.verify_release(self.repo, self.meta["project"], self.meta["plugin"],
                                        "v0.1.6", release, Path(tmp))


if __name__ == "__main__":
    unittest.main()
