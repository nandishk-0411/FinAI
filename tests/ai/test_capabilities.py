from finai.ai.capabilities import capability_report, main, summary


def test_capability_report_shape_and_cli_exit_code(capsys, monkeypatch):
    rep = capability_report()
    assert {
        "docling",
        "ocr_engines",
        "languages_available",
        "models",
        "writable_dirs",
        "memory",
        "status",
    } <= set(rep)
    assert rep["status"] in ("ready", "degraded", "not_ready")
    assert "status" not in summary(rep) or isinstance(summary(rep), str)
    code = main(["--check"])
    assert code == (1 if rep["status"] == "not_ready" else 0)
    assert '"status"' in capsys.readouterr().out
    monkeypatch.setenv("FINAI_OCR_LANGS", "en,xx")
    assert any("language_xx" in d for d in capability_report()["degraded"])
