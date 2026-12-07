# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0] - 2026-12-07

First public release.

### Added

- `GetaiClient` and `AsyncGetaiClient` for operators: register, get, list, suspend, resume and revoke AI agents, and add, list and revoke their keys.
- `AgentKey`: generate, load and save Ed25519 and EC P-256 keys, with private key files written 0600 and replaced atomically.
- `AgentIdentity` for a running AI agent: access tokens renewed before they expire, DPoP proofs, auth objects for `httpx` and `httpx2`, and `mcp_session()` (with the `mcp` extra).
- `X-UAIIP-Attestation` signing (`attestation_auth`, `attest`) and verification (`verify_attestation`, `async_verify_attestation`) with replay protection through `seen=`.
- `lookup` and `async_lookup`: the public check of any ASID, with no credentials.
- The `getai` command line tool: `login`, `logout`, `voc`, `agents`, `keys` (including `keys rotate`) and `lookup`.
- One error hierarchy under `GetaiError`, typed models, and typed package metadata (`py.typed`).
- Environment variables `GETAI_API_KEY`, `GETAI_PRIVATE_KEY`, `GETAI_BASE_URL`, `GETAI_MCP_BASE_URL` and `GETAI_PROOF_API`.
- Support for Python 3.10 to 3.13 and MCP Python SDK 1.24 and later, including 2.x.
