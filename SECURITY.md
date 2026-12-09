# Security policy

## Scope

MedSupply is a read-only dashboard over simulated or exported supply data. It has no login,
no database, and it never moves stock or sends orders. It is meant to run on a single
trusted machine (the default bind address is `127.0.0.1`).

## Built-in protections

- The server accepts only `GET` and `HEAD`; every other method returns `405`.
- Only whitelisted files and one precomputed JSON document are served. Request paths never
  reach the file system.
- Requests whose `Host` header is not a loopback name are refused with `403`, which blocks
  DNS-rebinding attacks against a locally running server. Extra names can be added with
  `--allow-host` when you deliberately expose the dashboard on a network.
- Responses carry a strict Content-Security-Policy and related headers (`nosniff`,
  `frame-ancestors 'none'`, `no-referrer`, same-origin resource and opener policies).
- Browser code builds the page with DOM nodes and `textContent`; it never uses `innerHTML`.
- The runtime has no third-party dependencies. Development tools are pinned by range in
  `pyproject.toml`, and GitHub Actions are pinned to commit SHAs.

## Not covered

- Authentication and access control. Do not expose the dashboard to the internet or to a
  shared network without a reverse proxy that adds authentication and TLS.
- Patient data. The software is designed for stock and consumption records only.

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub's
"Report a vulnerability" option on the repository's Security tab, rather than in a public
issue. Include the version, steps to reproduce, and the expected and actual behaviour.
