import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ffp_bridge import _build_ffp_subprocess_env  # noqa: E402


def test_ffp_subprocess_can_import_parent_server_from_isolated_cwd(tmp_path):
    """Regression: FFP's copied temp checkout must still find Framework-Patcher/server.py."""
    rom_dir = tmp_path / "rom"
    out_dir = tmp_path / "out"
    rom_dir.mkdir()
    out_dir.mkdir()

    # Mirror ffp_bridge: execute from a copy of the vendor project outside ROOT.
    run_repo = tmp_path / "ffp_work"
    shutil.copytree(ROOT / "vendor" / "FrameworkForgePatcher", run_repo)

    env = _build_ffp_subprocess_env(rom_dir, out_dir)
    # Do not let a CI runner's workspace variable accidentally make this test pass.
    env.pop("GITHUB_WORKSPACE", None)
    env["PYTHONPATH"] = str(run_repo)

    probe = (
        "from pathlib import Path; "
        "from patcher.settings_patcher import _load_server_module; "
        "m = _load_server_module(); "
        "assert Path(m.__file__).resolve() == Path(__import__('os').environ['FRAMEWORK_PATCHER_ROOT'], 'server.py').resolve(); "
        "assert hasattr(m, 'BinaryAxml'); "
        "print(m.__file__)"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=run_repo,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert str((ROOT / "server.py").resolve()) in result.stdout
