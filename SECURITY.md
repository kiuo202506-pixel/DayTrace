# Security & Privacy Policy

DayTrace (`昼迹`) is designed as a **local-first** personal audio, voiceprint, and classroom knowledge workbench. Audio recordings, 192-dimensional speaker embeddings, and SQLite databases remain on your own machine by default.

## Built-in Security Controls

1. **Loopback-Only Default & Automatic LAN Token**:
   - `python cli.py serve` binds to `127.0.0.1:8320` by default, protected by `Host` (anti-DNS-rebinding) and `Origin` (anti-CSRF) checks.
   - When bound to a non-loopback interface (e.g., `--host 0.0.0.0` for mobile PWA or Docker), DayTrace automatically requires `DAYTRACE_API_TOKEN` (generating a random session token on startup if unset).
2. **External Data Vault (`config.local.json`)**:
   - Keep `data_dir` and `private_plugins_dir` outside the Git working tree via `config.local.json` (gitignored and dockerignored).
3. **Interactive Demo Mode Airgap (`?demo=1`)**:
   - Appending `?demo=1` activates a full read/write sandbox that serves synthetic demo courses/voiceprints and blocks mutating API calls from touching local SQLite data or host LLM keys.
4. **Pre-Commit Privacy Scanner**:
   - Run `python scripts/install_hooks.py` once after cloning so `scripts/privacy_guard.py` scans every commit for accidental API tokens, local drive paths, or `.db`/audio files.

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities. Report security findings privately via GitHub Security Advisories ("Report a vulnerability" in the repository's **Security** tab) with reproduction steps and affected endpoints.
