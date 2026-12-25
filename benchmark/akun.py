"""Pengaman: pastikan `claude` di command line login ke paket yang dimaksud sebelum memakai kuotanya.

Login command line bisa berbeda dari login aplikasi desktop, jadi kuota yang terlihat di aplikasi belum tentu yang terpakai.

    python benchmark/akun.py          # lihat paket yang akan dipakai
    python benchmark/akun.py login    # login terpisah khusus benchmark, login command line yang biasa tidak berubah

Login terpisah disimpan di folder .claude-pro di home, di luar repo. Kalau folder itu tidak ada, dipakai login yang biasa.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

LOGIN = Path.home() / ".claude-pro"


def lingkungan() -> dict:
    """Variabel lingkungan untuk memanggil claude: tanpa effort titipan, dan dengan login terpisah kalau ada."""
    env = {a: b for a, b in os.environ.items() if a != "CLAUDE_EFFORT"}
    if LOGIN.is_dir():
        env["CLAUDE_CONFIG_DIR"] = str(LOGIN)
    return env


def alasan_tolak(status: dict, paket: str) -> str | None:
    if not status.get("loggedIn"):
        return "claude di command line belum login"
    ada = status.get("subscriptionType")
    if ada != paket:
        return f"claude di command line login ke paket '{ada}', bukan '{paket}'"
    return None


def status() -> dict:
    p = subprocess.run(["claude", "auth", "status"], capture_output=True, encoding="utf-8", env=lingkungan(), stdin=subprocess.DEVNULL, timeout=60)
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {}


def pastikan(paket: str) -> None:
    alasan = alasan_tolak(status(), paket)
    if alasan:
        raise SystemExit(f"BERHENTI: {alasan}. Tidak ada model yang dipanggil.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["login"]:
        LOGIN.mkdir(exist_ok=True)
        subprocess.run(["claude", "auth", "login", "--claudeai"], env=lingkungan())
    s = status()
    print(f"Login terpisah: {'ada' if LOGIN.is_dir() else 'tidak ada'} | sudah login: {bool(s.get('loggedIn'))} | paket: {s.get('subscriptionType')}")
