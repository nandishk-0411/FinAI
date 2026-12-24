"""The Azure setup script, with Azure itself replaced: it may only use a protected student subscription and the preview."""

import base64
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[2] / "worker" / "azure"
spec = importlib.util.spec_from_file_location("azure_worker", HERE / "azure_worker.py")
aw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aw)

GOOD_DB = f"postgresql://postgres.{aw.REF}:pw@aws-1-ap-south-1.pooler.supabase.com:6543/postgres"


def jwt(**claims):
    return "h." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".s"


@pytest.fixture
def azure(monkeypatch):
    world = {
        "policy": {"quotaId": "AzureForStudents_2018-01-01", "spendingLimit": "On"},
        "state": "Enabled",
        "regions": ["Central India", "southeastasia"],
        "blocked": set(),
        "service": "Registered",
        "cores": 4,
        "family": 4,
        "calls": [],
    }

    def az(*a, parse=True):
        world["calls"].append(a)
        if a[:2] == ("account", "show"):
            return {"id": "sub"}
        if a[0] == "rest":
            return {"state": world["state"], "subscriptionPolicies": world["policy"]}
        if a[:2] == ("provider", "show"):
            return {"registrationState": world["service"]}
        if a[:2] == ("policy", "assignment"):
            return [{"parameters": {"listOfAllowedLocations": {"value": world["regions"]}}}]
        if a[:2] == ("vm", "list-skus"):
            off = [{"type": "Location"}] if a[3] in world["blocked"] else []
            return [
                {"name": "Standard_B2als_v2", "family": "standardBasv2Family", "restrictions": off}
            ]
        if a[:2] == ("vm", "list-usage"):
            free = {"cores": world["cores"], "standardBasv2Family": world["family"]}
            return [
                {"name": {"value": k}, "limit": str(v), "currentValue": 0} for k, v in free.items()
            ]
        return None

    monkeypatch.setattr(aw, "az", az)
    monkeypatch.setattr(
        aw, "price", lambda region, size: 0.0246 if region == "centralindia" else 0.0472
    )
    return world


def changes(world):
    return [c for c in world["calls"] if {"create", "delete", "register", "update"} & set(c[:4])]


def test_check_prefers_central_india_and_creates_nothing(azure, capsys):
    cost, region, size, _ = aw.check()
    assert (region, size) == ("centralindia", "Standard_B2als_v2")
    assert cost == pytest.approx(24.25, abs=0.01)
    assert "spending limit ON" in capsys.readouterr().out and not changes(azure)


def test_another_allowed_region_when_central_india_is_blocked(azure):
    azure["blocked"] = {"centralindia"}
    assert aw.check()[1] == "southeastasia"


@pytest.mark.parametrize(
    "policy",
    [
        {"quotaId": "PayAsYouGo_2014-09-01", "spendingLimit": "Off"},
        {"quotaId": "AzureForStudents_2018-01-01", "spendingLimit": "Off"},
        {"quotaId": "AzureForStudents_2018-01-01", "spendingLimit": "CurrentPeriodOff"},
        {},
    ],
)
def test_refuses_when_money_could_be_charged(azure, policy):
    azure["policy"] = policy
    with pytest.raises(aw.Stop):
        aw.create()
    assert not changes(azure)


def test_refuses_a_disabled_subscription_and_too_few_processors(azure):
    azure["cores"] = 1
    with pytest.raises(aw.Stop, match="No 4 GB machine"):
        aw.check()
    azure["cores"], azure["family"] = 4, 0  # the limit of this machine type counts too
    with pytest.raises(aw.Stop, match="No 4 GB machine"):
        aw.check()
    azure["state"] = "Disabled"
    with pytest.raises(aw.Stop, match="not Enabled"):
        aw.check()


def test_a_new_account_is_told_to_switch_the_service_on(azure):
    azure["service"] = "NotRegistered"
    with pytest.raises(aw.Stop, match="not switched on"):
        aw.check()


