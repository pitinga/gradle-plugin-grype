"""Shared release contract for the Gradle scanner plugins."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET

STABLE = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
SHA = r"[0-9a-f]{40}"
HEX = r"[0-9a-f]{64}"
CI_PATH = ".github/workflows/ci.yml"
ARTIFACT = "gradle-release-bundle"
MAX_BYTES = 100 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def version_from(text):
    versions = re.findall(r"^version = '([^']+)'$", text, re.M)
    require(len(versions) == 1 and re.fullmatch(STABLE, versions[0]),
            "Expected exactly one stable version in build.gradle")
    return versions[0]


def project():
    name = Path("settings.gradle").read_text(encoding="utf-8")
    match = re.fullmatch(r"\s*rootProject\.name = '(gradle-plugin-(trivy|grype))'\s*", name)
    require(match, "Unexpected Gradle plugin project name")
    return match.group(1), "io.github.pitinga." + match.group(2)


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def api(endpoint, missing=False):
    result = subprocess.run(["gh", "api", endpoint], capture_output=True, text=True)
    if result.returncode:
        if missing and re.search(r"\(HTTP 404\)", result.stderr):
            return None
        raise ValueError("GitHub API request failed: " + endpoint)
    return json.loads(result.stdout)


def digest(path):
    require(path.is_file() and path.stat().st_size <= MAX_BYTES, "Missing or oversized asset")
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def metadata(name, plugin, version, sha, run_id):
    require(re.fullmatch(STABLE, version) and re.fullmatch(SHA, sha)
            and re.fullmatch(r"[1-9][0-9]*", str(run_id)), "Invalid release identity")
    return dict(project=name, plugin=plugin, version=version, source_commit=sha, ci_run=str(run_id))


def members(meta):
    name, plugin, version = (meta[k] for k in ("project", "plugin", "version"))
    base = "io/github/pitinga/" + name + "/" + version + "/" + name + "-" + version
    marker = plugin + ".gradle.plugin"
    marker_path = plugin.replace(".", "/") + "/" + marker + "/" + version + "/" + marker + "-" + version + ".pom"
    return {base + suffix for suffix in (".jar", "-sources.jar", "-javadoc.jar", ".pom")} | {marker_path}


def asset_name(meta):
    return meta["project"] + "-" + meta["version"] + ".zip"


def verify_pom(data, group, artifact, version):
    root = ET.fromstring(data)
    ns = {"m": "http://maven.apache.org/POM/4.0.0"}
    for key, expected in (("groupId", group), ("artifactId", artifact), ("version", version)):
        require(root.findtext("m:" + key, namespaces=ns) == expected, "POM identity mismatch: " + key)
    return root


def verify_bundle(directory, meta):
    asset = directory / asset_name(meta)
    checksum = digest(asset)
    checksum_file = directory / "SHA256SUMS.txt"
    require(checksum_file.is_file() and checksum_file.stat().st_size <= 512, "Missing or oversized checksum")
    require(checksum_file.read_text(encoding="utf-8") == checksum + "  " + asset.name + "\n",
            "Bundle checksum mismatch")
    with zipfile.ZipFile(asset) as archive:
        expected = members(meta) | {"PROVENANCE.json"}
        actual = archive.namelist()
        require(len(actual) == len(expected) and set(actual) == expected, "Unexpected bundle members")
        require(sum(i.file_size for i in archive.infolist()) <= MAX_BYTES, "Expanded bundle exceeds limit")
        require(json.loads(archive.read("PROVENANCE.json")) == meta, "Bundle provenance mismatch")
        name, plugin, version = (meta[k] for k in ("project", "plugin", "version"))
        for item in members(meta):
            if item.endswith(".gradle.plugin-" + version + ".pom"):
                pom = verify_pom(archive.read(item), plugin, plugin + ".gradle.plugin", version)
                ns = {"m": "http://maven.apache.org/POM/4.0.0"}
                deps = pom.findall("m:dependencies/m:dependency", ns)
                require(len(deps) == 1 and
                        [deps[0].findtext("m:" + k, namespaces=ns) for k in ("groupId", "artifactId", "version")]
                        == ["io.github.pitinga", name, version], "Plugin marker dependency mismatch")
            elif item.endswith(".pom"):
                verify_pom(archive.read(item), "io.github.pitinga", name, version)
            elif item.endswith("/" + name + "-" + version + ".jar"):
                import io
                with zipfile.ZipFile(io.BytesIO(archive.read(item))) as jar:
                    descriptor = "META-INF/gradle-plugins/" + plugin + ".properties"
                    suffix = plugin.rsplit(".", 1)[1]
                    implementation = plugin + "." + suffix.capitalize() + "Plugin"
                    resource = plugin.replace(".", "/") + "/plugin.properties"
                    for required in (descriptor, resource, implementation.replace(".", "/") + ".class"):
                        require(jar.namelist().count(required) == 1, "Missing or duplicate JAR member: " + required)
                    require(sum(info.file_size for info in jar.infolist()) <= MAX_BYTES,
                            "Expanded implementation JAR exceeds limit")
                    def properties(path):
                        return [line.strip() for line in jar.read(path).decode("utf-8").splitlines()
                                if line.strip() and not line.lstrip().startswith(("#", "!"))]
                    # Gradle generates additional feature declarations for plugins
                    # declaring configuration-cache and isolated-projects support.
                    allowed = {"implementation-class": implementation,
                               "compatibility.feature.configuration-cache": "DECLARED_SUPPORTED",
                               "compatibility.feature.isolated-projects": "DECLARED_SUPPORTED"}
                    actual = {}
                    for line in properties(descriptor):
                        key, separator, value = line.partition("=")
                        require(separator and key not in actual and key in allowed
                                and value == allowed[key], "Plugin implementation descriptor mismatch: " + key[:80])
                        actual[key] = value
                    require(actual.get("implementation-class") == implementation,
                            "Plugin implementation descriptor mismatch")
                    require(properties(resource) == ["version=" + version], "Embedded version mismatch")
    return checksum


def package(maven, directory, meta):
    directory.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(directory / asset_name(meta), "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for member in sorted(members(meta)):
            source = maven / member
            require(source.is_file() and source.stat().st_size <= MAX_BYTES, "Missing or oversized Maven artifact: " + member)
            archive.write(source, member)
        archive.writestr("PROVENANCE.json", json.dumps(meta, sort_keys=True) + "\n")
    asset = directory / asset_name(meta)
    (directory / "SHA256SUMS.txt").write_text(digest(asset) + "  " + asset.name + "\n", encoding="utf-8")
    verify_bundle(directory, meta)


def check_ci(run, repo, sha, run_id):
    require(str(run.get("id")) == str(run_id) and run.get("path") == CI_PATH
            and run.get("name") == "Gradle CI" and run.get("head_sha") == sha
            and run.get("head_branch") == "main" and run.get("event") in ("push", "workflow_dispatch")
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and (run.get("head_repository") or {}).get("full_name") == repo
            and (run.get("repository") or {}).get("full_name") == repo,
            "Release requires a successful complete Gradle CI run for the exact main commit")


def release_metadata(release, tag):
    require(release.get("tag_name") == tag and release.get("draft") is False
            and release.get("prerelease") is False, "Expected a stable published release")
    body = release.get("body") or ""
    fields = {}
    for label, pattern in (("Source commit", SHA), ("CI run", r"[1-9][0-9]*"), ("SHA-256", HEX)):
        hits = re.findall(r"^" + label + r": (.+)$", body, re.M)
        require(len(hits) == 1 and re.fullmatch(pattern, hits[0]),
                "Release lacks verified provenance: " + label)
        fields[label] = hits[0]
    return fields


def tag_commit(repo, tag, missing=False):
    ref = api("repos/" + repo + "/git/ref/tags/" + tag, missing=missing)
    if ref is None:
        return None
    subprocess.check_call(["git", "fetch", "--no-tags", "origin", "refs/tags/" + tag + ":refs/tags/" + tag])
    require(command("git", "cat-file", "-t", "refs/tags/" + tag) == "tag", "Expected an annotated immutable tag")
    return command("git", "rev-parse", "refs/tags/" + tag + "^{commit}")


def verify_release(repo, name, plugin, tag, release, directory):
    require(re.fullmatch("v" + STABLE, tag), "Expected a stable release tag")
    fields = release_metadata(release, tag)
    sha = fields["Source commit"]
    require(tag_commit(repo, tag) == sha, "Tag and release source commit differ")
    require(version_from(command("git", "show", sha + ":build.gradle")) == tag[1:], "Tag and build version differ")
    changelog_section(command("git", "show", sha + ":CHANGELOG.md"), tag[1:])
    require(subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"]).returncode == 0,
            "Release commit is not in the selected main history")
    meta = metadata(name, plugin, tag[1:], sha, fields["CI run"])
    check_ci(api("repos/" + repo + "/actions/runs/" + meta["ci_run"]), repo, sha, meta["ci_run"])
    assets = release.get("assets", [])
    require(sorted(a["name"] for a in assets) == sorted([asset_name(meta), "SHA256SUMS.txt"]),
            "Unexpected release asset list")
    subprocess.check_call(["gh", "release", "download", tag, "--repo", repo,
                           "--pattern", asset_name(meta), "--pattern", "SHA256SUMS.txt", "--dir", str(directory)])
    checksum = verify_bundle(directory, meta)
    require(checksum == fields["SHA-256"], "Release notes checksum mismatch")
    for item in assets:
        expected = "sha256:" + digest(directory / item["name"])
        require(item.get("digest") == expected, "GitHub asset digest mismatch")
    return meta


def changelog_section(text, version):
    pattern = r"(?m)^## " + re.escape(version) + r"(?:[ \t][^\r\n]*)?$"
    matches = list(re.finditer(pattern, text))
    require(len(matches) == 1, "Expected exactly one changelog entry for the stable version")
    rest = text[matches[0].end():]
    section = re.split(r"(?m)^#{1,2}[ \t]+", rest, maxsplit=1)[0].strip()
    require(section, "Current changelog entry is empty")
    return section


def notes_for(meta, checksum):
    section = changelog_section(Path("CHANGELOG.md").read_text(encoding="utf-8"), meta["version"])
    return (section + "\n\nCI run: " + meta["ci_run"] + "\nSource commit: "
            + meta["source_commit"] + "\nSHA-256: " + checksum
            + "\n\nGradle Plugin Portal publication is independent and was not performed.\n")


def create_release(repo, name, plugin, version, run_id):
    sha = command("git", "rev-parse", "HEAD")
    main = lambda: api("repos/" + repo + "/git/ref/heads/main")["object"]["sha"]
    if main() != sha:
        print("Superseded main commit; release skipped")
        return
    check_ci(api("repos/" + repo + "/actions/runs/" + run_id), repo, sha, run_id)
    meta = metadata(name, plugin, version, sha, run_id)
    tag = "v" + version
    existing = api("repos/" + repo + "/releases/tags/" + tag, missing=True)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        if existing is not None:
            prior = verify_release(repo, name, plugin, tag, existing, directory)
            require(subprocess.run(["git", "diff", "--quiet", prior["source_commit"], sha, "--",
                                    "src/main", "build.gradle", "settings.gradle"]).returncode == 0,
                    "Published version has changed plugin sources; increment the version")
            print("Existing release verified; no tag or asset changes")
            return
        subprocess.check_call(["gh", "run", "download", run_id, "--repo", repo,
                               "--name", ARTIFACT, "--dir", str(directory)])
        checksum = verify_bundle(directory, meta)
        notes = notes_for(meta, checksum)
        require(main() == sha, "Main changed; release refused")
        previous = tag_commit(repo, tag, missing=True)
        if previous is None:
            subprocess.check_call(["git", "config", "user.name", "github-actions[bot]"])
            subprocess.check_call(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"])
            subprocess.check_call(["git", "tag", "-a", tag, "-m", name + " " + tag, sha])
            subprocess.check_call(["git", "push", "origin", "refs/tags/" + tag])
        else:
            require(previous == sha, "Existing tag points to another commit; never move tags")
        require(main() == sha, "Main changed; release refused")
        note_file = directory / "release-notes.md"
        note_file.write_text(notes, encoding="utf-8")
        subprocess.check_call(["gh", "release", "create", tag, str(directory / asset_name(meta)),
                               str(directory / "SHA256SUMS.txt"), "--repo", repo, "--verify-tag",
                               "--title", name + " " + tag, "--notes-file", str(note_file)])
        print("Created CI-approved GitHub release " + tag)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("version")
    pack = sub.add_parser("package")
    pack.add_argument("maven", type=Path)
    pack.add_argument("directory", type=Path)
    release = sub.add_parser("release")
    release.add_argument("run_id")
    portal = sub.add_parser("portal")
    portal.add_argument("tag")
    args = parser.parse_args()
    name, plugin = project()
    version = version_from(Path("build.gradle").read_text(encoding="utf-8"))
    if args.action == "version":
        print(version)
    elif args.action == "package":
        meta = metadata(name, plugin, version, os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"])
        package(args.maven, args.directory, meta)
    elif args.action == "release":
        require(re.fullmatch(r"[1-9][0-9]*", args.run_id), "Invalid approved run ID")
        create_release(os.environ["GITHUB_REPOSITORY"], name, plugin, version, args.run_id)
    elif args.action == "portal":
        repo = os.environ["GITHUB_REPOSITORY"]
        require(re.fullmatch("v" + STABLE, args.tag), "Expected a stable release tag")
        with tempfile.TemporaryDirectory() as tmp:
            meta = verify_release(repo, name, plugin, args.tag,
                                  api("repos/" + repo + "/releases/tags/" + args.tag), Path(tmp))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write("source_sha=" + meta["source_commit"] + "\nversion=" + meta["version"] + "\n")
        print("Verified release " + args.tag + " from " + meta["source_commit"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError, zipfile.BadZipFile) as error:
        raise SystemExit(str(error))
