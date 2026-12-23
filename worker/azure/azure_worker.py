"""Set up the document reader on one small Azure for Students machine, for one database at a time.

Run in Azure Cloud Shell (Bash):  python3 worker/azure/azure_worker.py check
  check      look only: subscription, spending protection, regions, sizes, price. Creates nothing.
  create     make the machine, after you type the confirmation shown. This spends student credit.
  connect    ask for the two preview keys, encrypt them for the machine, start the reader.
  connect-production   the same with the live site's keys, after you type a confirmation. The preview then has no reader.
  go-back    use the keys from before the last connect again (after connect-production: the preview).
  status     is the machine on, is the image built, is the reader running?
  gemini-on / gemini-off   let the reader use Google Gemini on made-up documents (asks for the key), or stop it
             and remove the key. Connecting to a project again always starts with Gemini off.
  update     rebuild the reader from the commit checked out here, keeping its keys.
  stop/start switch the machine off or on (off: only the disk and address cost).
  open-ssh / close-ssh   allow SSH from this Cloud Shell only, with a key; closed again by close-ssh.
  delete     remove everything this script made.
Everything lives in one resource group. No inbound port is open unless open-ssh is used.
"""

import base64
import json
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "https://github.com/nandishk-0411/FinAI.git"
GROUP, VM, NSG = "kycbot-worker-preview", "kycbot-worker", "kycbot-workerNSG"
SIZES = ("Standard_B2als_v2", "Standard_B2ls_v2", "Standard_B2s")  # 2 processors, 4 GB, x86
FAVOURITE = "centralindia"
HOURS, IP_HOUR, DISK_MONTH = (
    730,
    0.005,
    2.64,
)  # address and 32 GB disk, the highest of the regions checked 23 Dec 2026
REF = "duupnlwjavjvofjsjqki"  # kycbot-expo-preview
LIVE = "xzkbwcqskmdhwsskehnp"  # the live site; only connect-production uses it
BLOCKED = ("APP-de79d165", "APP-faa6a2db")  # the same two as in start_on_vm.sh
GEMINI = "/opt/kycbot/src/worker/azure/gemini_on_vm.sh"
HOLE = re.compile(r"\[YOUR-(?:DATABASE-)?PASSWORD\]", re.I)  # Supabase has used both


def pooler(ref):
    return re.compile(
        rf"postgres(?:ql)?://postgres\.{ref}:(.+)@[a-z0-9.-]+\.pooler\.supabase\.com:(?:6543|5432)/postgres"
    )


class Stop(Exception):
    """A plain reason to go no further."""


