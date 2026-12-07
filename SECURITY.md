# Security policy

## Reporting a vulnerability

Please don't open a public issue for a security problem.

Report it privately through GitHub: open the **Security** tab of this repository and choose **Report a vulnerability**. Include:

- what the problem is and which version or commit it affects;
- steps or a small script that reproduce it;
- what an attacker could do with it.

We'll acknowledge your report, keep you updated while we work on a fix, and credit you in the release notes if you'd like.

Please give us a reasonable time to fix the problem before you disclose it publicly.

## Supported versions

Security fixes go into the latest release. Please upgrade before reporting, in case the problem is already fixed.

## Scope

This policy covers the code in this repository: the `getai_sdk` library and the `getai` command line tool. This includes, for example:

- signing or verification of `X-UAIIP-Attestation` headers;
- handling of private keys, access tokens and the stored login;
- anything that could make the SDK send a credential somewhere it shouldn't go.

Problems in the getai.id or deepidv services themselves (the API, the MCP endpoint, the proof registry) are not fixed here. Report them the same way and we'll route them to the right team.

## What the SDK does to protect you

See the [Security notes](README.md#security-notes) in the README for how keys, tokens and attestations are handled, and what the SDK expects you to do in return (for example, to keep the organization API key away from AI agents and to pass `seen=` when you verify attestations).
