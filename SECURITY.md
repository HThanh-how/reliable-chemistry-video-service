# Security policy

This challenge repository is a prototype and does not accept production data. Report vulnerabilities privately to the repository owner rather than opening a public issue.

For deployment, set a strong `API_KEY`, terminate TLS at a trusted proxy, restrict artifact/data volume access, pin and scan container images, rotate secrets, apply tenant-aware authorization and rate limiting, and define artifact retention. The application uses generated artifact filenames, parameterized SQL, a non-root container user, bounded input, and baseline browser security headers.

