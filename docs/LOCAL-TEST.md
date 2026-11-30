# Local test configuration

Use a locally published 0.1.0 (gradle publishToMavenLocal in the plugin checkout; add mavenLocal() in consumer pluginManagement repositories), or includeBuild pointing at the checkout.

```groovy
grype {
    grypeVersion = 'latest'
    autoInstall = true
    preferInstalled = true

    // Default: builds bootJar or jar
    // target = 'dir:.'
    // target = 'registry:alpine:3.20'
    // target = 'sbom:build/sbom.json'

    output = 'table'
    // file = 'build/reports/grype.txt'
    // output = ['table', 'json=build/reports/grype.json']

    addCpesIfNone = false
    byCve = true
    onlyFixed = true
    onlyNotfixed = false
    sortBy = 'severity'
    scope = 'squashed'
    // failOn = 'high'
    // ignoreStates = 'unknown,wont-fix'
    // showSuppressed = true // table only

    // name = 'my-project'
    // distro = 'alpine:3.20'
    // platform = 'linux/amd64' // image targets only
    // from = ['registry'] // use with an unprefixed image target
    // exclude = ['./build/tmp/**'] // directory scans
    // config = ['grype.yaml'] // existing file
    // profile = ['ci'] // existing configured profile
    // vex = ['vex.json'] // existing VEX file
    // template = 'report.tmpl' // select template output too

    quiet = false
    verbose = 0
    // help = true
    // version = true
}
```

For database operations use a separate configuration, not the scan options above:

```groovy
grype {
    command = ['db', 'search']
    output = 'json'
    pkg = ['log4j']
    vuln = ['CVE-2021-44228']
    ecosystem = 'maven'
    limit = 20
    // distro = ['alpine:3.20']
    // fixedState = ['fixed']
    // provider = ['nvd']
    // publishedAfter = '2025-01-01'
    // modifiedAfter = '2026-01-01'
    // broadCpeMatching = true
}
```

Other command-specific flags: config -> load; config locations -> all; db diff -> packages, vulns; explain -> id (requires Grype JSON on stdin, not yet exposed as a plugin input). Use command and arguments for positional values. Do not enable all flags in one invocation: the CLI has command-specific and mutually incompatible options.


## Eclipse output regression tests

Run each block separately. The examples assume a JAR with a HIGH or CRITICAL match. Keep your existing Isolated Projects setting.

```groovy
grype {
    preferInstalled = false
    output = 'table'
    failOn = 'high'
}
```

Expect complete table before the severity error, no ANSI escape characters, then exit code 2.

```groovy
grype {
    preferInstalled = false
    output = 'json'
}
```

Expect indented JSON on the console (up to 8 MiB), not an extra report file.

```groovy
grype {
    preferInstalled = false
    output = 'json'
    file = 'build/reports/grype.json'
    failOn = 'high'
}
```

Expect native JSON in the file, a Report saved message, and the severity gate failure.

```groovy
grype {
    preferInstalled = false
    output = ['table', 'json=build/reports/grype.json', 'sarif=build/reports/grype.sarif']
    failOn = 'high'
}
```

Expect complete table, two Report saved messages, and the severity gate failure. The report files remain native Grype output.
