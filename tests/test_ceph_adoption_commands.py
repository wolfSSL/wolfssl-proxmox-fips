"""Exercise the adoption guide's Bash stop gates without Ceph or local OSDs."""

from pathlib import Path
import re
import subprocess

import pytest


GUIDE = (Path(__file__).resolve().parents[1]
         / "docs/_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-CEPH-ADOPTION.md")
BLOCKS = re.findall(r"```sh\n(.*?)\n```", GUIDE.read_text(), re.DOTALL)


def block(start):
    return next(body for body in BLOCKS if body.startswith(start))


def run(script):
    return subprocess.run(["bash", "-c", script], text=True, capture_output=True)


@pytest.mark.parametrize("refusal", ["osd", "mon"])
def test_stop_refusal_prevents_second_osd_disruption(refusal):
    commands = block("ceph osd ok-to-stop <second-osd> &&")
    commands = re.sub(r"<[^>]+>", "fixture", commands)
    result = run(f"""
ceph() {{ [[ $1 != {refusal} ]]; }}
systemctl() {{ printf 'masked\n'; }}
python3() {{ printf 'placement\n'; }}
{commands}
""")
    assert result.returncode != 0
    assert result.stdout == ""


def test_failed_placement_prevents_first_osd_creation():
    commands = block('python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage removed &&')
    result = run(f"""
python3() {{ return 1; }}
pveceph() {{ printf 'created\n'; }}
{commands.splitlines()[0]}
  {commands.splitlines()[1].strip().replace("<first-device>", "/dev/disk/fixture")}
""")
    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize(("quorum", "fsid"), [("No", "expected"), ("Yes", "wrong")])
def test_clear_target_refuses_wrong_cluster_or_no_quorum(quorum, fsid):
    helpers = block("safe_to_destroy() {").split("\nceph osd out")[0]
    result = run(f"""
pvecm() {{ printf 'Quorate: {quorum}\n'; }}
ceph() {{ printf '{fsid}\n'; }}
python3() {{ printf 'verified\n'; }}
{helpers}
verify_clear_target 2 fixture-uuid fixture-device expected && echo cleared
""")
    assert result.returncode != 0
    assert result.stdout == ""
