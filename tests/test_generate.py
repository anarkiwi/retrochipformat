"""The checked-in Rust modules follow the layouts."""

from tools import generate


def test_rust_is_current(capsys):
    assert generate.main(["--check"]) == 0
    assert capsys.readouterr().out == ""


def test_stale_files_are_found_and_written(tmp_path, monkeypatch, capsys):
    path = tmp_path / "a.rs"
    monkeypatch.setattr(generate, "ROOT", tmp_path)
    monkeypatch.setattr(generate, "outputs", lambda: {path: "fn a() {}\n"})
    assert generate.main(["--check"]) == 1 and not path.exists()
    assert generate.main([]) == 0 and path.read_text("utf-8") == "fn a() {}\n"
    assert generate.main(["--check"]) == 0
    assert capsys.readouterr().out.splitlines() == ["stale a.rs", "wrote a.rs"]
