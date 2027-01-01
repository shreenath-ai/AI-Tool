"""The student test from the founder's PC must keep its safety settings."""
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[1] / "deploy" / "windows" / "start-beta.ps1").read_text(encoding="utf-8")


def test_beta_keeps_its_own_data_and_never_serves_the_local_detector():
    assert "'runtime\\beta'" in SCRIPT and "WRITINGLAB_MODELS = $models" in SCRIPT
    assert "models\\detector" not in SCRIPT.replace("$models\\detector", "")


def test_beta_uses_secure_settings_and_local_ports_only():
    assert "WRITINGLAB_SECURE_COOKIE = '1'" in SCRIPT and "TAVILY_API_KEY = $null" in SCRIPT
    assert "if ($Humanizer) { Start-Part 'model'" in SCRIPT
    assert "0.0.0.0" not in SCRIPT and "--public" not in SCRIPT


def test_going_online_requires_a_final_privacy_notice_owner_and_checked_tunnel():
    gate = SCRIPT.index("Not ready to go online")
    for needed in ("draft for review", "$accounts -lt 1", "$tunnelSha)"):
        assert SCRIPT.index(needed) < gate
    assert gate < SCRIPT.index("Start-Part 'tunnel'")