def az(*args, parse=True):
    r = subprocess.run(["az", *args, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        raise Stop("Azure said: " + (r.stderr.strip() or "unknown error")[-1500:])
    return json.loads(r.stdout) if parse and r.stdout.strip() else None


def subscription():
    """Only a student subscription with its spending limit on may be used."""
    sid = az("account", "show")["id"]
    sub = az(
        "rest",
        "--method",
        "get",
        "--url",
        f"https://management.azure.com/subscriptions/{sid}?api-version=2022-12-01",
    )
    rules = sub.get("subscriptionPolicies", {})
    if not rules.get("quotaId", "").startswith("AzureForStudents"):
        raise Stop(
            f"This subscription is not Azure for Students (it says {rules.get('quotaId') or 'nothing'}). Stopped."
        )
    if sub.get("state") != "Enabled":
        raise Stop(f"The subscription is {sub.get('state')}, not Enabled. Stopped.")
    if rules.get("spendingLimit") != "On":
        raise Stop("The spending limit is not On, so money could be charged. Stopped.")
    return sid


def allowed_regions():
    """The regions this student account is limited to, or None when no limit is found."""
    found = []
    for a in az("policy", "assignment", "list") or []:
        for name, p in (a.get("parameters") or {}).items():
            if "allowedlocations" in name.lower():
                found.append({r.lower().replace(" ", "") for r in p.get("value") or []})
    return set.intersection(*found) if found else None


def price(region, size):
    q = (
        f"serviceName eq 'Virtual Machines' and armRegionName eq '{region}' "
        f"and armSkuName eq '{size}' and priceType eq 'Consumption'"
    )
    url = "https://prices.azure.com/api/retail/prices?" + urllib.parse.urlencode({"$filter": q})
    with urllib.request.urlopen(url, timeout=30) as r:
        items = json.load(r)["Items"]
    skip = ("Windows", "Cloud Services", "Spot", "Low Priority")
    return min(
        (
            i["retailPrice"]
            for i in items
            if not any(s in i["productName"] + i["meterName"] for s in skip)
        ),
        default=None,
    )


def usable_sizes(region):
    """{size: its processor family} for the sizes this subscription may use here."""
    skus = az(
        "vm", "list-skus", "--location", region, "--resource-type", "virtualMachines", "--all"
    )
    ok = {
        k["name"]: k["family"]
        for k in skus
        if not any(r["type"] == "Location" for r in k["restrictions"])
    }
    return {s: ok[s] for s in SIZES if s in ok}


def cores_left(region):
    """Free processors by limit name, lower case: `cores` for all, and one for each family."""
    return {
        u["name"]["value"].lower(): int(u["limit"]) - int(u["currentValue"])
        for u in az("vm", "list-usage", "--location", region)
    }


def monthly(hour):
    return hour * HOURS + IP_HOUR * HOURS + DISK_MONTH


def options():
    """Every usable (monthly cost, region, size), Central India first, then the cheapest."""
    allowed = allowed_regions()
    print("Allowed regions:", ", ".join(sorted(allowed)) if allowed else "no limit found")
    regions = sorted(allowed or {FAVOURITE}, key=lambda r: (r != FAVOURITE, r))
    out = []
    for region in regions:
        try:
            sizes, left = usable_sizes(region), cores_left(region)
        except Stop as e:
            print(f"  {region}: could not be checked. {str(e)[:200]}")
            continue
        print(f"  {region}: processors free in total: {left.get('cores', 0)}")
        if not sizes:
            print("    no 4 GB size offered")
        for size, family in sizes.items():
            free = min(left.get("cores", 0), left.get(family.lower(), 0))
            print(f"    {size}: processors free for it: {free}, needed: 2")
            if free >= 2 and (hour := price(region, size)) is not None:
                out.append((monthly(hour), region, size, hour))
    return sorted(out, key=lambda o: (o[1] != FAVOURITE, o[0]))


def check():
    subscription()
    print("Subscription: Azure for Students, enabled, spending limit ON.")
    if (az("provider", "show", "-n", "Microsoft.Compute") or {}).get(
        "registrationState"
    ) != "Registered":
        raise Stop(
            "Azure's machine service is not switched on for this account yet, so no processors are "
            "listed. It is free:\n  az provider register -n Microsoft.Compute --wait"
        )
    found = options()
    if not found:
        raise Stop("No 4 GB machine is available to this subscription. Nothing was created.")
    cost, region, size, hour = found[0]
    print(f"\nBest choice: {size} (2 processors, 4 GB) in {region}")
    print(f"  machine  ${hour * HOURS:6.2f} a month (${hour} an hour)")
    print(f"  address  ${IP_HOUR * HOURS:6.2f} a month")
    print(f"  disk     ${DISK_MONTH:6.2f} a month (32 GB, plus a few cents of use)")
    print(
        f"  TOTAL    ${cost:6.2f} a month, ${cost / 30.4:.2f} a day, about {100 / cost:.1f} months on $100"
    )
    print("Taxes, if any, are extra. Nothing was created.")
    return found[0]


def here():
    return subprocess.run(
        ["git", "-C", str(HERE), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def create():
    cost, region, size, _ = check()
    commit = here()
    phrase = f"create for {cost:.2f}"
    if input(f"\nThis spends student credit. To go ahead type:  {phrase}\n> ").strip() != phrase:
        raise Stop("Not confirmed. Nothing was created.")
    init = (
        (HERE / "cloud-init.yaml")
        .read_text()
        .replace("__REPO__", REPO)
        .replace("__COMMIT__", commit)
    )
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        f.write(init)
    for provider in ("Microsoft.Compute", "Microsoft.Network"):
        az("provider", "register", "--namespace", provider, "--wait", parse=False)
    az(
        "group",
        "create",
        "--name",
        GROUP,
        "--location",
        region,
        "--tags",
        "project=kycbot",
        "use=preview",
    )
    az(
        *(
            "vm",
            "create",
            "--resource-group",
            GROUP,
            "--name",
            VM,
            "--location",
            region,
            "--size",
            size,
        ),
        *("--image", "Canonical:ubuntu-24_04-lts:server:latest", "--admin-username", "kycbot"),
        *(
            "--authentication-type",
            "ssh",
            "--generate-ssh-keys",
            "--nsg",
            NSG,
            "--nsg-rule",
            "NONE",
        ),
        *(
            "--public-ip-sku",
            "Standard",
            "--os-disk-size-gb",
            "32",
            "--storage-sku",
            "StandardSSD_LRS",
        ),
        *(
            "--os-disk-delete-option",
            "Delete",
            "--nic-delete-option",
            "Delete",
            "--custom-data",
            f.name,
        ),
    )
    print("Machine created. It is now building the reader (about 10 to 20 minutes). Run: status")


def on_vm(script):
    args = [
        "vm",
        "run-command",
        "invoke",
        "-g",
        GROUP,
        "-n",
        VM,
        "--command-id",
        "RunShellScript",
        "--scripts",
        script,
    ]
    text = az(*args)["value"][0]["message"]
    return text.split("[stdout]", 1)[-1].strip()


def status():
    view = az("vm", "get-instance-view", "-g", GROUP, "-n", VM)["instanceView"]["statuses"]
    state = view[-1]["displayStatus"]
    print("Machine:", state)
    if state != "VM running":
        return
    print(
        on_vm(
            "cd /opt/kycbot; [ -f image-ready ] && echo 'Image: ready' || { echo 'Image: not ready yet'; "
            "cloud-init status; tail -n 3 build.log; }\n"
            "docker ps -a --filter name=kycbot-worker --format 'Reader: {{.Status}}'\n"
            "docker logs --tail 5 kycbot-worker 2>&1 | sed -E 's#postgres(ql)?://[^ ]+#[hidden]#g'; free -m | sed -n 2p; df -h / | tail -1"
        )
    )


def update():
    commit = here()
    print("Rebuilding on the machine; this can take 20 minutes. Files wait in the queue meanwhile.")
    print(on_vm((HERE / "update_on_vm.sh").read_text().replace("__COMMIT__", commit)))


def ask(label):
    """Read one secret, showing a dot for each character."""
    import termios
    import tty

    print(label)
    fd, got = sys.stdin.fileno(), ""
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        while (ch := sys.stdin.read(1)) not in ("\n", "\r", ""):
            if ch in ("\x7f", "\b"):
                got = got[:-1]
                sys.stdout.write("\b \b")
            else:
                got += ch
                sys.stdout.write("\u2022")
            sys.stdout.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    print(f"  ({len(got)} characters)")
    return got.strip().strip("\"'")


def good_db(text, password="", ref=REF):
    if HOLE.search(text):
        if not password:
            raise Stop("The database password is needed as well. Nothing was sent.")
        text = HOLE.sub(lambda _: urllib.parse.quote(password, safe=""), text)
    if not pooler(ref).fullmatch(text):
        raise Stop(
            "That is not the Transaction pooler string of the chosen project. Nothing was sent."
        )
    return text


def good_key(key, ref=REF):
    if re.fullmatch(r"sb_secret_[\w-]+", key):
        return key  # does not name its project; the machine proves it against the project before starting
    try:
        part = key.split(".")[1]
        d = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError):
        raise Stop("That does not look like a service_role key. Nothing was sent.") from None
    if d.get("ref") != ref:
        raise Stop("That key is not for the chosen project. Nothing was sent.")
    if d.get("role") != "service_role":
        raise Stop("That is the public key. Copy the service_role key. Nothing was sent.")
    return key


def lock(secret, public_key):
    """Encrypt for the machine: only its own private key opens it, so Azure's command record holds no key."""
    with tempfile.TemporaryDirectory() as d:
        pub = Path(d) / "pub.pem"
        pub.write_text(public_key)
        opts = ["-pkeyopt", "rsa_padding_mode:oaep", "-pkeyopt", "rsa_oaep_md:sha256"]
        cmd = ["openssl", "pkeyutl", "-encrypt", "-pubin", "-inkey", str(pub), *opts]
        return base64.b64encode(
            subprocess.run(cmd, input=secret.encode(), capture_output=True, check=True).stdout
        ).decode()


def machine_key():
    subscription()
    seen = on_vm(
        "cd /opt/kycbot && [ -f image-ready ] && openssl rsa -in key.pem -pubout 2>/dev/null"
    )
    found = re.search(r"-----BEGIN PUBLIC KEY-----.+?-----END PUBLIC KEY-----", seen, re.S)
    if not found:
        raise Stop("The reader is not built yet. Run status, and try again when it says ready.")
    return found.group(0) + "\n"


def report(out):
    lines = [x for x in out.splitlines() if x.startswith(("ACCEPTED", "REFUSED", "STARTED"))]
    print("\n".join(lines) or "It did not start. Run status and tell Claude what it shows.")


def connect(project="preview", ref=REF, cases=""):
    pub = machine_key()
    text = ask(f"{project.capitalize()} connection string (Transaction pooler), then Enter:")
    db = good_db(text, ask("Database password, then Enter:") if HOLE.search(text) else "", ref)
    key = good_key(ask(f"{project.capitalize()} service_role key, then Enter:"), ref)
    out = on_vm(
        f"sh /opt/kycbot/src/worker/azure/start_on_vm.sh '{lock(db, pub)}' '{lock(key, pub)}' {project} '{cases}' 2>&1"
    )
    report(out)


def connect_production():
    print("This moves the one reader to the LIVE site. The preview will have no reader.")
    phrase = "move the reader to production"
    if input(f"To go ahead type:  {phrase}\n> ").strip() != phrase:
        raise Stop("Not confirmed. Nothing was changed.")
    cases = input("Old cases it may read, with commas (Enter for none):\n> ").replace(" ", "")
    if cases and not re.fullmatch(r"APP-[0-9a-f]{8}(,APP-[0-9a-f]{8})*", cases):
        raise Stop("That is not a list of case numbers. Nothing was changed.")
    for case in BLOCKED:
        if case in cases:
            phrase = f"the photos in {case} are made up"
            if input(f"{case} is blocked. To release it type:  {phrase}\n> ").strip() != phrase:
                raise Stop("Not confirmed. Nothing was changed.")
    connect("production", LIVE, cases)


def gemini_on():
    print("The reader's agents will send masked text of made-up documents to Google Gemini.")
    phrase = "turn Gemini on"
    if input(f"To go ahead type:  {phrase}\n> ").strip() != phrase:
        raise Stop("Not confirmed. Nothing was changed.")
    pub = machine_key()
    key = ask("Gemini API key, then Enter:")
    if not re.fullmatch(r"[A-Za-z0-9._-]{20,200}", key):
        raise Stop("That does not look like a Gemini key. Nothing was sent.")
    report(on_vm(f"sh {GEMINI} on '{lock(key, pub)}' 2>&1"))


def gemini_off():
    report(on_vm(f"sh {GEMINI} off 2>&1"))


def go_back():
    print(
        on_vm(
            "cd /opt/kycbot && [ -f previous.env ] || { echo 'There are no earlier keys.'; exit 0; }\n"
            "mv previous.env worker.env && sh src/worker/azure/run_reader.sh && { grep KYCBOT_PROJECT worker.env || echo KYCBOT_PROJECT=preview; }"
        )
    )


def open_ssh():
    with urllib.request.urlopen("https://api.ipify.org", timeout=15) as r:
        me = r.read().decode().strip()
    if not re.fullmatch(r"\d+(\.\d+){3}", me):
        raise Stop("Could not find this Cloud Shell's address. Nothing was opened.")
    az(
        *(
            "network",
            "nsg",
            "rule",
            "create",
            "-g",
            GROUP,
            "--nsg-name",
            NSG,
            "-n",
            "ssh-one-address",
            "--priority",
            "300",
        ),
        *(
            "--access",
            "Allow",
            "--protocol",
            "Tcp",
            "--destination-port-ranges",
            "22",
            "--source-address-prefixes",
            f"{me}/32",
        ),
    )
    pub = (
        Path.home() / ".ssh" / "id_rsa.pub"
    )  # Cloud Shell forgets its files, so a new key may be needed
    if not pub.exists():
        subprocess.run(
            [
                "ssh-keygen",
                "-q",
                "-t",
                "rsa",
                "-b",
                "4096",
                "-N",
                "",
                "-f",
                str(pub.with_suffix("")),
            ],
            check=True,
        )
    az("vm", "user", "update", "-g", GROUP, "-n", VM, "-u", "kycbot", "--ssh-key-value", str(pub))
    ip = az("vm", "show", "-d", "-g", GROUP, "-n", VM)["publicIps"]
    print(f"Open to this Cloud Shell only.  ssh kycbot@{ip}\nWhen finished run: close-ssh")


def close_ssh():
    az(
        "network",
        "nsg",
        "rule",
        "delete",
        "-g",
        GROUP,
        "--nsg-name",
        NSG,
        "-n",
        "ssh-one-address",
        parse=False,
    )
    print("SSH is closed.")


def stop():
    az("vm", "deallocate", "-g", GROUP, "-n", VM, parse=False)
    print(
        f"Machine off. The disk and address still cost about ${IP_HOUR * HOURS + DISK_MONTH:.2f} a month."
    )


def start():
    az("vm", "start", "-g", GROUP, "-n", VM, parse=False)
    print("Machine on. The reader starts by itself.")


def delete():
    if (
        input(
            f"This permanently deletes the machine and its disk ({GROUP}). Type:  delete\n> "
        ).strip()
        != "delete"
    ):
        raise Stop("Not confirmed. Nothing was deleted.")
    az("group", "delete", "--name", GROUP, "--yes", parse=False)
    print("Deleted. Nothing is left to cost anything.")


COMMANDS = {
    f.__name__.replace("_", "-"): f
    for f in (
        *(check, create, connect, connect_production, go_back, status, update),
        *(gemini_on, gemini_off),
        *(stop, start, open_ssh, close_ssh, delete),
    )
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    try:
        COMMANDS[sys.argv[1]]()
    except (Stop, KeyboardInterrupt) as e:
        sys.exit(f"\n{e or 'Stopped.'}")
