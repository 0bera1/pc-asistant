import subprocess
import sys
import main


def test_lock(tmp_path,monkeypatch):
    path = tmp_path / "app.lock"
    path.write_text("38248")
    monkeypatch.setattr(main, "LOCK_FILE", path)
    first = "import main,os; from pathlib import Path; main.LOCK_FILE=Path("+repr(str(path))+"); "
    assert main.single_instance()
    try:
        assert not main.single_instance()
        subprocess.run([sys.executable, "-B", "-c", first+"assert not main.single_instance()"],check=True)
    finally:
        main.release_lock()
    subprocess.run([sys.executable, "-B", "-c", first+"assert main.single_instance(); os._exit(0)"],check=True)
    assert main.single_instance()
    main.release_lock()
