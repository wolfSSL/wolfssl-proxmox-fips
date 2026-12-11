"""Exercise the adoption guide's Bash stop gates without Ceph or local OSDs."""

from pathlib import Path
import re
import subprocess

import pytest


GUIDE = (Path(__file__).resolve().parents[1]
         / "docs/_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-CEPH-ADOPTION.md")
HELPER = GUIDE.parent / "scripts/check-ceph-clear.sh"
BLOCKS = re.findall(r"```sh\n(.*?)\n```", GUIDE.read_text(), re.DOTALL)


def block(start):
    return next(body for body in BLOCKS if body.startswith(start))


def substitute(commands):
    return re.sub(r"<[^>]+>", "fixture", commands)


def run(script):
    return subprocess.run(["bash", "-c", script], cwd=HELPER.parent, text=True, capture_output=True)


@pytest.mark.parametrize("refusal", ["osd", "mon", "none"])
def test_stop_refusal_prevents_second_osd_disruption(refusal):
    commands = substitute(block("verify_osd <second-osd> "))
    result = run(f"""
verify_osd() {{ return 0; }}
ceph() {{ [[ $1 != {refusal} ]]; }}
systemctl() {{ printf 'masked\n'; }}
python3() {{ printf 'placement\n'; }}
{commands}
""")
    if refusal == "none":
        assert result.returncode == 0
        assert result.stdout == "masked\nplacement\n"
    else:
        assert result.returncode != 0
        assert result.stdout == ""


@pytest.mark.parametrize("placement", [0, 1])
def test_failed_placement_prevents_first_osd_creation(placement):
    commands = substitute(block(". ./check-ceph-clear.sh\npython3 check-ceph-placement.py"))
    result = run(f"""
python3() {{ return {placement}; }}
pveceph() {{ printf 'created\n'; }}
{commands}
""")
    assert result.returncode == placement
    assert result.stdout == ("created\n" if placement == 0 else "")


@pytest.mark.parametrize(("quorum", "fsid"), [("No", "expected"), ("Yes", "wrong"), ("Yes", "expected")])
def test_clear_target_refuses_wrong_cluster_or_no_quorum(quorum, fsid):
    result = run(f"""
pvecm() {{ printf 'Quorate: {quorum}\n'; }}
ceph() {{ printf '{fsid}\n'; }}
python3() {{ printf 'verified\n'; }}
. ./check-ceph-clear.sh
verify_osd 2 fixture-uuid fixture-device expected down-out && echo cleared
""")
    if quorum == "Yes" and fsid == "expected":
        assert result.returncode == 0
        assert result.stdout == "verified\ncleared\n"
    else:
        assert result.returncode != 0
        assert result.stdout == ""
