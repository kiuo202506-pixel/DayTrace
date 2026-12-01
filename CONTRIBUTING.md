# Contributing to DayTrace · 昼迹

Thank you for your interest in contributing to DayTrace!

## Local Development Setup

```bash
# 1. Copy example config (gitignored)
cp config.example.json config.local.json

# 2. Install Git pre-commit privacy guard
python scripts/install_hooks.py

# 3. Backend (Python 3.10+)
pip install -r requirements.txt
python cli.py serve --host 127.0.0.1 --port 8320

# 4. Frontend hot-reload dev server (http://localhost:5173)
cd frontend
npm install
npm run dev
```

## Pre-PR Verification Checklist

Before opening a Pull Request, ensure all three checks pass locally:

```bash
# 1. Privacy, secret & path scanner
python scripts/privacy_guard.py

# 2. Cold-start & security smoke suite
python scripts/smoke_test.py

# 3. Frontend TypeScript & production bundle check
cd frontend && npx tsc --noEmit && npm run build
```

## Extending via Declarative Mods

Whenever possible, add new homepage widgets, domain verification benches, extraction prompts, or visual themes as self-contained JSON manifests under `plugins/<your-mod-id>/manifest.json` rather than hardcoding domain-specific logic into core views.

## License

By contributing to DayTrace, you agree that your contributions will be licensed under the [MIT License](LICENSE).
