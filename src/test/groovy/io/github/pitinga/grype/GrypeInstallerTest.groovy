package io.github.pitinga.grype

import org.junit.jupiter.api.Test
import static org.junit.jupiter.api.Assertions.*

class GrypeInstallerTest {
    @Test
    void usesLatestStableGrypeByDefaultWhilePreferringPath() {
        def settings = new GrypeInstallation()
        assertEquals('latest', settings.version)
        assertTrue(settings.preferInstalled)
        assertTrue(settings.autoInstall)
    }

    @Test
    void pinnedVersionRequiresExactCliMatch() {
        assertTrue(GrypeInstaller.versionMatches('v0.122.0', 'Version: 0.122.0\n'))
        assertFalse(GrypeInstaller.versionMatches('0.122.0', 'Version: 0.121.0\n'))
        assertFalse(GrypeInstaller.versionMatches('0.122.0', 'Version: 0.122.0-rc1\n'))
        assertFalse(GrypeInstaller.versionMatches('0.122.0', 'invalid output'))
        assertEquals('latest', GrypeInstaller.validateRequestedVersion('latest'))
        assertThrows(RuntimeException) { GrypeInstaller.validateRequestedVersion('not-a-version') }
    }

    @Test
    void correctOfficialAssetNames() {
        assertEquals('grype_0.122.0_windows_amd64.zip', GrypeInstaller.archiveName('0.122.0', 'windows-amd64'))
        assertEquals('grype_0.122.0_linux_amd64.tar.gz', GrypeInstaller.archiveName('0.122.0', 'linux-amd64'))
        assertEquals('grype_0.122.0_linux_arm64.tar.gz', GrypeInstaller.archiveName('0.122.0', 'linux-arm64'))
        assertEquals('grype_0.122.0_darwin_amd64.tar.gz', GrypeInstaller.archiveName('0.122.0', 'macos-amd64'))
        assertEquals('grype_0.122.0_darwin_arm64.tar.gz', GrypeInstaller.archiveName('0.122.0', 'macos-arm64'))
    }

    @Test
    void parsesExactOfficialChecksumEntry() {
        String hash = 'a' * 64
        String content = ('b' * 64) + '  grype_other.zip\n' +
            hash + '  grype_0.122.0_windows_amd64.zip\n'
        assertEquals(hash, GrypeInstaller.checksumFor(content, 'grype_0.122.0_windows_amd64.zip'))
        assertThrows(RuntimeException) {
            GrypeInstaller.checksumFor(content, 'grype_unknown.zip')
        }
    }

    @Test
    void rejectsUnknownPlatforms() {
        assertThrows(RuntimeException) {
            GrypeInstaller.archiveName('0.122.0', 'windows-arm64')
        }
    }
    @Test
    void zipExtractionBoundsExecutableAndLeavesUnrelatedFilesUntouched() {
        def dir = java.nio.file.Files.createTempDirectory('grype-zip-test')
        try {
            def archive = dir.resolve('release.zip')
            def output = java.nio.file.Files.createDirectory(dir.resolve('output'))
            byte[] bytes = [1, 2, 3, 4] as byte[]
            new java.util.zip.ZipOutputStream(java.nio.file.Files.newOutputStream(archive)).withCloseable { zip ->
                zip.putNextEntry(new java.util.zip.ZipEntry('unrelated.txt'))
                zip.write(new byte[100])
                zip.closeEntry()
                zip.putNextEntry(new java.util.zip.ZipEntry('grype.exe'))
                zip.write(bytes)
                zip.closeEntry()
            }
            assertThrows(RuntimeException) { GrypeInstaller.extractZipBinary(archive, output, 'grype.exe', 3L) }
            assertFalse(java.nio.file.Files.exists(output.resolve('grype.exe')))
            GrypeInstaller.extractZipBinary(archive, output, 'grype.exe', 4L)
            assertArrayEquals(bytes, java.nio.file.Files.readAllBytes(output.resolve('grype.exe')))
            assertFalse(java.nio.file.Files.exists(output.resolve('unrelated.txt')))
            assertThrows(Exception) { GrypeInstaller.extractZipBinary(archive, output, 'grype.exe', 4L) }
            assertArrayEquals(bytes, java.nio.file.Files.readAllBytes(output.resolve('grype.exe')))
            assertThrows(RuntimeException) { GrypeInstaller.extractZipBinary(archive, output, 'missing.exe', 4L) }
        } finally { dir.toFile().deleteDir() }
    }

