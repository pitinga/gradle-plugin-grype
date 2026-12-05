# Project Context: Gradle Grype Plugin

## Purpose and boundaries

This MIT-licensed Gradle plugin (io.github.pitinga.grype) integrates official Anchore Grype releases into Gradle builds. It adapts the native CLI and does not implement vulnerability matching. Architecture follows the companion Gradle Trivy plugin; the Azure Pipelines Grype extension is independent. Standalone Syft generation and piping JSON into the explain subcommand are not part of the documented scope.

## Architecture and source map

- build.gradle and settings.gradle define the Groovy Gradle plugin, Java 17 toolchain, TestKit/JUnit tests, plugin marker, embedded version resource and publication metadata. The supported Gradle/JDK combinations are recorded in CI.
- src/main/groovy/io/github/pitinga/grype/GrypePlugin.groovy registers the extension and tasks. GrypeExtension.groovy defines configuration, GrypeTaskBase.groovy shares task behavior, and GrypeArguments.groovy maps native flags and subcommands.
- GrypeInstallTask.groovy, GrypeInstallation.groovy and GrypeInstaller.groovy manage executable discovery, official downloads, verification and caching. GrypeScanTask.groovy selects the target and runs the scanner; GrypeReportOutput.groovy handles native stdout, stderr and report files.
- src/main/resources/io/github/pitinga/grype/plugin.properties embeds the plugin version. src/test/groovy/io/github/pitinga/grype contains installer, parameter contract, plugin/TestKit and report-output tests.
- .github/workflows/gradle.yml, isolated-projects.yml and grype-smoke.yml validate compatibility and real CLI behavior. release.yml and publish-plugin.yml keep GitHub Release and Plugin Portal publication separate. Consult README.md, AGENTS.md, CONTRIBUTING.md and documentation tools.

## Deliberate design decisions

- Preserve the plugin ID, task names and public DSL semantics. Native kebab-case flags become camelCase without semantic aliases. Forward strings verbatim, repeat list flags, preserve explicit booleans and verbose counts, and omit unset values so native defaults apply.
- Without target or command, build bootJar or jar and scan it using the native file: target. Explicit target/subcommand/help/version should not introduce unnecessary packaging. Preserve native output formats, target prefixes and exit codes, including exit 2 as a Gradle failure.
- Verify downloads with SHA-256 and preserve secure cache behavior, including the documented fallback from Gradle user home to project .gradle/grype. Respect autoInstall/preferInstalled behavior. Keep credentials out of logs and prevent report corruption.
- Respect Gradle lazy configuration and task dependencies. Verify actual configuration-cache/isolated-project support instead of assuming it.
- GitHub Release and Gradle Plugin Portal publication are independent. Preserve English-only authored text and do not increment plugin versions for CI-only changes.

## Review priorities

Evaluate native CLI parity, property precedence, default target selection, Gradle lazy configuration and task graph, configuration cache, isolated projects, JDK/Gradle compatibility, installation integrity, concurrency, cache fallback, native report handling and exit behavior, path safety, secret exposure, regression tests, documentation, release provenance and Plugin Portal publication. Distinguish differences from the Azure Pipelines extension that are intentional from contract inconsistencies.

## How to interpret evidence

Read the current source, manifests, tests, README.md, AGENTS.md, CONTRIBUTING.md and workflow definitions. This file describes intended architecture, not proof of correctness. Verify actual versions and commands in their source files. Identify contradictions and disclose areas not inspected. Static inspection cannot establish live service behavior or successful test execution. The manual AI Project Review writes only docs/ai-reviews/latest.md; it is not a release or implementation gate.
