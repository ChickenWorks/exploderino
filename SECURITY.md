# Security policy

exploderino reads untrusted documents and writes files, so security issues matter. The
protections it aims to provide are listed in [docs/safety.md](docs/safety.md).

## Supported versions

Only the latest release receives security fixes. Please check that a problem still happens
with the latest release before reporting it.

## Reporting a vulnerability

Please **don't open a public issue, pull request or discussion** for a security problem.
Report it privately through GitHub instead: on the repository's **Security** tab, choose
**Report a vulnerability**, or go straight to
[the private reporting form](https://github.com/ChickenWorks/exploderino/security/advisories/new).

Include:

- the exploderino version (`exploderino --version`), Python version and operating system,
- what an attacker can do, and the steps or a minimal file to reproduce it.

Don't send confidential documents; a small crafted file that reproduces the issue is best.

## What happens next

- You should get an acknowledgement within five working days.
- The maintainer confirms the problem, works on a fix, and agrees a disclosure date with you,
  normally within 90 days of your report.
- The fix is released together with a GitHub security advisory (with a CVE where
  appropriate) and a changelog entry. You're credited in the advisory, unless you'd rather not
  be.

## Scope

In scope: anything that lets a crafted document or exploded directory write or read files
outside the intended location, exhaust memory, disk or CPU beyond the documented limits, or
bypass a protection that [docs/safety.md](docs/safety.md) describes.

Out of scope: editing a digitally signed document, which invalidates its signature by design,
and the content of documents themselves (exploderino never runs macros or scripts).
