package io.github.pitinga.grype

import org.gradle.api.GradleException
import groovy.json.JsonOutput
import groovy.json.JsonSlurper

import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.text.Normalizer

/**
 * The reports themselves always come from Grype (--output table/json).
 * Console-safe rendering is a presentation-only operation and never changes
 * a report file or the Grype vulnerability result set.
 */
class GrypeReportOutput {
    static final List<String> FORMATS = ['table', 'json', 'cyclonedx', 'cyclonedx-json', 'sarif', 'template'].asImmutable()

    static String checkedFormat(String format) {
        String value = (format ?: '').trim().toLowerCase(Locale.ROOT)
        if (!FORMATS.contains(value)) {
            throw new GradleException('grype.output must be a native Grype format; received: ' + format)
        }
        return value
    }

    static List<String> formatArguments(String format) {
        return ['--output', checkedFormat(format)]
    }

    static File destination(File projectDirectory, String requested) {
        String path = (requested ?: '').trim()
        if (!path) return null
        // A Grype output plugin is not a local filename.
        if (path.startsWith('plugin=')) {
            throw new GradleException('grype.file must be a local filename, not a Grype output plugin')
        }
        File result = new File(path)
        return result.isAbsolute() ? result : new File(projectDirectory, path)
    }

    static String fromUtf8(byte[] bytes) {
        return new String(bytes, StandardCharsets.UTF_8)
    }

    static void saveExactBytes(File destination, byte[] bytes) {
        File parent = destination.absoluteFile.parentFile
        if (parent != null && !parent.isDirectory() && !parent.mkdirs()) {
            throw new GradleException('Cannot create Grype report directory: ' + parent.absolutePath)
        }
        Files.write(destination.toPath(), bytes)
    }

    /**
     * Gradle's Windows client can send UTF-8 bytes to a CP850 console, corrupting
     * Unicode box drawing even when a Gradle plugin already decoded UTF-8.
     * We use Grype's actual table and modify *only its console presentation*.
     * No template is involved. A report written to disk remains native UTF-8.
     *
     * All output code points are rendered as ASCII, including titles: this
     * makes presentation reliable for CP437, CP850, Windows Terminal, and IDEs.
     * Unrepresentable letters become '?' on the console, never in report files.
     */
    static String portableTable(String value) {
        if (value == null) return ''
        StringBuilder borderMapped = new StringBuilder(value.length())
        for (int offset = 0; offset < value.length();) {
            int cp = value.codePointAt(offset)
            offset += Character.charCount(cp)
            if (cp >= 0x2500 && cp <= 0x257F) {
                if (cp in [0x2500, 0x2501, 0x2504, 0x2505, 0x2508, 0x2509, 0x254C, 0x254D, 0x2550]) {
                    borderMapped.append('-')
                } else if (cp in [0x2502, 0x2503, 0x2506, 0x2507, 0x250A, 0x250B, 0x254E, 0x254F, 0x2551]) {
                    borderMapped.append('|')
                } else {
                    borderMapped.append('+')
                }
            } else if (cp == 0x2192) {
                borderMapped.append('->')
            } else if (cp == 0x2022) {
                borderMapped.append('*')
            } else if (cp in [0x2013, 0x2014, 0x2212]) {
                borderMapped.append('-')
            } else if (cp == 0x00A0) {
                borderMapped.append(' ')
            } else {
                borderMapped.appendCodePoint(cp)
            }
        }

        String decomposed = Normalizer.normalize(borderMapped.toString(), Normalizer.Form.NFKD)
        StringBuilder ascii = new StringBuilder(decomposed.length())
        for (int i = 0; i < decomposed.length(); i++) {
            char c = decomposed.charAt(i)
            int kind = Character.getType(c)
            if (kind == Character.NON_SPACING_MARK || kind == Character.COMBINING_SPACING_MARK) continue
            ascii.append(c <= 0x7F ? c : '?')
        }
        return ascii.toString()
    }

