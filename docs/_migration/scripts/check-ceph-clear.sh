#!/usr/bin/env bash
# Source these read-only checks on the target Proxmox node.

safe_to_destroy() {
  local result
  result=$(ceph osd safe-to-destroy "$1" -f json) || return 1
  printf '%s\n' "$result" | python3 -c \
    'import json, sys; sys.exit(json.load(sys.stdin)["safe_to_destroy"] != [int(sys.argv[1])])' "$1"
}

verify_osd() (
  set -u
  export LC_ALL=C
  id=$1 uuid=$2 disk=$3 fsid=$4 expected_state=$5
  status=$(pvecm status) || exit 1
  printf '%s\n' "$status" | grep -Eq '^Quorate:[[:space:]]+Yes' || exit 1
  actual_fsid=$(ceph fsid) || exit 1
  test "$actual_fsid" = "$fsid" || exit 1
  python3 - "$id" "$uuid" "$disk" "$fsid" "$expected_state" <<'PY'
import json
import os
import subprocess
import sys

osd_id, uuid, disk, fsid, expected_state = sys.argv[1:]
if expected_state not in {"present", "down-out"}:
    sys.exit("Expected OSD state must be present or down-out")


def read_json(*command):
    return json.loads(subprocess.check_output(command))

rows = read_json("ceph", "osd", "dump", "-f", "json")["osds"]
osd, = [row for row in rows if row["osd"] == int(osd_id)]
if osd["uuid"] != uuid:
    sys.exit("The OSD UUID does not match the original OSD")
if expected_state == "down-out" and (osd["up"] or osd["in"]):
    sys.exit("Expected the original OSD down and out")
lv, = read_json("ceph-volume", "lvm", "list", osd_id, "--format=json")[osd_id]
tags = lv["tags"]
if lv["type"] != "block" or tags["ceph.cluster_fsid"] != fsid or tags["ceph.osd_fsid"] != uuid:
    sys.exit("The BlueStore block LV does not match the original OSD")
device, = lv["devices"]
if not disk.startswith("/dev/disk/by-id/") or not os.path.samefile(disk, device):
    sys.exit("The backing device does not match the original OSD")
PY
)

