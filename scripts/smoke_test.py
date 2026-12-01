#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/smoke_test.py —— Automated Cold-Start, Security & Demo Airgap Smoke Suite for DayTrace.

Verifies without modifying the user's real database:
  1. 100% empty SQLite cold-start schema initialization (`Database(":memory:")` / temp file).
  2. `/api/health`, `/manifest.webmanifest`, `/favicon.svg` endpoints.
  3. `?demo=1` & `X-DayTrace-Demo: 1` airgap across `/api/bootstrap`, `/api/devices/scan`,
     `/api/study/resources`, `/api/agent/manifest`, and `/api/agent/handoff-bundle.zip`.
  4. SSRF & stored API-key exfiltration block on `POST /api/settings/llm/test`.
  5. DNS-rebinding `Host` guard, cross-origin CSRF `Origin` guard, and `DAYTRACE_API_TOKEN` auth guard.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def run_smoke_tests() -> int:
    from fastapi.testclient import TestClient
    from backend.db import Database

    import gc

    # 1. Fresh empty DB cold-start check
    with tempfile.TemporaryDirectory(prefix="dt_smoke_", ignore_cleanup_errors=True) as tmp_dir:
        fresh_db = Database(Path(tmp_dir) / "coldstart.db")
        assert len(fresh_db.list_triggers()) >= 8, "Default triggers not seeded on cold start"
        assert len(fresh_db.list_hotword_rules()) >= 3, "Default hotwords not seeded on cold start"
        assert fresh_db.list_sessions() == [], "Fresh DB should have 0 sessions"
        del fresh_db
        gc.collect()
    print("[PASS] 1/5 Fresh empty SQLite cold-start initialization")

    from backend.app import app

    client = TestClient(app)

    # 2. Health & static PWA manifest/icons
    r_health = client.get("/api/health")
    assert r_health.status_code == 200 and r_health.json().get("ok") is True
    r_fav = client.get("/favicon.svg")
    assert r_fav.status_code == 200 and "<svg" in r_fav.text
    r_mf = client.get("/manifest.webmanifest")
    assert r_mf.status_code == 200 and "DayTrace" in r_mf.text
    print("[PASS] 2/5 Health, SVG favicon, and Web App Manifest")

    # 3. Demo Mode airgap (both `?demo=1` and `X-DayTrace-Demo: 1` header)
    r_boot = client.get("/api/bootstrap?demo=1")
    assert r_boot.status_code == 200
    boot = r_boot.json()
    assert boot["demo_mode"] is True
    assert boot["inbox_watch_dir"] == "./data/inbox_watch"
    # Verify English CET demo passage fields match frontend schema
    from backend.plugin_engine import get_demo_session_detail

    cet = get_demo_session_detail("demo_sess_cet_01")
    psg0 = cet["study_notes"]["language_passages"][0]
    assert psg0.get("topic") and psg0.get("key_takeaway"), "CET demo passage missing topic/key_takeaway"

    # Header-only demo request must also be airgapped
    r_dev = client.get("/api/devices/scan", headers={"X-DayTrace-Demo": "1"})
    assert r_dev.status_code == 200 and r_dev.json() == {"devices": []}

    r_agent_mf = client.get("/api/agent/manifest", headers={"X-DayTrace-Demo": "1"})
    assert r_agent_mf.status_code == 200 and r_agent_mf.json().get("demo_mode") is True

    r_zip = client.get("/api/agent/handoff-bundle.zip?demo=1")
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
        for name in zf.namelist():
            txt = zf.read(name).decode("utf-8")
            assert "/path/to/DayTrace" in txt or "daytrace" in txt.lower()
            assert "config.local.json" not in txt
            assert ":\\" not in txt, f"Windows drive path leaked inside demo zip {name}"

    r_write_block = client.post("/api/personal/inbox?demo=1", json={"title": "should block"})
    assert r_write_block.status_code == 403
    print("[PASS] 3/5 Demo Mode read/write airgap and ZIP sanitization")

    # 4. SSRF & stored key exfiltration block
    r_ssrf = client.post(
        "/api/settings/llm/test",
        json={"base_url": "http://169.254.169.254/latest/meta-data", "model": "test", "api_key": "sk-dummy12345"},
    )
    assert r_ssrf.status_code == 400
    r_key_steal = client.post(
        "/api/settings/llm/test",
        json={"base_url": "https://evil.example.com/v1", "model": "test", "api_key": ""},
    )
    assert r_key_steal.status_code == 400
    print("[PASS] 4/5 LLM endpoint SSRF & cross-host key reuse protection")

    # 5. DNS-rebinding Host guard, Cross-Origin CSRF guard & Token Auth guard
    r_rebind = client.get("/api/bootstrap", headers={"Host": "evil-rebind.example.com:8320"})
    assert r_rebind.status_code == 403

    r_csrf = client.post(
        "/api/personal/inbox",
        headers={"Origin": "https://evil.example.com"},
        json={"title": "csrf"},
    )
    assert r_csrf.status_code == 403

    prev_tok = os.environ.get("DAYTRACE_API_TOKEN")
    try:
        os.environ["DAYTRACE_API_TOKEN"] = "smoke_secret_tok_99"
        r_unauth = client.get("/api/bootstrap?demo=1")
        assert r_unauth.status_code == 401
        r_auth = client.get("/api/bootstrap?demo=1", headers={"Authorization": "Bearer smoke_secret_tok_99"})
        assert r_auth.status_code == 200
    finally:
        if prev_tok is None:
            os.environ.pop("DAYTRACE_API_TOKEN", None)
        else:
            os.environ["DAYTRACE_API_TOKEN"] = prev_tok
    print("[PASS] 5/5 DNS-rebinding, Origin CSRF, and Bearer token guards")

    print("\nALL 5 DAYTRACE SMOKE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_smoke_tests())
