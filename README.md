# Gradle Grype Plugin

Current development version 0.1.1. Based on gradle-plugin-trivy for architecture, installation and CI; the Grype CLI is the source of truth for flags. Native kebab-case names are converted mechanically to camelCase for Gradle, without semantic aliases.

```groovy
plugins {
    id 'java'
    id 'io.github.pitinga.grype' version '0.1.1'
}
grype {
    grypeVersion = 'latest'
    autoInstall = true
    preferInstalled = true
    output = 'json'
    file = 'build/reports/grype.json'
    onlyFixed = true
    failOn = 'high'
    sortBy = 'severity'
    byCve = true
    exclude = ['./build/tmp/**']
}
```

Configure options directly with Groovy assignments, not an options map. Strings are forwarded verbatim, lists repeat the native flag, booleans use --flag=true/false, and verbose is a count. Unspecified properties are omitted so Grype retains its native defaults. The scanner validates options and values.

```powershell
.\gradlew grypeInstall
.\gradlew grype "-Pgrype.output=json" "-Pgrype.file=build/reports/grype.json"
.\gradlew grype "-Pgrype.target=dir:." "-Pgrype.onlyFixed=true"
.\gradlew grype "-Pgrype.target=registry:alpine:3.20" "-Pgrype.failOn=high"
.\gradlew grype "-Pgrype.command=db status" "-Pgrype.output=json"
.\gradlew grype "-Pgrype.command=db search" "-Pgrype.vuln=CVE-2021-44228"
```

Use `output = ['table', 'json=build/reports/grype.json']` for multiple native outputs. Use `command = ['db','diff']`, `arguments = ['old.db','new.db']` for subcommands with positional arguments. Without target or command, the plugin builds bootJar or jar and scans it as file:. Native --help/--version skip packaging. Native prefixes, output formats and flags are not rewritten.

## Console and report files

The plugin captures stdout and stderr separately, prints native console output before diagnostics, strips terminal escape sequences from plain console text, and routes diagnostics by severity. Explicit single JSON console output is indented (up to 8 MiB); larger or mixed-format output remains unformatted. Native report files are not reformatted or re-encoded. The plugin confirms explicit report destinations after successful scans or severity-gate failures. No terminal encoding changes or new scanner flags are required.

## Plugin properties and defaults

| Property | Type | Default | Behavior |
|---|---|---|---|
| grypeVersion | String | `latest` | Requested download version; pin for reproducible scans. |
| autoInstall | boolean | `true` | Allow verified download when required. |
| preferInstalled | boolean | `true` | Prefer an executable on PATH; a pinned version must match its reported CLI version, otherwise use the managed cache/download. With `latest`, retain PATH precedence. |
| target | String | `''` | Without target or command, build and scan bootJar or jar. |
| command | List | `[]` | Native subcommand tokens. |
| arguments | List | `[]` | Additional positional arguments. |
| environment | Map | `[:]` | Additional environment variables for the native process. |

Native CLI properties accept native values and default to unset (null); omission preserves the native CLI, environment and configuration defaults. The plugin forwards explicit false and zero. Future flags may be supplied with the documented option method.

## Native CLI properties

| Gradle property | Grype long flag | Plugin default |
|---|---|---|
| `addCpesIfNone` | `--add-cpes-if-none` | unset |
| `all` | `--all` (config locations) | unset |
| `byCve` | `--by-cve` | unset |
| `config` | `--config` | unset |
| `distro` | `--distro` | unset |
| `exclude` | `--exclude` | unset |
| `failOn` | `--fail-on` | unset |
| `file` | `--file` | unset |
| `from` | `--from` | unset |
| `help` | `--help` | unset |
| `ignoreStates` | `--ignore-states` | unset |
| `name` | `--name` | unset |
| `onlyFixed` | `--only-fixed` | unset |
| `onlyNotfixed` | `--only-notfixed` | unset |
| `output` | `--output` | unset |
| `platform` | `--platform` | unset |
| `profile` | `--profile` | unset |
| `quiet` | `--quiet` | unset |
| `scope` | `--scope` | unset |
| `showSuppressed` | `--show-suppressed` | unset |
| `sortBy` | `--sort-by` | unset |
| `template` | `--template` | unset |
| `verbose` | `--verbose` | unset |
| `version` | `--version` | unset |
| `vex` | `--vex` | unset |
| `load` | `--load` (config) | unset |
| `packages` | `--packages` | unset |
| `vulns` | `--vulns` | unset |
| `broadCpeMatching` | `--broad-cpe-matching` | unset |
| `ecosystem` | `--ecosystem` | unset |
| `fixedState` | `--fixed-state` | unset |
| `limit` | `--limit` | unset |
| `modifiedAfter` | `--modified-after` | unset |
| `pkg` | `--pkg` | unset |
| `provider` | `--provider` | unset |
| `publishedAfter` | `--published-after` | unset |
| `vuln` | `--vuln` | unset |
| `id` | `--id` (explain; requires Grype JSON on stdin) | unset |

Reference: https://oss.anchore.com/docs/reference/grype/cli/ (documented 0.119.0; CI exercises 0.122.0). Future flags can be set through `option('futureGrypeOption', value)` or `-Pgrype.futureGrypeOption=value` without a plugin update. For repeated CLI properties pass a JSON array as the value. Native config/environment may be set through config, profile and environment (e.g. GRYPE_DB_AUTO_UPDATE); these are not aliases for CLI flags. Plugin-only provisioning properties are configured at the same level as native flags: `grypeVersion` (default `latest`), `autoInstall` (default `true`), and `preferInstalled` (default `true`). They are never forwarded to Grype. `version` remains the native boolean `--version` flag. Override provisioning with `-Pgrype.grypeVersion=0.122.0`, `-Pgrype.autoInstall=false`, or `-Pgrype.preferInstalled=false`. With `preferInstalled=true` and a pinned version, a binary on PATH is accepted only when its reported version matches. A mismatch or unverifiable version falls back to the managed cache/download. For `latest`, PATH precedence remains unchanged.

See [local test configuration](docs/LOCAL-TEST.md) for every scan setting and independent database command examples. The CI also checks the actual executable's help and command-specific parser acceptance for flag drift, with an invalid-flag negative control.

Build locally: gradle clean test validatePlugins publishToMavenLocal. Installation verifies SHA-256 and caches in Gradle user home/grype, falling back to project .gradle/grype on permission errors. Native Grype exit codes are preserved as Gradle failures (including 2). Standalone Syft generation and piping JSON into the explain subcommand are not included. The GitHub release and Gradle Plugin Portal publication are independent; use includeBuild or Maven Local until the version is available on the Portal. Publication requires stable version and validated CI.
