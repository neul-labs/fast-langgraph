# Security Policy

## Reporting a vulnerability

If you believe you've found a security vulnerability, please report it privately through GitHub: **[Report a vulnerability](https://github.com/neul-labs/fast-langgraph/security/advisories/new)** (Security tab → "Report a vulnerability"). Please don't open a public issue. Expect an initial acknowledgement within 48 hours.

When reporting, please include:

- A description of the vulnerability and its potential impact
- Steps to reproduce, or a proof-of-concept where possible
- The affected version (or commit) of the project
- Any mitigations or workarounds you've identified

## Coordinated disclosure

We'll work with you to understand the issue, assess severity, and prepare a fix. We ask that you:

- Give a reasonable window for a fix to land before any public disclosure
- Avoid testing against shared infrastructure, third-party services, or other users' data
- Don't use the vulnerability beyond what's needed to demonstrate it

Once a fix is shipped, we're happy to credit the reporter in release notes unless they prefer to remain anonymous.

## Scope

This policy covers the source code in this repository. It does not cover:

- Third-party dependencies (please report those upstream first)
- Issues in user infrastructure caused by misconfiguration
- Vulnerabilities that require physical access to the system

## Safe use of cache and checkpoint data

Some cache and checkpoint paths serialize Python objects with `pickle`. Loading
pickle data from an untrusted source can execute arbitrary code. Treat cache and
checkpoint files as trusted application data:

- Only open files created and controlled by your own application.
- Do not accept cache or checkpoint files supplied by users or other untrusted parties.
- Do not share these files across different trust boundaries.
- Restrict filesystem permissions so only the application account and trusted operators can read or replace them.

This warning applies to persisted data as well as files copied from backups or other
systems. A file's location or extension does not make its contents safe.

## Supported versions

This project is under active development. Security fixes are typically applied to the `main` branch and the most recent tagged release. Older versions may not receive backports unless specifically requested.

## Out-of-scope research

We don't operate a bug bounty program. Reports are appreciated, and credit is given for valid findings, but we don't offer monetary rewards at this time.
