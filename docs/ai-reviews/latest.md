# Project Review

- Reviewed commit: 6e894cef4ae52619007a5773a663e03519314e25
- Generated (UTC): 2026-12-05T15:31:37+00:00
- [Workflow run](https://github.com/pitinga/gradle-plugin-grype/actions/runs/47536559736)
- Copilot CLI: GitHub Copilot CLI 1.0.121. Run 'copilot update' to check for updates.
- Method: static, read-only AI review; findings require human verification.
- Format validation: warnings (see workflow log); the AI response is retained.

I’ll inventory the repository and locate the required context, architecture, build, and CI documents first; then I’ll inspect the implementation and tests against those contracts.

The project is a compact Groovy Gradle plugin, and the declared review scope aligns with the full source/test set plus release and CI automation. I’m now reading those files and the remaining project guidance before evaluating concrete behavior.

The implementation includes the full installer, task pipeline, tests, and CI definitions; two concrete risks stand out for closer verification: download memory use and the extraction timeout path. I’m checking exact source locations and remaining packaging/automation details so the final report can distinguish defects from optional hardening.

# Static Review: Gradle Grype Plugin

## Executive summary

The plugin’s implementation generally follows its documented architecture: it delegates scanning to the native Grype CLI, exposes camelCase DSL properties, verifies downloaded archives against SHA-256 checksums, and keeps report presentation separate from native report files. The repository also has useful contract, TestKit, real-CLI, Windows/Linux, and isolated-project CI coverage.

Two confirmed installer defects merit attention: the archive download can consume excessive heap, and the extraction timeout does not actually bound a hung `tar` process. CI dependency pinning and download provenance offer additional hardening opportunities.

## Scope and methodology

I inspected the project context and guidance, README, contributing and release documentation, Gradle build and settings, all plugin source modules and tests, documentation and language-check tools, PowerShell test scripts, and all GitHub Actions workflows. I ignored generated dependencies and binary assets. This was static inspection only: I did not run tests, use external services, or verify behavior against a live Grype release.

## Findings

### Medium — Extraction timeout is ineffective

**Confidence: High** · `src/main/groovy/io/github/pitinga/grype/GrypeInstaller.groovy:176–178`

`extractBinary` calls `process.inputStream.getText('UTF-8')` before `process.waitFor(120, TimeUnit.SECONDS)`. Reading the stream to EOF blocks until the subprocess exits, so the 120-second timeout is never reached if `tar` hangs.

**Impact:** An installation can block the Gradle invocation indefinitely despite the apparent timeout and forcible-termination handling.

**Recommendation:** Drain output without blocking the timeout path—for example, redirect it to a temporary file or drain it concurrently—then enforce the deadline and terminate the process on expiry.

**Regression test:** Run extraction against a controlled `tar` substitute that remains alive without closing its output; assert the installer fails within the deadline and terminates the child process.

### Medium — Archive download buffers up to 1 GiB in heap

**Confidence: High** · `GrypeInstaller.groovy:30, 115, 285–320`

The archive limit is 1 GiB, but `fetch` accumulates the response in a `ByteArrayOutputStream`, returns a copy via `toByteArray()`, and then `Files.write` writes that array to disk. A sufficiently large accepted response therefore requires multiple large in-memory buffers.

**Impact:** A large or compromised release asset can exhaust the Gradle daemon’s heap and disrupt the build; the configured limit does not make the download memory-safe.

**Recommendation:** Stream the response into the staging archive while enforcing the byte limit, then hash the staged file. Keep only the small checksum and metadata responses in memory.

**Regression test:** Exercise streaming with a response exceeding the configured limit and assert it is rejected and cleaned up; also verify an in-limit archive is written and hashed without buffering its full contents.

## Architecture and repository assessment

The task split between plugin registration, shared task behavior, installation, argument mapping, and scan/report handling is clear. Native options are forwarded rather than reinterpreted, explicit false values and repeated flags are covered by contract tests, and scan tasks are deliberately not up-to-date cached because Grype databases are mutable. The CI workflows include checks for configuration-cache reuse and isolated-project configuration, as well as native flag acceptance and report behavior.

Documentation is unusually specific about defaults, property precedence, native output, and deliberate scope boundaries. The source and docs appear broadly aligned on those contracts. The `latest` version default is mutable, but the README explicitly recommends pinning a version for reproducibility, so I consider this a documented tradeoff rather than a defect.

## Testing and coverage gaps

The existing tests cover argument contracts, report formatting and routing, installer naming/checksum helpers, and task-graph behavior. The real-CLI smoke workflow adds useful integration coverage. Installer failure paths—especially bounded downloads, redirect handling, lock contention, cache fallback, and process termination—are not represented in the inspected unit tests. CI targets Windows and Ubuntu, but the installer also supports macOS and ARM64, which are not covered by the workflow matrices.

No tests or checks were run for this review.

## Security and supply-chain review

The installer restricts download schemes and hosts, limits response sizes, and compares the archive digest with the release checksum. However, the checksum and archive are fetched from the same GitHub release source; the comparison detects inconsistency but does not independently establish publisher authenticity. If Grype publishes signed release metadata or attestations, verifying it would strengthen provenance.

**Optional hardening — Low severity, high confidence:** `.github/workflows/ai-project-review.yml:28` installs `@github/copilot@latest`, and workflows reference Actions by major-version tags rather than immutable commit SHAs. These are mutable CI inputs, including in workflows with elevated permissions or publication credentials. Pin the CLI and Actions to reviewed versions or SHAs and automate updates; a policy check can prevent unpinned references from returning.

The plugin’s direct dependencies are few and explicitly versioned in `build.gradle`; the inspected repository does not show dependency locking or verification metadata for transitive dependencies.

## Prioritized improvement roadmap

1. **High impact, low-to-medium effort:** Make archive downloads stream to disk and enforce the size limit during streaming.
2. **High impact, low effort:** Make extraction’s timeout effective and cover its termination path.
3. **Moderate impact, low effort:** Pin the Copilot CLI and GitHub Actions immutably, with automated update review.
4. **Moderate impact, dependent on upstream support:** Verify signed release provenance in addition to the co-published checksum.

## Limitations

This review covers the repository’s inspected text sources, tests, documentation, scripts, manifests, and workflows; generated dependencies and binary assets were excluded. Static inspection cannot establish live Grype behavior, GitHub service behavior, or whether the existing CI workflows pass.
