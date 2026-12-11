# Adopt qualified wolfSSL Ceph packages on an existing RBD cluster

Use this procedure when the signed release notice lists existing Ceph adoption for your
starting state. It covers Proxmox VE 9.3.1 amd64 with ext4/LVM host roots and Tentacle
20.2.5. Use the same Ready or licensed v5 release across the cluster. The starting
cluster has three IPv4 monitor and OSD hosts with synchronized clocks and replicated RBD
guest storage. This guide covers one dedicated whole-device OSD on each host, and two per host when
the notice includes that layout. Each device holds its own BlueStore data and metadata.
Start with stock unencrypted OSDs, stock LUKS-encrypted OSDs, or a mixture within the
qualified two-device layout. Keep guests outside HA during conversion. Replace the OSDs
on one host at a time and retain the cluster identity, guest storage and guest configuration.
For a cluster already using ordinary wolfSSL APT packages and wolfSSL-encrypted OSDs,
follow [Move an existing wolfSSL cluster to managed APT](#move-an-existing-wolfssl-cluster-to-managed-apt).

Keep current guest backups and cluster configuration off-node. Test a restore before
starting. Use console access for every node. Run as root on the Proxmox node unless
directed otherwise. Require `ha-manager config` to succeed with empty output before
starting. Arrange maintenance for migration, reboots and potential I/O stalls.

## Check quorum, redundancy and the packages

Require `HEALTH_OK`, all placement groups `active+clean`, and every intended monitor
and OSD active. Require a host CRUSH failure domain, pool size 3, min_size 2, and enough
usable space for recovery. Confirm a manager standby on another node. Identify each OSD
and persistent backing device. Keep external clients and their credential owners in the
maintenance plan and confirm the current monitor and service-key state.
Require existing Ceph keys to use `aes256k` with no pending keys and Proxmox RBD storage
to use `client.admin`. Use a separate conversion procedure for clusters with CephFS or
metadata servers.

```sh
pvecm status
ceph fsid
ceph versions
ceph -s
ceph fs ls
ceph osd pool ls detail
ceph osd crush rule dump
ceph osd df tree
pveceph auth status
```

For each host, record the OSD IDs and UUIDs, CRUSH device class and backing device serial
or WWN with its `/dev/disk/by-id/` link. Correlate `ceph osd metadata <osd-id>`,
`ceph-volume lvm list <osd-id>` and `lsblk` on that host. Check that each OSD uses a
different whole disk and that no DB or WAL uses another device. Keep the record off-node
with the FSID and guest and storage configuration. LVM output for encrypted OSDs can contain
lockbox secrets. Protect it with the other recovery material.

For two OSDs per host, all pools use the same CRUSH root with direct host buckets
and both devices eligible for placement. Use the standard Proxmox monitor and manager
names that match their hosts.
During replacement, each device in turn must hold the host's copy of all pools. Add
the used space on both OSDs from `ceph osd df tree`. Compare it with the capacity of
each device, allowing space for writes during conversion, BlueStore overhead and
backfill below the cluster's near-full threshold. Resolve capacity limits before starting.

Use the signed release's transport instructions to verify and import the package
selection on every node. Prepare SSH and check the kernel certificate as described in
the installer guide. If Secure Boot enrollment requires a reboot, evacuate guests from that
node and perform the [Ceph stop checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#5-maintain-and-restart-the-cluster).
Restore quorum and full redundancy before proceeding to the next node. Run preflight on
every node before changing cluster storage.
[Offline installer](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md) ·
[HTTPS installer](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md)

```sh
python3 '<imported-repo>/tools/offline.py' preflight '<imported-repo>' --signer '<archive-fingerprint>'
```

Add `--online` for the HTTPS installer. Resolve any package, held upgrade or profile
diagnostic before taking an OSD out. Retain the verified installer for recovery. Let any
APT or Proxmox repository refresh finish before applying packages on a node.
For HTTPS delivery, confirm access to the signed package repository. Before clearing
any device, acquire and verify the complete offline Ceph bundle for the same channel
and release using the signed notice. Keep it accessible off-node throughout conversion.
If HTTPS access is interrupted before apply, import that verified bundle and repeat
preflight. Resume a pending transaction with its original source.

## Prepare mixed operation

Set up mixed Corosync and Ceph operation before converting the first node. Follow
[Corosync and mixed-cluster preparation](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#2-prepare-the-stock-ceph-cluster).
Use a stock node for web and API login while the cluster has both package sets.
Test migration SSH between the relevant nodes before evacuating guests.
Use the actual msgr2 endpoints from `ceph mon dump`. For IPv4, put a comma-separated list
of individual v2 addresses in the `[global]` `mon_host` setting in `/etc/pve/ceph.conf`.
For example, for three monitors with one IPv4 address each:

```text
mon_host = v2:192.0.2.11:3300,v2:192.0.2.12:3300,v2:192.0.2.13:3300
```

Check both `ceph -s` and `pvesm status --storage <rbd-storage>` after the edit.
Keep the prior configuration available. Treat parsing warnings, loss of quorum, or a
non-active storage status as a stop condition.

## Convert one node at a time

On the healthy cluster, migrate the node's RBD guests to another host. Confirm the
VMs, containers and every managed volume are available on the destination.

```sh
qm migrate <vmid> <target-node> --online
pct migrate <ctid> <target-node> --restart
```

Before taking the OSD out, repeat the signed preflight on this node with the selected
transport. Confirm that the release remains valid through its expected package operation
and that HTTPS access still works if used. If preflight refuses the plan, keep the OSD
in service while resolving the error.

Use [Replace two OSDs on the host](#replace-two-osds-on-the-host) if the node has two
OSDs. For a single OSD, identify it and match it to the recorded backing device.
Require `ok_to_stop` and zero unsafe PGs before marking the OSD out and stopping it.
Require the monitor stop check to preserve quorum.

```sh
ceph osd ls-tree "$(hostname)"
ceph osd metadata <osd-id>
ceph osd ok-to-stop <osd-id>
ceph mon ok-to-stop "$(hostname)"
```

After both stop checks succeed and you confirm the OSD and device, remove it from
placement and stop its service.

```sh
ceph osd out <osd-id>
systemctl stop ceph-osd@<osd-id>
ceph osd tree down
ceph pg stat
```

Wait for the OSD to report down and every PG to become active with at least two
acting replicas. One more host or OSD failure can interrupt I/O during this window.
Destroy the verified OSD on the evacuated node. This clears its backing device and
lockbox credentials. Verify the device is empty. If the removed OSD still has an
enabled `ceph-volume` activation unit, disable that unit before applying packages.

```sh
pveceph osd destroy <osd-id> --cleanup 1
lsblk -o NAME,SIZE,TYPE,FSTYPE <osd-device>
ceph osd ls-tree "$(hostname)"
ceph pg stat
```

Recheck that every PG is active. Apply the imported package selection using the
selected installer guide. Run `ceph mon ok-to-stop "$(hostname)"` before reboot.
Require the expected kernel and active FIPS mode after reboot. Verify Corosync
quorum, the monitor and manager services, and administrative SSH.

On the existing cluster, compare the cleared device's persistent identifier with the
one you recorded before reboot, then create the encrypted OSD. Use the deployment
guide's OSD header checks to confirm the cipher and
PBKDF2 keyslots.
[Encrypted OSD creation and header checks](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds)

```sh
pveceph osd create <osd-device> --encrypted 1
ceph -s
```

Require the OSD up and in and all PGs `active+clean` with `HEALTH_OK`. Repeat the guest
data checks before converting another node.

If interrupted after OSD removal, preserve the two remaining replicas and keep the
node out of further storage rotation. Use the installer recovery procedure for a
pending package transaction. Confirm quorum and active PGs before resuming work on
that node. The old OSD is no longer a rollback source after its device is cleared.

### Replace two OSDs on the host

Copy [the placement checker](scripts/check-ceph-placement.py) from the verified guide
bundle to each node. Run it from the directory containing the script. Let `<first-osd>`
and `<second-osd>` be the two original OSD IDs from the off-node record. Use the
corresponding OSD UUIDs to identify their activation units. Confirm that the host is
evacuated and repeat package preflight. Verify the data and RBD storage on the guest's
destination. Require an active manager or standby on a surviving host.
If scrubbing or snapshot trimming is active, wait for it to finish before
rechecking placement.

```sh
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --replacement-capacity
ceph osd ls-tree "$(hostname -s)"
ceph osd ok-to-stop <first-osd> <second-osd>
ceph mon ok-to-stop <mon-id>
```

Remove the first OSD from placement. Wait for its sibling to carry the host's copy and
for the placement check to succeed. Require `safe-to-destroy` to list the first OSD
as safe before stopping it. Wait for that OSD to be down and out, then repeat both
checks before destroying it. Set `<recorded-fsid>` and each `<recorded-device-by-id>`
from the off-node record. Compare the physical serial or WWN with the record before
running the clear.

```sh
safe_to_destroy() {
  result=$(ceph osd safe-to-destroy "$1" -f json) || return 1
  printf '%s\n' "$result" | python3 -c \
    'import json, sys; sys.exit(json.load(sys.stdin)["safe_to_destroy"] != [int(sys.argv[1])])' "$1"
}

verify_clear_target() (
  set -u
  export LC_ALL=C
  id=$1 uuid=$2 disk=$3 fsid=$4
  status=$(pvecm status) || exit 1
  printf '%s\n' "$status" | grep -Eq '^Quorate:[[:space:]]+Yes' || exit 1
  actual_fsid=$(ceph fsid) || exit 1
  test "$actual_fsid" = "$fsid" || exit 1
  python3 - "$id" "$uuid" "$disk" "$fsid" <<'PY'
import json
import os
import subprocess
import sys

osd_id, uuid, disk, fsid = sys.argv[1:]

def read_json(*command):
    return json.loads(subprocess.check_output(command))

rows = read_json("ceph", "osd", "dump", "-f", "json")["osds"]
osd, = [row for row in rows if row["osd"] == int(osd_id)]
if osd["uuid"] != uuid or osd["up"] or osd["in"]:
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

ceph osd out <first-osd>
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage one-target &&
  safe_to_destroy <first-osd> && systemctl stop ceph-osd@<first-osd>.service
```

Use `ceph osd tree` to confirm that the first OSD is down and out. Recheck the FSID,
OSD UUID and device against the off-node record, then run the cleanup.

```sh
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage one-target &&
  verify_clear_target <first-osd> <first-osd-uuid> <first-recorded-device-by-id> <recorded-fsid> &&
  safe_to_destroy <first-osd> && pveceph osd destroy <first-osd> --cleanup 1
```

Use `lsblk` and `wipefs --no-act` to check that the first device is empty. Disable the first OSD's original
`ceph-volume@lvm-<first-osd>-<first-osd-uuid>.service` activation unit if it is still
enabled. The second OSD remains intact through package installation and reboot. Mark it
out, and mask its service and UUID-specific activation unit to prevent stock OSD
activation under the wolfSSL packages. Recheck its identity and run the stop checks first.

```sh
ceph osd ok-to-stop <second-osd> &&
  ceph mon ok-to-stop <mon-id> &&
  ceph osd out <second-osd> &&
  systemctl mask --now ceph-osd@<second-osd>.service \
    ceph-volume@lvm-<second-osd>-<second-osd-uuid>.service &&
  python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage removed
```

Wait for stable two-host placement. Another OSD or host failure can interrupt RBD
access during this interval. Verify both masks and retain the original second disk.
If that OSD is stock LUKS-encrypted, inspect its block LV with `cryptsetup luksDump`
while the stock packages are still installed. The qualified stock encrypted layout
uses one Ceph-managed keyslot. Store a LUKS header backup in protected off-node
storage using `cryptsetup luksHeaderBackup`. If the slot uses Argon2, convert it to
PBKDF2 before apply so the package guard can preserve access to the keyslot. If the
header or key differs from the recorded OSD, resolve the discrepancy while the stock
tools are still available.

Use `<retained-block-lv>` for the retained OSD's LVM block device,
`<retained-osd-uuid>` for its original UUID and `<slot>` for the existing keyslot
number. Run as root with shell tracing disabled. Keep the key only in the temporary
root-only file under `/run`.

```sh
(
  set -eu
  umask 077
  key=$(mktemp /run/ceph-osd-key.XXXXXXXX)
  trap 'rm -f -- "$key"' EXIT
  ceph config-key get dm-crypt/osd/<retained-osd-uuid>/luks -o "$key"
  test -s "$key"
  cryptsetup open --test-passphrase --key-slot <slot> --key-file "$key" <retained-block-lv>
  cryptsetup luksConvertKey --batch-mode --key-slot <slot> --key-file "$key" \
    --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 <retained-block-lv>
  cryptsetup open --test-passphrase --key-slot <slot> --key-file "$key" <retained-block-lv>
)
cryptsetup luksDump <retained-block-lv>
```

Before package apply or resume, rerun the `removed` placement check and verify that
both second-OSD units still report `masked`. Use `blkid -t TYPE=crypto_LUKS -o device`
and `cryptsetup luksDump` to inspect visible keyslots. Resolve any Argon2 keyslot before
proceeding. Confirm that the retained stock LUKS OSD uses PBKDF2/SHA-256 with at most
10,000,000 iterations. Keep the retained OSD masked through apply and reboot.
Its block cipher remains the stock cipher until the device is replaced after the first
wolfSSL OSD restores three-host redundancy. Apply the signed package selection. Repeat
the two-host placement and monitor stop
checks before reboot. After reboot, verify the expected kernel, FIPS mode, quorum and
administrative access. Verify that the second OSD remains masked, down and out.

Resolve the first disk's recorded `/dev/disk/by-id/` link to its current block device.
Confirm it is empty and substitute that current path for `<first-device>`.

```sh
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage removed &&
  pveceph osd create <first-device> --encrypted 1
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage one-target
safe_to_destroy <second-osd>
```

Verify the first replacement's new UUID, backing device, up/in state and LUKS2 header.
Require clean three-host placement before clearing the second disk. Reconcile the second
OSD's **original UUID** against its unchanged disk and confirm it is down and out. Destroy
only that OSD, then remove its original service and activation masks after verifying the
cleanup. Disable the original activation unit if it is still enabled.

```sh
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2 --stage one-target &&
  verify_clear_target <second-osd> <second-osd-uuid> <second-recorded-device-by-id> <recorded-fsid> &&
  safe_to_destroy <second-osd> && pveceph osd destroy <second-osd> --cleanup 1
```

Confirm the second backing device is empty. Remove the original masks and resolve
the persistent device link again.
Create the second OSD on the resulting `<second-device>` path. Verify both new OSD
UUIDs, device mappings, CRUSH eligibility, LUKS2 headers and three-host placement.
[OSD header checks](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds)

```sh
pveceph osd create <second-device> --encrypted 1
python3 check-ceph-placement.py "$(hostname -s)" --osds-per-host 2
```

Verify active RBD storage, the original FSID and storage IDs, and guest data before
advancing to the next host.

#### Resume a host with two OSDs

Keep work on the current host. Check both surviving hosts and reconcile the recorded
UUIDs and persistent disks with Ceph, LVM signatures and the current systemd units.
Ceph can reuse a numeric ID for a newly created OSD. Match the UUID and device before
using an ID in any command. If a cleanup or creation stopped partway and the recorded
device state is ambiguous, collect its task log and resolve the device state before
issuing another destructive command. If stock packages are still installed and the
first disk remains intact, either finish draining it or start that OSD and mark it
back in. Verify full placement before leaving the host. If first-device cleanup has
completed and the second OSD is still in, resume at the second OSD's stop checks.
If package apply has not begun and the intact stock second OSD is masked, you can
unmask the recorded units, start the OSD under stock packages and mark it in after
verifying its UUID and device. Wait for clean three-host placement with that OSD
carrying the host's copy. Resume conversion on the same host. Once package apply
begins, keep the stock OSD masked and recover the package transaction or first
replacement using this procedure.

If the package guard refused Argon2 before unpacking, confirm that the installed package
inventory is unchanged and `dpkg --audit` is empty. Prepare the retained keyslot with
stock cryptsetup as described above. Repeat the two-host placement, masks and keyslot
checks before resuming any pending package operation with its original bundle and
source. Use the [installer recovery procedure](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation).
If keyslot conversion stops or fails verification,
resolve the header and key using the verified off-node backup while the stock tools
are still available. If the first disk is clear and its replacement is pending,
verify the retained disk and its masks,
then continue at the package or first-device creation step that remains. If the first
replacement exists, verify its LUKS2 header and UUID and wait for clean placement with
one active OSD on the target. With the original second OSD still masked, confirm the
`verify_clear_target` and `safe-to-destroy` results and continue at the second-device
replacement. If the second
stock OSD has already been purged, confirm its device is empty and remove the original
masks before creating the replacement. If both new OSDs exist, check the headers and
full placement before resuming rotation.

## Require secure connections and verify guest access

After all nodes complete and all placements are clean, apply the secure-only settings
and remove the v1 monitor endpoints one monitor at a time. Preserve the IPv4 `mon_host`
format above. Use the RBD client checks for this cluster, including active RBD mapping
options, and check the monitor map and listeners.
[Require secure-only msgr2 connections](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#5-require-secure-connections-and-verify)

Rotate the Corosync key and the deployed Ceph monitor, manager, bootstrap and crash
keys. For the storage client key, update the admin and RBD storage keyrings as directed.
Refresh every RBD client while both keys are valid. Require active RBD storage, healthy
quorum and successful guest data checks. Confirm the new key works and the previous key
is refused after committing the rotation.
[Rotate Corosync and Ceph keys](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#82-replace-the-corosync-key)

Verify the guests can read and write their data. Confirm the intended storage IDs,
configuration and workloads, and restore a backup into a test guest. Run
`wolfssl-fips-pve-verify --ceph-cluster` on every node and resolve findings for your
deployment. Check that any local storage still available for plaintext content has
the intended content settings. Follow the same signed release path for subsequent
package updates and restore quorum and full redundancy after each reboot.
[Qualified release maintenance](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release)

## Move an existing wolfSSL cluster to managed APT

Use this path if the signed release notice lists the ordinary wolfSSL installation as an
eligible starting state. Keep verified backups and console access. Confirm the PVE and
Ceph versions, the installed channel, the FSID, the current OSD IDs and UUIDs, and the
active RBD storage. Record `/etc/pve/ceph.conf`, `/etc/pve/corosync.conf`, and
`/etc/pve/storage.cfg` so you can verify that the cluster retained its settings.

Verify and import the qualified release, prepare SSH and Secure Boot as above, then run
the signed preflight on every node.
Move any guests off the node being updated. Run
[the full-host stop checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#check-that-the-node-can-stop),
then follow the selected installer guide to apply and reboot with the existing OSDs
in place. Verify the expected kernel,
Corosync and Ceph quorum, the original FSID and OSD UUIDs, `HEALTH_OK`, and all
PGs `active+clean` before proceeding to the next node. Check the effective APT source with
`apt-get indextargets --format '$(URI)'` and repeat the RBD guest data checks. The adopted
node's regular APT and Proxmox refreshes should use the qualified release.
