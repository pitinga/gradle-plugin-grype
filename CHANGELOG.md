# Changelog

## 0.1.1

- Reject duplicate or conflicting official checksum entries and test the shared-cache permission fallback.

- Bound Unix TAR executable extraction, reject duplicate or non-regular members, and remove partial output.
- Validate release JAR implementation descriptors and tagged changelog entries; expand offline provenance tests.

- Bound Windows executable extraction using ZIP entry size and actual streamed bytes; preserve unrelated files and clean partial output.

- Verify pinned CLI versions before accepting executables from PATH; retain the existing preference for `latest`.

- Stream release archives directly to a bounded staging file before SHA-256 verification.
- Enforce the extraction process deadline without waiting for diagnostic output EOF.
- Add regression tests for bounded streaming, truncation, process timeout and verbose output.

## 0.1.0

- Initial verified installation, native CLI invocation, Gradle TestKit and CI.
- Direct camelCase Gradle DSL properties for native Grype flags, repeated values, native subcommands and positional arguments; no options map or semantic aliases.

- Add native config locations --all; verify config --load and explain --id against command-specific parser behavior, preserving strict flag inventory checks.

- Flatten the public provisioning DSL to grypeVersion, autoInstall and preferInstalled; preserve the native version flag and defaults.

- Spool stdout/stderr separately for ordered console output; remove ANSI from diagnostics, indent single JSON console output, confirm native report destinations and test real CLI output on Windows/Linux.
- Validate real multi-output SARIF and JSON; explicitly return success from the output lab only after every assertion passes.
