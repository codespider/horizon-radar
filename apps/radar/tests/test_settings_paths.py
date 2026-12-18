import shutil
import subprocess
import sys
import textwrap
from pathlib import Path, PurePosixPath

import radar
from radar.settings import find_repo_root, resolve_config_dir

PACKAGE = Path(radar.__file__).parent
CONFIG = PACKAGE.parents[1] / "config"


def test_monorepo_defaults_are_unchanged():
    from radar import settings

    assert settings.DEFAULT_TOML_PATH == CONFIG / "settings.toml"
    assert settings.DEFAULT_PROMPT_PATH == CONFIG / "prompt.md"
    assert settings.REPO_ROOT == PACKAGE.parents[3]


def test_shallow_lambda_layout_does_not_index_past_the_root():
    # /var/task/radar made `.parents[1].parents[1]` raise IndexError before.
    shallow = Path(PurePosixPath("/var/task/radar"))
    assert find_repo_root(shallow) is None
    assert resolve_config_dir(shallow, None) == Path("/var/config")


def test_config_dir_beside_the_package_wins(tmp_path):
    (tmp_path / "radar").mkdir()
    (tmp_path / "config").mkdir()
    assert resolve_config_dir(tmp_path / "radar", None) == tmp_path / "config"


def test_override_wins(tmp_path):
    (tmp_path / "radar").mkdir()
    (tmp_path / "config").mkdir()
    assert resolve_config_dir(tmp_path / "radar", "/somewhere/else") == Path("/somewhere/else")


def test_loads_from_a_copy_outside_the_monorepo(tmp_path):
    """Zip layout: package and config side by side, no repo above them."""
    shutil.copytree(PACKAGE, tmp_path / "radar", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(CONFIG, tmp_path / "config", ignore=shutil.ignore_patterns("prompt.md"))
    script = textwrap.dedent(
        f"""
        import sys
        sys.path.insert(0, {str(tmp_path)!r})
        from radar import settings
        assert settings.REPO_ROOT is None, settings.REPO_ROOT
        assert settings.DEFAULT_ENV_PATH is None
        assert settings.DEFAULT_TOML_PATH == __import__("pathlib").Path({str(tmp_path / "config" / "settings.toml")!r})
        s = settings.Settings(openrouter_api_key="k", nvidia_api_key="k", database_url="postgresql://x/y")
        assert s.radar.story_limit > 0
        """
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, cwd=tmp_path, check=False
    )
    assert result.returncode == 0, result.stderr
