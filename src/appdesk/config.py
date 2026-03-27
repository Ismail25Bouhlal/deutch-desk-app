"""Global application configuration handling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


@dataclass(slots=True)
class AppConfig:
    root_dir: Path
    data_dir: Path
    db_path: Path
    encryption_key_path: Path
    playwright_cache: Path
    credentials_path: Path

    connectors_enabled: tuple[str, ...]

    @classmethod
    def load(cls, root_dir: Path) -> "AppConfig":
        env = dotenv_values(root_dir / ".env")
        data_dir = Path(env.get("APPDESK_DATA", root_dir / "data"))
        db_path = Path(env.get("APPDESK_DB", data_dir / "appdesk.db"))
        encryption_key_path = Path(env.get("APPDESK_KEY", data_dir / "key.bin"))
        playwright_cache = Path(env.get("PLAYWRIGHT_CACHE", data_dir / "playwright"))
        connectors = env.get("APPDESK_CONNECTORS", "").split(",")
        connectors_enabled = tuple(filter(None, (c.strip() for c in connectors)))
        credentials_path = Path(env.get("APPDESK_CREDENTIALS", data_dir / "credentials.bin"))

        data_dir.mkdir(parents=True, exist_ok=True)
        playwright_cache.mkdir(parents=True, exist_ok=True)
        credentials_path.parent.mkdir(parents=True, exist_ok=True)

        return cls(
            root_dir=root_dir,
            data_dir=data_dir,
            db_path=db_path,
            encryption_key_path=encryption_key_path,
            playwright_cache=playwright_cache,
            credentials_path=credentials_path,
            connectors_enabled=connectors_enabled,
        )
