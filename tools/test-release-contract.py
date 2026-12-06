"""Offline release contract tests using synthetic Maven artifacts."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch, Mock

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
        self.bundle_fixture()

    def test_grype_bundle_and_descriptor(self):
        self.meta = contract.metadata("gradle-plugin-grype", "io.github.pitinga.grype", "0.1.1", "a"*40, "123")
        self.bundle_fixture(implementation="io.github.pitinga.grype.GrypePlugin")
        self.bundle_fixture(implementation="io.github.pitinga.grype.GrypePlugin",
                            descriptor="implementation-class=io.github.pitinga.trivy.TrivyPlugin", invalid=True)

    def bundle_fixture(self, descriptor=None, marker_group="io.github.pitinga", embedded_version=None, invalid=False,
                       implementation="io.github.pitinga.trivy.TrivyPlugin"):
        if descriptor is None:
            descriptor = ("implementation-class=" + implementation + "\n"
                          "compatibility.feature.configuration-cache=DECLARED_SUPPORTED\n"
                          "compatibility.feature.isolated-projects=DECLARED_SUPPORTED\n")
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
                    extra = ("<dependencies><dependency><groupId>" + marker_group + "</groupId><artifactId>"
                             + name + "</artifactId><version>" + version + "</version></dependency></dependencies>")
                    path.write_text(pom(plugin, plugin + ".gradle.plugin", extra))
                elif member.endswith(".pom"):
                    path.write_text(pom("io.github.pitinga", name))
                else:
                    with zipfile.ZipFile(path, "w") as jar:
                        jar.writestr("META-INF/gradle-plugins/" + plugin + ".properties", descriptor)
                        jar.writestr(implementation.replace(".", "/") + ".class", b"fixture")
                        jar.writestr(plugin.replace(".", "/") + "/plugin.properties", "version=" + (embedded_version or version) + "\n")
            out = root / "out"
            if invalid:
                with self.assertRaises(ValueError):
                    contract.package(maven, out, self.meta)
                return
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

    def test_reject_wrong_duplicate_or_missing_descriptor(self):
        for value in ("implementation-class=Fixture", "", "implementation-class=io.github.pitinga.trivy.TrivyPlugin\nimplementation-class=Other"):
            with self.subTest(value=value):
                self.bundle_fixture(descriptor=value, invalid=True)

    def test_reject_unexpected_or_duplicate_compatibility_properties(self):
        prefix = "implementation-class=io.github.pitinga.trivy.TrivyPlugin\n"
        for extra in ("compatibility.feature.configuration-cache=WRONG",
                      "compatibility.feature.isolated-projects=DECLARED_SUPPORTED\ncompatibility.feature.isolated-projects=DECLARED_SUPPORTED",
                      "unrecognized=fixture"):
            self.bundle_fixture(descriptor=prefix + extra, invalid=True)

    def test_reject_marker_and_embedded_version_mismatch(self):
        self.bundle_fixture(marker_group="other", invalid=True)
        self.bundle_fixture(embedded_version="0.1.5", invalid=True)

    def test_changelog_section(self):
        self.assertEqual(contract.changelog_section("# Changelog\n\n## 0.1.6\n\n- Fix\n\n## 0.1.5\nOld", "0.1.6"), "- Fix")
        for value in ("## 0.1.5\nOld", "## 0.1.6\n\n## 0.1.5\nOld",
                      "## 0.1.6\nFix\n## 0.1.6\nAgain"):
            with self.assertRaises(ValueError):
                contract.changelog_section(value, "0.1.6")

    def test_existing_release_positive_and_negative_paths(self):
        release = dict(tag_name="v0.1.6", draft=False, prerelease=False,
                       body="CI run: 123\nSource commit: " + "a"*40 + "\nSHA-256: " + "b"*64,
                       assets=[{"name": contract.asset_name(self.meta), "digest": "sha256:" + "b"*64},
                               {"name": "SHA256SUMS.txt", "digest": "sha256:" + "b"*64}])
        def git(*args):
            if args[-1].endswith(":build.gradle"):
                return "version = '0.1.6'"
            return "## 0.1.6\n- Fix"
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(contract, "tag_commit", return_value="a"*40), \
                patch.object(contract, "command", side_effect=git) as cmd, \
                patch.object(contract.subprocess, "run", return_value=Mock(returncode=0)) as proc, \
                patch.object(contract, "api", return_value=self.run) as api, \
                patch.object(contract.subprocess, "check_call") as call, \
                patch.object(contract, "verify_bundle", return_value="b"*64), \
                patch.object(contract, "digest", return_value="b"*64):
            verify = lambda value: contract.verify_release(self.repo, self.meta["project"], self.meta["plugin"],
                                                           "v0.1.6", value, Path(tmp))
            self.assertEqual(verify(release), self.meta)
            for assets in ([], release["assets"][:1], release["assets"] + [{"name": "extra"}],
                           [dict(release["assets"][0], digest="sha256:" + "c"*64), release["assets"][1]]):
                with self.assertRaises(ValueError):
                    verify(dict(release, assets=assets))
            proc.return_value = Mock(returncode=1)
            with self.assertRaisesRegex(ValueError, "not in the selected main history"):
                verify(release)
            proc.return_value = Mock(returncode=0)
            api.return_value = dict(self.run, conclusion="failure")
            with self.assertRaises(ValueError):
                verify(release)
            api.return_value = self.run
            cmd.side_effect = lambda *args: "version = '0.1.6'" if args[-1].endswith(":build.gradle") else "## 0.1.5\nOld"
            with self.assertRaisesRegex(ValueError, "changelog"):
                verify(release)

    def test_tag_type_must_be_annotated(self):
        with patch.object(contract, "api", return_value={"object": {"sha": "a"*40}}), \
                patch.object(contract.subprocess, "check_call"), \
                patch.object(contract, "command", side_effect=["tag", "a"*40]):
            self.assertEqual(contract.tag_commit(self.repo, "v0.1.6"), "a"*40)
        with patch.object(contract, "api", return_value={"object": {"sha": "a"*40}}), \
                patch.object(contract.subprocess, "check_call"), \
                patch.object(contract, "command", return_value="commit"):
            with self.assertRaisesRegex(ValueError, "annotated"):
                contract.tag_commit(self.repo, "v0.1.6")

    def test_existing_release_never_overwritten(self):
        main = {"object": {"sha": "a"*40}}
        with patch.object(contract, "command", return_value="a"*40), \
                patch.object(contract, "api", side_effect=[main, self.run, {"tag_name": "v0.1.6"}]), \
                patch.object(contract, "verify_release", return_value=self.meta), \
                patch.object(contract.subprocess, "run", return_value=Mock(returncode=0)) as proc, \
                patch.object(contract.subprocess, "check_call") as call:
            contract.create_release(self.repo, self.meta["project"], self.meta["plugin"], "0.1.6", "123")
            call.assert_not_called()
            self.assertEqual(proc.call_count, 1)
        with patch.object(contract, "command", return_value="a"*40), \
                patch.object(contract, "api", side_effect=[main, self.run, {"tag_name": "v0.1.6"}]), \
                patch.object(contract, "verify_release", return_value=self.meta), \
                patch.object(contract.subprocess, "run", return_value=Mock(returncode=1)), \
                patch.object(contract.subprocess, "check_call") as call:
            with self.assertRaisesRegex(ValueError, "changed plugin sources"):
                contract.create_release(self.repo, self.meta["project"], self.meta["plugin"], "0.1.6", "123")
            call.assert_not_called()

    def test_new_release_refuses_main_or_tag_race(self):
        main = {"object": {"sha": "a"*40}}
        moved = {"object": {"sha": "b"*40}}
        for responses, tag, expected in (
                ([main, self.run, None, moved], None, "Main changed"),
                ([main, self.run, None, main], "b"*40, "Existing tag")):
            with patch.object(contract, "command", return_value="a"*40), \
                    patch.object(contract, "api", side_effect=responses), \
                    patch.object(contract, "verify_bundle", return_value="b"*64), \
                    patch.object(contract, "notes_for", return_value="notes"), \
                    patch.object(contract, "tag_commit", return_value=tag), \
                    patch.object(contract.subprocess, "check_call") as call:
                with self.assertRaisesRegex(ValueError, expected):
                    contract.create_release(self.repo, self.meta["project"], self.meta["plugin"], "0.1.6", "123")
                self.assertEqual(call.call_count, 1)
                self.assertEqual(call.call_args.args[0][:3], ["gh", "run", "download"])

    def test_new_release_uses_existing_matching_tag_and_ci_asset(self):
        main = {"object": {"sha": "a"*40}}
        with patch.object(contract, "command", return_value="a"*40), \
                patch.object(contract, "api", side_effect=[main, self.run, None, main, main]), \
                patch.object(contract, "verify_bundle", return_value="b"*64), \
                patch.object(contract, "notes_for", return_value="notes"), \
                patch.object(contract, "tag_commit", return_value="a"*40), \
                patch.object(contract.subprocess, "check_call") as call:
            contract.create_release(self.repo, self.meta["project"], self.meta["plugin"], "0.1.6", "123")
            self.assertEqual(call.call_count, 2)
            self.assertEqual(call.call_args.args[0][:3], ["gh", "release", "create"])


if __name__ == "__main__":
    unittest.main()