    @Test
    void boundsDownloadStreamingAndRejectsTruncation() {
        byte[] bytes = [1, 2, 3, 4] as byte[]
        def output = new ByteArrayOutputStream()
        assertEquals(4L, GrypeInstaller.copyBounded(new ByteArrayInputStream(bytes), output, 4L, 4L))
        assertArrayEquals(bytes, output.toByteArray())
        assertThrows(RuntimeException) {
            GrypeInstaller.copyBounded(new ByteArrayInputStream(bytes), new ByteArrayOutputStream(), 3L)
        }
        assertThrows(RuntimeException) {
            GrypeInstaller.copyBounded(new ByteArrayInputStream(bytes), new ByteArrayOutputStream(), 5L, 5L)
        }
        assertThrows(RuntimeException) {
            GrypeInstaller.copyBounded(new ByteArrayInputStream(bytes), new ByteArrayOutputStream(), 3L, 4L)
        }
    }

    @Test
    void subprocessDeadlineDoesNotWaitForOutputEof() {
        def dir = java.nio.file.Files.createTempDirectory('grype-process-test')
        try {
            def windows = System.getProperty('os.name').toLowerCase(Locale.ROOT).contains('win')
            def javaExecutable = new File(System.getProperty('java.home'), 'bin/java' + (windows ? '.exe' : ''))
            def source = dir.resolve('Slow.java')
            java.nio.file.Files.writeString(source, 'class Slow { public static void main(String[] args) throws Exception { Thread.sleep(30000); } }')
            long start = System.nanoTime()
            def error = assertThrows(RuntimeException) {
                GrypeInstaller.runProcess(new ProcessBuilder(javaExecutable.absolutePath, source.toString()), 500L, 'testing timeout', dir)
            }
            assertTrue(error.message.contains('Timed out'), error.message)
            assertTrue(java.util.concurrent.TimeUnit.NANOSECONDS.toSeconds(System.nanoTime() - start) < 10)
            assertFalse(dir.toFile().listFiles().any { it.name.endsWith('.log') })
        } finally { dir.toFile().deleteDir() }
    }

    @Test
    void subprocessCanEmitMoreThanPipeCapacity() {
        def dir = java.nio.file.Files.createTempDirectory('grype-output-test')
        try {
            def windows = System.getProperty('os.name').toLowerCase(Locale.ROOT).contains('win')
            def javaExecutable = new File(System.getProperty('java.home'), 'bin/java' + (windows ? '.exe' : ''))
            def source = dir.resolve('Verbose.java')
            java.nio.file.Files.writeString(source, 'class Verbose { public static void main(String[] args) { System.err.print("x".repeat(200000)); } }')
            def details = GrypeInstaller.runProcess(new ProcessBuilder(javaExecutable.absolutePath, source.toString()), 30000L, 'testing output', dir)
            assertEquals(65536, details.length())
            assertFalse(dir.toFile().listFiles().any { it.name.endsWith('.log') })
        } finally { dir.toFile().deleteDir() }
    }


    @Test
    void tarExtractionBoundsExecutableAndRejectsDuplicateMembers() {
        org.junit.jupiter.api.Assumptions.assumeFalse(System.getProperty('os.name').toLowerCase(Locale.ROOT).contains('win'))
        def dir = java.nio.file.Files.createTempDirectory('grype-tar-test')
        try {
            def archive = dir.resolve('release.tar.gz')
            def duplicate = dir.resolve('duplicate.tar.gz')
            def input = java.nio.file.Files.createDirectory(dir.resolve('input'))
            def output = java.nio.file.Files.createDirectory(dir.resolve('output'))
            byte[] bytes = [1, 2, 3, 4] as byte[]
            java.nio.file.Files.write(input.resolve('grype'), bytes)
            java.nio.file.Files.write(input.resolve('unrelated'), new byte[100])
            assertEquals(0, new ProcessBuilder('tar', '-czf', archive.toString(), '-C', input.toString(), 'grype', 'unrelated').inheritIO().start().waitFor())
            assertEquals(0, new ProcessBuilder('tar', '-czf', duplicate.toString(), '-C', input.toString(), 'grype', 'grype').inheritIO().start().waitFor())
            assertThrows(RuntimeException) { GrypeInstaller.extractTarBinary(archive, output, 'grype', 3L) }
            assertFalse(java.nio.file.Files.exists(output.resolve('grype')))
            assertThrows(RuntimeException) { GrypeInstaller.extractTarBinary(duplicate, output, 'grype', 10L) }
            assertFalse(java.nio.file.Files.exists(output.resolve('grype')))
            GrypeInstaller.extractTarBinary(archive, output, 'grype', 4L)
            assertArrayEquals(bytes, java.nio.file.Files.readAllBytes(output.resolve('grype')))
            assertFalse(java.nio.file.Files.exists(output.resolve('unrelated')))
            assertThrows(Exception) { GrypeInstaller.extractTarBinary(archive, output, 'grype', 4L) }
            assertArrayEquals(bytes, java.nio.file.Files.readAllBytes(output.resolve('grype')))
        } finally { dir.toFile().deleteDir() }
    }

