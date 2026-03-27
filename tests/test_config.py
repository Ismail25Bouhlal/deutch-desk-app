from pathlib import Path

from appdesk.config import AppConfig


def test_config_load(tmp_path: Path) -> None:
    cfg = AppConfig.load(tmp_path)
    assert cfg.data_dir.exists()
    assert cfg.db_path.parent == cfg.data_dir
