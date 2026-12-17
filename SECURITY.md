# Security policy

## Report a vulnerability privately

We review reports against the latest commit on `main`. Older revisions and
historical deployment examples have no separate security maintenance branch.
If you found a problem on an older revision, include its commit ID. You do
not need to reproduce it on a live deployment.

1. Open [Security → Advisories](https://github.com/filippo82/nvidia-agent-toolkit-101/security/advisories)
   and choose **Report a vulnerability** if available. Follow
   [GitHub's private reporting instructions](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability).
2. If that option is unavailable, use an existing private maintainer contact.
   If you have none, [open an issue](https://github.com/filippo82/nvidia-agent-toolkit-101/issues/new)
   with only the request “Please provide a private channel for a security report.”
   Wait for a private channel before sharing any details.
3. Keep technical details, reproduction steps and proposed fixes out of public
   issues, pull requests and CI logs until disclosure is coordinated.

### What to send privately

- Affected commit, OS, engine and relevant component versions.
- The security boundary you expected, what happened and who could be affected.
- The smallest safe reproduction using synthetic data, if available.
- Sanitized evidence and any mitigation you have already applied.

Never include a working credential, complete environment file, private prompt,
raw trace, sandbox backup or full evaluation artifact. Replace sensitive values
with placeholders even in private reports.

## If a credential was exposed

Revoke or rotate it at the issuing provider immediately. Check recent usage
and billing, update the private credential source and follow the
[credential recovery guidance](docs/operations.md#credentials-and-artifacts).
Removing a file or editing a commit cannot invalidate a leaked credential.
If the value reached GitHub, notify the maintainers privately with the affected
commit or workflow run ID. Coordinate cleanup of retained copies before
publishing further changes.

## Scope and responsible testing

This project configures NemoClaw and OpenShell, builds the custom images,
integrates Hermes and serves local reports. We welcome reports about unsafe
defaults, unexpected access to host files or networks, credential disclosure
and accidental publication of private reports. See the
[security model](docs/architecture.md#security-model) and
[sandbox policies](docs/policies.md).

Test only in an isolated environment you own or have explicit permission to
use. Avoid real credentials, third-party systems and other people's data.
Stop if you encounter unexpected private information. Keep the dashboard
on loopback and avoid destructive tests against an existing deployment.

For a flaw in an upstream component, use that project's private security
channel. Notify this repository privately as well if our configuration or
pinned version is affected. This independent project cannot handle reports
on behalf of NVIDIA or other upstream maintainers.
