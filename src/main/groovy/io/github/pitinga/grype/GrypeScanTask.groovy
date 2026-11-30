package io.github.pitinga.grype

import org.gradle.api.GradleException
import org.gradle.api.file.DirectoryProperty
import org.gradle.api.file.RegularFileProperty
import org.gradle.api.provider.ListProperty
import org.gradle.api.provider.MapProperty
import org.gradle.api.provider.Property
import org.gradle.api.tasks.*
import org.gradle.work.DisableCachingByDefault
import java.nio.file.Files
import java.nio.charset.StandardCharsets

@DisableCachingByDefault(because = 'Grype results depend on mutable external databases')
abstract class GrypeScanTask extends GrypeTaskBase {
    @Optional @InputFile @PathSensitive(PathSensitivity.NONE)
    abstract RegularFileProperty getArtifactFile()
    @Internal abstract DirectoryProperty getWorkingDirectory()
    @Input abstract ListProperty<String> getNativeOptions()
    @Input abstract ListProperty<String> getCommand()
    @Input abstract ListProperty<String> getArguments()
    @Input abstract Property<String> getScanTarget()
    @Input abstract Property<Boolean> getBuildArtifact()
    @Internal abstract MapProperty<String,String> getNativeEnvironment()

    private static final long MAX_PRETTY_BYTES = 8L * 1024 * 1024

    @TaskAction
    void scan() {
        File directory = workingDirectory.get().asFile
        List<String> args = new ArrayList<>(command.get())
        List<String> options = new ArrayList<>(nativeOptions.get())
        String target = scanTarget.get()
        if (buildArtifact.get()) target = GrypeArguments.target(target,artifactFile.orNull?.asFile)
        boolean isScan = !command.get() && !options.any { it in ['--help=true','--version=true'] }
        List<Map<String,String>> outputs = isScan ? GrypeReportOutput.explicitOutputs(options) : []
        List<File> reports = outputs.findAll { it.path }.collect { GrypeReportOutput.reportPath(directory,it.path) }.unique()
        // Protect the local scan input for both --file and --output=format=path.
        if (target && reports) {
            String local = target.replaceFirst(/^(dir|file|sbom|docker-archive|oci-archive|oci-dir|singularity|zarf):/,'')
            boolean pathTarget = local != target || !target.contains(':') || (target ==~ /^[A-Za-z]:[\\\/].*/)
            if (pathTarget) {
                File input = GrypeReportOutput.reportPath(directory,local)
                if (reports.contains(input)) throw new GradleException('Grype report must not overwrite scan target: ' + input)
            }
        }
        args.addAll(options)
        List<String> positional = new ArrayList<>(arguments.get())
        if (target) positional.add(target)
        if (positional) {
            args.add('--')
            args.addAll(positional)
        }

        File executable = resolveExecutable()
        logVersionHeader(executable)
        // Spool separately to disk: neither a large report nor diagnostics need
        // to accumulate in the daemon heap, and stderr cannot split the table.
        File spool = Files.createTempDirectory('gradle-grype-output-').toFile()
        File stdout = new File(spool,'stdout.txt')
        File stderr = new File(spool,'stderr.txt')
        int code
        try {
            stdout.withOutputStream { out ->
                stderr.withOutputStream { err ->
                    def result = execOperations.exec { spec ->
                        spec.executable = executable.absolutePath
                        spec.args(args)
                        spec.workingDir = directory
                        spec.environment(nativeEnvironment.get())
                        spec.standardOutput = out
                        spec.errorOutput = err
                        spec.ignoreExitValue = true
                    }
                    code = result.exitValue
                }
            }
            String consoleFormat = GrypeReportOutput.singleConsoleFormat(outputs)
            // Only explicitly selected, single JSON console output is indented.
            // No changes to native output=... or file arguments or report bytes.
            if (options.any { it.startsWith('--output=') } &&
                    GrypeReportOutput.jsonFormat(consoleFormat) &&
                    stdout.length() > 0 && stdout.length() <= MAX_PRETTY_BYTES) {
                String original = Files.readString(stdout.toPath(),StandardCharsets.UTF_8)
                logger.lifecycle(GrypeReportOutput.prettyConsoleJson(original))
            } else {
                Files.newBufferedReader(stdout.toPath(),StandardCharsets.UTF_8).withCloseable { reader ->
                    String line
                    while ((line = reader.readLine()) != null) {
                        logger.lifecycle(GrypeReportOutput.stripAnsi(line))
                    }
                }
            }

            // Report paths are explicit CLI destinations, not guesses about
            // config files or environment. A policy failure (2) still writes reports.
            if (code in [0,2]) {
                reports.each { report ->
                    if (report.isFile()) logger.lifecycle('Report saved: ' + report.absolutePath)
                    else logger.warn('Grype did not create the requested report: ' + report.absolutePath)
                }
            }
            Files.newBufferedReader(stderr.toPath(),StandardCharsets.UTF_8).withCloseable { reader ->
                String line
                while ((line = reader.readLine()) != null) {
                    String clean = GrypeReportOutput.stripAnsi(line)
                    if (!clean.trim()) continue
                    switch (GrypeReportOutput.diagnosticLevel(clean)) {
                        case 'INFO': logger.lifecycle(clean); break
                        case 'WARN': logger.warn(clean); break
                        default: logger.error(clean)
                    }
                }
            }
        } finally {
            Files.deleteIfExists(stdout.toPath())
            Files.deleteIfExists(stderr.toPath())
            Files.deleteIfExists(spool.toPath())
        }
        if (code != 0) throw new GradleException(code == 2 ? 'Grype vulnerability threshold exceeded (exit code 2)' : 'Grype command failed (exit code ' + code + ')')
    }
}