    /**
     * A JSON console is also safe on legacy Windows code pages. Replacing raw
     * non-ASCII characters with their JSON U+XXXX escapes retains JSON values.
     * The on-disk JSON file is always written natively by Grype.
     */
    static String portableJson(String value) {
        if (value == null) return ''
        StringBuilder result = new StringBuilder(value.length())
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i)
            if (c <= 0x7F) {
                result.append(c)
            } else {
                result.append('\\u').append(Integer.toHexString((int) c).padLeft(4, '0'))
            }
        }
        return result.toString()
    }

    /**
     * Classify Grype's diagnostic stream by its actual log severity, not by
     * whether the CLI happened to send that line to stderr. The timestamped
     * output of current Grype releases is typically:
     *   2026-11-11T10:29:32-03:00<TAB>INFO<TAB>[vuln] ...
     * Unknown stderr remains an error so unexpected failures stay visible.
     */
    static String diagnosticLevel(String line) {
        String content = stripAnsi(line).trim()
        def match = content =~ /(?i)^(?:(?:\d{4}-\d{2}-\d{2}[T ]\S+|\[\d+(?:\.\d+)?\])\s+)?(INFO|DEBUG|TRACE|WARN|WARNING|ERROR|FATAL|PANIC)(?:\s|$)/
        if (!match.find()) return 'ERROR'
        String level = match.group(1).toUpperCase(Locale.ROOT)
        if (level in ['INFO','DEBUG','TRACE']) return 'INFO'
        if (level == 'WARN' || level == 'WARNING') return 'WARN'
        return 'ERROR'
    }

    static String stripAnsi(String text) {
        // CSI (colors and cursor controls), OSC (hyperlinks/title), single ESC controls.
        (text ?: '').replaceAll(/\u001B\][^\u0007\u001B]*(?:\u0007|\u001B\\)/, '')
            .replaceAll(/\u001B\[[0-?]*[ -\/]*[@-~]/, '')
            .replaceAll(/\u001B[ -\/]*[@-Z\\-_]/, '')
    }

    /** Mirrors native format=path precedence without modifying the CLI arguments. */
    static List<Map<String,String>> explicitOutputs(List<String> options) {
        String defaultFile = options.reverse().find { it.startsWith('--file=') }?.substring(7) ?: ''
        List<String> outputs = options.findAll { it.startsWith('--output=') }.collect { it.substring(9) }
        if (!outputs) outputs = ['table']
        outputs.collect { value ->
            String item = value.trim()
            int separator = item.indexOf('=')
            [format: (separator < 0 ? item : item.substring(0,separator)).toLowerCase(Locale.ROOT),
             path: separator < 0 ? defaultFile : item.substring(separator+1)]
        }
    }

    static File reportPath(File directory, String path) {
        String expanded = path
        if (path == '~') expanded = System.getProperty('user.home')
        else if (path.startsWith('~/') || path.startsWith('~\\')) expanded = new File(System.getProperty('user.home'),path.substring(2)).path
        File result = new File(expanded)
        (result.isAbsolute() ? result : new File(directory,expanded)).canonicalFile
    }

    static String singleConsoleFormat(List<Map<String,String>> outputs) {
        def console = outputs.findAll { !it.path }
        console.size() == 1 ? console[0].format : ''
    }

    static boolean jsonFormat(String format) {
        format in ['json','cyclonedx-json','sarif','embedded-cyclonedx-vex-json']
    }

    /** Presentation only. Never parse/rewrite a report on disk. */
    static String prettyConsoleJson(String text) {
        try {
            // Reject mixed/non-JSON output; do not discard any original text.
            new JsonSlurper().parseText(text)
            return JsonOutput.prettyPrint(text)
        } catch (RuntimeException ignored) {
            return text
        }
    }

    static String portableConsole(String format, String text) {
        switch (checkedFormat(format)) {
            case 'table': return portableTable(text)
            case 'json': case 'cyclonedx-json': case 'sarif': return portableJson(text)
            default: return text
        }
    }
}