    @Test
    void pathSelectionAndPinnedMismatchUseVerifiedManagedCache() {
        org.junit.jupiter.api.Assumptions.assumeFalse(System.getProperty('os.name').toLowerCase(Locale.ROOT).contains('win'))
        def dir = java.nio.file.Files.createTempDirectory('grype-path-test')
        try {
            def home = java.nio.file.Files.createDirectory(dir.resolve('home'))
            def project = java.nio.file.Files.createDirectory(dir.resolve('project'))
            def bin = java.nio.file.Files.createDirectory(dir.resolve('bin'))
            def installed = bin.resolve('grype')
            java.nio.file.Files.writeString(installed, '#!/bin/sh\nprintf "Version: 0.122.0\\n"\n')
            assertTrue(installed.toFile().setExecutable(true))
            def cached = home.resolve('grype/0.122.0').resolve(GrypeInstaller.platformId())
            java.nio.file.Files.createDirectories(cached)
            def managed = cached.resolve('grype')
            java.nio.file.Files.writeString(managed, 'verified fixture')
            String hash = java.security.MessageDigest.getInstance('SHA-256').digest('verified fixture'.getBytes('UTF-8')).encodeHex().toString()
            java.nio.file.Files.writeString(cached.resolve('.verified'), hash)
            def cfg = new GrypeInstallation(version: '0.122.0', autoInstall: false, preferInstalled: true)
            def installer = new GrypeInstaller(home.toFile(), project.toFile(), org.gradle.api.logging.Logging.getLogger(GrypeInstaller), cfg)
            assertEquals(installed.toFile(), installer.resolve(bin.toString()))
            java.nio.file.Files.writeString(installed, '#!/bin/sh\nprintf "Version: 0.0.1\\n"\n')
            assertEquals(managed.toFile(), installer.resolve(bin.toString()))
            java.nio.file.Files.writeString(installed, '#!/bin/sh\nexit 1\n')
            assertEquals(managed.toFile(), installer.resolve(bin.toString()))
            cfg.version = 'latest'
            assertEquals(installed.toFile(), installer.resolve(bin.toString()))
            cfg.version = '0.122.0'
            cfg.preferInstalled = false
            assertEquals(managed.toFile(), installer.resolve(bin.toString()))
            cfg.preferInstalled = true
            assertTrue(installed.toFile().setExecutable(false))
            assertNull(GrypeInstaller.onPath(bin.toString()))
            assertEquals(managed.toFile(), installer.resolve(bin.toString()))
        } finally { dir.toFile().deleteDir() }
    }

    @Test
    void rejectsDuplicateOrConflictingOfficialChecksums() {
        String asset = 'grype_fixture.tar.gz'
        String first = ('a' * 64) + '  ' + asset + '\n'
        assertEquals('a' * 64, GrypeInstaller.checksumFor(first, asset))
        for (String hash : ['a' * 64, 'b' * 64]) {
            def failure = assertThrows(RuntimeException) {
                GrypeInstaller.checksumFor(first + hash + ' *' + asset + '\n', asset)
            }
            assertTrue(failure.message.contains('Duplicate official SHA-256'), failure.message)
        }
    }

    @Test
    void permissionDeniedSharedCacheFallsBackToVerifiedProjectCache() {
        def files = java.nio.file.Files
        def dir = files.createTempDirectory('grype-permission-test')
        def shared = null
        def original = null
        try {
            org.junit.jupiter.api.Assumptions.assumeTrue(files.getFileStore(dir).supportsFileAttributeView('posix'))
            def home = files.createDirectory(dir.resolve('home'))
            def project = files.createDirectory(dir.resolve('project'))
            shared = files.createDirectory(home.resolve('grype'))
            def managedDir = project.resolve('.gradle/grype/0.122.0').resolve(GrypeInstaller.platformId())
            files.createDirectories(managedDir)
            def managed = managedDir.resolve('grype')
            files.writeString(managed, 'verified fixture')
            String hash = java.security.MessageDigest.getInstance('SHA-256').digest('verified fixture'.getBytes('UTF-8')).encodeHex().toString()
            files.writeString(managedDir.resolve('.verified'), hash)
            original = files.getPosixFilePermissions(shared)
            files.setPosixFilePermissions(shared, java.nio.file.attribute.PosixFilePermissions.fromString('r-x------'))
            // Privileged users may bypass mode bits; do not perform a network download.
            boolean denied = false
            try { files.createFile(shared.resolve('probe')) }
            catch (java.nio.file.AccessDeniedException ignored) { denied = true }
            org.junit.jupiter.api.Assumptions.assumeTrue(denied, 'Shared-cache write must be denied by the OS')
            def cfg = new GrypeInstallation(version: '0.122.0', autoInstall: true, preferInstalled: false)
            def installer = new GrypeInstaller(home.toFile(), project.toFile(), org.gradle.api.logging.Logging.getLogger(GrypeInstaller), cfg)
            assertEquals(managed.toFile(), installer.resolve(''))
            assertFalse(files.exists(shared.resolve('.install.lock')))
        } finally {
            if (shared != null && original != null) files.setPosixFilePermissions(shared, original)
            dir.toFile().deleteDir()
        }
    }
}