def test_nothing_is_created_without_the_typed_price(azure, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    with pytest.raises(aw.Stop, match="Not confirmed"):
        aw.create()
    assert not changes(azure)


def test_the_machine_has_no_open_port_no_password_and_this_commit(azure, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "create for 24.25")
    aw.create()
    vm = next(c for c in azure["calls"] if c[:2] == ("vm", "create"))
    assert (
        vm[vm.index("--nsg-rule") + 1] == "NONE"
        and vm[vm.index("--authentication-type") + 1] == "ssh"
    )
    init = Path(vm[vm.index("--custom-data") + 1]).read_text()
    head = subprocess.run(
        ["git", "-C", str(HERE), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    assert f"checkout --detach {head}" in init and aw.REPO in init and "__" not in init
    assert "SUPABASE" not in init


def test_the_machine_downloads_this_project_and_no_other():
    url = subprocess.run(
        ["git", "-C", str(HERE), "remote", "get-url", "origin"], capture_output=True, text=True
    ).stdout
    assert url.strip().lower().removesuffix(".git").split("@")[-1].removeprefix("https://") == (
        aw.REPO.lower().removesuffix(".git").removeprefix("https://")
    )


def test_only_the_preview_database_is_accepted():
    assert aw.good_db(GOOD_DB) == GOOD_DB
    for hole in ("[YOUR-PASSWORD]", "[YOUR-DATABASE-PASSWORD]", "[your-database-password]"):
        text = GOOD_DB.replace(":pw@", f":{hole}@")
        assert ":a%40b%2F@" in aw.good_db(text, "a@b/")
        with pytest.raises(aw.Stop, match="password is needed"):
            aw.good_db(text)
    for bad in (
        GOOD_DB.replace(aw.REF, "x" * 20),
        GOOD_DB.replace(".pooler.supabase.com", ".example.com"),
        GOOD_DB.replace("aws-1", "evil.com/aws-1"),
        GOOD_DB + "?host=evil",
        "",
    ):
        with pytest.raises(aw.Stop):
            aw.good_db(bad)


def test_only_the_preview_service_key_is_accepted():
    good = jwt(ref=aw.REF, role="service_role")
    assert aw.good_key(good) == good
    for bad in (
        jwt(ref=aw.REF, role="anon"),
        jwt(ref="x" * 20, role="service_role"),
        "sb_publishable_x",
        "nonsense",
    ):
        with pytest.raises(aw.Stop):
            aw.good_key(bad)


def test_an_update_uses_this_commit_and_touches_no_key(azure, monkeypatch):
    sent = []
    monkeypatch.setattr(aw, "on_vm", lambda script: sent.append(script) or "STARTED")
    aw.update()
    assert aw.here() in sent[0] and "__COMMIT__" not in sent[0] and not changes(azure)


def test_the_machine_makes_the_masked_copies_and_keeps_outside_ai_off():
    settings = (HERE / "start_on_vm.sh").read_text().splitlines()
    assert "FINAI_PREPARE_MASKED=1" in settings  # the website on Vercel cannot make them itself
    assert "FINAI_AI_EXTERNAL=0" in settings and "FINAI_REAL_KYC_ALLOWED=0" in settings


def test_the_live_site_needs_a_typed_confirmation_and_its_own_keys(azure, monkeypatch):
    live_db = GOOD_DB.replace(aw.REF, aw.LIVE)
    live_key = jwt(ref=aw.LIVE, role="service_role")
    for db, key in ((live_db, live_key),):  # the plain connect never accepts them
        with pytest.raises(aw.Stop):
            aw.good_db(db)
        with pytest.raises(aw.Stop):
            aw.good_key(key)
    with pytest.raises(aw.Stop):
        aw.good_db(GOOD_DB, "", aw.LIVE)
    asked = []
    monkeypatch.setattr(aw, "connect", lambda *a: asked.append(a))
    for typed in (["yes"], ["move the reader to production", "all"]):
        monkeypatch.setattr("builtins.input", lambda _, t=typed: t.pop(0))
        with pytest.raises(aw.Stop):
            aw.connect_production()
    assert not asked
    for case in aw.BLOCKED:  # until confirmed
        typed = ["move the reader to production", f"APP-0a1b2c3d,{case}", "yes"]
        monkeypatch.setattr("builtins.input", lambda _: typed.pop(0))  # noqa: B023
        with pytest.raises(aw.Stop):
            aw.connect_production()
    assert not asked
    typed = ["move the reader to production", "APP-0a1b2c3d, APP-11112222"]
    monkeypatch.setattr("builtins.input", lambda _: typed.pop(0))
    aw.connect_production()
    assert asked == [("production", aw.LIVE, "APP-0a1b2c3d,APP-11112222")]


def test_the_start_script_and_the_check_name_the_same_two_projects():
    start, check = ((HERE / f).read_text() for f in ("start_on_vm.sh", "preview_check.py"))
    for ref in (aw.REF, aw.LIVE):
        assert ref in start and ref in check
    assert "previous.env" in start  # the way back


@pytest.fixture()
def machine(tmp_path):
    """The machine's folder, with a Docker and a Google that are only scripts. `answer` is Google's."""
    if not (shutil.which("sh") and shutil.which("openssl")):
        pytest.skip("needs a shell and openssl")
    home, bin_ = tmp_path / "kycbot", tmp_path / "bin"
    (home / "src/worker/azure").mkdir(parents=True)
    bin_.mkdir()
    for n in ("gemini_on_vm.sh", "run_reader.sh"):
        (home / "src/worker/azure" / n).write_bytes((HERE / n).read_bytes())
    for n, body in {
        "docker": f'echo "$@" >> "{(tmp_path / "docker.log").as_posix()}"',
        "curl": f'cat >/dev/null; echo "$@" >> "{(tmp_path / "curl.log").as_posix()}"; '
        f'cat "{(tmp_path / "answer").as_posix()}"',
    }.items():
        (bin_ / n).write_bytes(f"#!/bin/sh\n{body}\n".encode())
        (bin_ / n).chmod(0o755)
    (tmp_path / "answer").write_text("200")
    subprocess.run(
        ["openssl", "genrsa", "-out", str(home / "key.pem"), "2048"],
        check=True,
        capture_output=True,
    )
    pub = subprocess.run(
        ["openssl", "rsa", "-in", str(home / "key.pem"), "-pubout"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    env = {**os.environ, "KYCBOT_HOME": home.as_posix()}
    env["PATH"] = f"{bin_}{os.pathsep}{env['PATH']}"
    script = (home / "src/worker/azure/gemini_on_vm.sh").as_posix()

    def run(*args):
        r = subprocess.run(["sh", script, *args], env=env, capture_output=True, text=True)
        return r.stdout + r.stderr

    return home, tmp_path, pub, run


BEFORE = (
    "SUPABASE_DB_URL=kept\nFINAI_REAL_KYC_ALLOWED=0\nFINAI_AI_EXTERNAL=0\nFINAI_HOLD_CASES=APP-x\n"
)


def test_gemini_is_switched_on_and_off_on_the_machine_and_leaves_no_key(machine):
    home, tmp, pub, run = machine
    env, key = home / "worker.env", "made-up-gemini-key-0123456789"
    env.write_bytes(BEFORE.encode())
    out = run("on", aw.lock(key, pub))
    assert "ACCEPTED" in out and "STARTED" in out, out
    now = env.read_text().splitlines()
    assert {"FINAI_AI_EXTERNAL=1", "FINAI_LLM_PROVIDER=gemini", f"GEMINI_API_KEY={key}"} <= set(now)
    assert {"SUPABASE_DB_URL=kept", "FINAI_HOLD_CASES=APP-x"} <= set(now)
    assert "FINAI_AI_EXTERNAL=0" not in now
    asked = (tmp / "curl.log").read_text()
    assert asked.count("https://") == 1 and "/v1beta/models/gemini-3.5-flash-lite" in asked
    assert key not in out + asked + (tmp / "docker.log").read_text()  # not printed, not in `ps`

    assert "STARTED" in run("off")
    assert sorted(env.read_text().splitlines()) == sorted(BEFORE.splitlines())


def test_a_refused_gemini_key_or_real_documents_change_nothing(machine):
    home, tmp, pub, run = machine
    locked = aw.lock("made-up-gemini-key-0123456789", pub)
    assert "not connected" in run("on", locked)
    env = home / "worker.env"
    env.write_bytes(BEFORE.encode())
    (tmp / "answer").write_text("403")
    assert "REFUSED" in run("on", locked)
    env.write_bytes(BEFORE.replace("ALLOWED=0", "ALLOWED=1").encode())
    (tmp / "answer").write_text("200")
    assert "made-up documents only" in run("on", locked)
    assert env.read_text().count("GEMINI_API_KEY") == 0 and not (home / "new.env").exists()
    assert not (tmp / "docker.log").exists()  # the running reader was never touched


def test_gemini_needs_a_typed_confirmation(azure, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    with pytest.raises(aw.Stop):
        aw.gemini_on()
