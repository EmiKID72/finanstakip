"""
Lightweight zero-dependency .env file loader for Secrets Isolation (Section 2.1).
Reads KEY=VALUE pairs from BASE_DIR/.env without overwriting already-set OS environment variables.
"""

import os
from pathlib import Path


def load_dotenv_file(env_path: Path) -> None:
    if not env_path.exists() or not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
