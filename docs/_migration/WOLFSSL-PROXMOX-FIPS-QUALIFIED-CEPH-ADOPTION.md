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
and release using the signed notice. Keep it accessible off-node from the console
even if the HTTPS network path is unavailable.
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

Require the OSD up and in and all PGs `active+clean` with `HEALTH_OK`. Run
`wolfssl-fips-pve-verify` and require `PASS 24` for the new OSD and no other `FAIL` or
`WARN` for check 24. Repeat the guest data checks before converting another node.

If interrupted after OSD removal, preserve the two remaining replicas and keep the
node out of further storage rotation. Use the installer recovery procedure for a
pending package transaction. Confirm quorum and active PGs before resuming work on
that node. The old OSD is no longer a rollback source after its device is cleared.

### Replace two OSDs on the host

Work on the evacuated host. Repeat package preflight and verify RBD storage and guest
data on the destination. Start with `HEALTH_OK`, all PGs `active+clean`, and both OSDs
on each host up and in. Require an active Ceph manager or standby on a surviving host.
Use `<first-osd>` and `<second-osd>` for the original IDs in the off-node record.

Before taking an original OSD out or clearing it, confirm Proxmox quorum with
`pvecm status` and match the cluster FSID, OSD ID and OSD UUID to the record.
Use `ceph fsid` and `ceph osd dump -f json-pretty` for the cluster and OSD map, and
`ceph-volume lvm list <osd-id>` to match the block LV's cluster and OSD UUIDs and
backing device. Use `lsblk` to match the recorded `/dev/disk/by-id/` link and serial or WWN
to that device. Stop if the identity differs or is unclear.

Use `ceph osd tree` to identify the host's full OSD set and match both original OSDs.
Check their combined stop safety and the monitor's stop safety before marking the
first OSD out.

```sh
ceph osd ok-to-stop <first-osd> <second-osd> &&
  ceph mon ok-to-stop <mon-id> &&
  ceph osd out <first-osd>
```

Wait for `ceph -s` to show `HEALTH_OK` and every PG `active+clean`. With the first OSD
out and its sibling up and in, the sibling carries this host's replica. Confirm both
peer hosts still have both OSDs up and in. Require Ceph to report that the first OSD
is safe to destroy before stopping it.

```sh
ceph osd safe-to-destroy <first-osd> && systemctl stop ceph-osd@<first-osd>.service
```

Confirm that the first OSD is down and out in `ceph osd dump` and that placement is still
clean. Match its original identity again before clearing it.

```sh
ceph osd safe-to-destroy <first-osd> && pveceph osd destroy <first-osd> --cleanup 1
```

Use `lsblk` and `wipefs --no-act` to confirm the first device is empty. Disable its
original `ceph-volume@lvm-<first-osd>-<first-osd-uuid>.service` activation unit if it
is still enabled. The second OSD remains intact through package installation and reboot.
Recheck its identity and run the stop checks. Mark it out and mask its service and
UUID-specific activation unit to prevent stock OSD activation under the wolfSSL packages.

```sh
ceph osd ok-to-stop <second-osd> &&
  ceph mon ok-to-stop <mon-id> &&
  ceph osd out <second-osd> &&
  systemctl mask --now ceph-osd@<second-osd>.service \
    ceph-volume@lvm-<second-osd>-<second-osd-uuid>.service
```

Wait for stable two-host placement. Require both surviving monitors in quorum, both
OSDs on each surviving host up and in, and the retained OSD down and out. Every PG
must be `active+undersized` or `active+undersized+degraded`, with two OSDs in the
`ACTING` column, one under each surviving host in the OSD tree. Proceed only when
the expected reduced redundancy is the only Ceph health warning.

```sh
ceph -s
ceph health detail
ceph osd dump
ceph osd tree
ceph pg dump pgs_brief
```

Another OSD or host failure can interrupt RBD access during this interval.
Verify both masks and retain the original second disk.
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

Before package apply or resume, repeat the two-host placement and quorum checks. Match
the second OSD's original identity, confirm it is down and out, and verify that both
of its recorded units still report `masked`. Use `blkid -t TYPE=crypto_LUKS -o device`
and `cryptsetup luksDump` to inspect visible keyslots. Resolve any Argon2 keyslot before
proceeding. Confirm that the retained stock LUKS OSD uses PBKDF2/SHA-256 with at most
10,000,000 iterations. Keep the retained OSD masked through apply and reboot.
Its block cipher remains the stock cipher until the device is replaced after the first
wolfSSL OSD restores three-host redundancy. Apply the signed package selection. Repeat
the two-host placement checks and `ceph mon ok-to-stop <mon-id>` before reboot.
After reboot, verify the expected kernel, FIPS mode, quorum and
administrative access. Verify that the second OSD remains masked, down and out.
Until it is replaced, `wolfssl-fips-pve-verify` reports `FAIL 24` for that OSD and
no `PASS 25`. Accept only that finding for the recorded second OSD and resolve any
other `FAIL`.

Confirm two-host placement again. Resolve the first disk's recorded
`/dev/disk/by-id/` link to its current block device. Match its serial or WWN, confirm
it is empty, and substitute that current path for `<first-device>`.

```sh
pveceph osd create <first-device> --encrypted 1
```

Verify the first replacement's new UUID, backing device, up/in state and LUKS2 header.
Require `HEALTH_OK` and every PG `active+clean` with the first replacement carrying
this host's replica and both OSDs on each peer host up and in. Match the second OSD's
**original UUID** to its unchanged disk and confirm it is down and out. Clear only
that OSD.

```sh
ceph osd safe-to-destroy <second-osd> && pveceph osd destroy <second-osd> --cleanup 1
```

Resolve the second disk's persistent link again, match its serial or WWN, and confirm
the disk is empty. Remove the original masks. If the original activation unit is still
enabled, disable it before creating the second OSD on the current `<second-device>` path.

```sh
systemctl unmask ceph-osd@<second-osd>.service \
  ceph-volume@lvm-<second-osd>-<second-osd-uuid>.service
```

```sh
pveceph osd create <second-device> --encrypted 1
ceph -s
```

Verify the new UUIDs, backing devices, CRUSH eligibility and encrypted OSD headers.
Run `wolfssl-fips-pve-verify` and require `PASS 24` for both new OSDs and no other
`FAIL` or `WARN` for check 24. Before advancing to the next host, require both OSDs on
every host up and in, `HEALTH_OK` and every PG `active+clean`. Verify the original FSID, active RBD storage under its
original IDs, and guest data.
[OSD header checks](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds)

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
one active OSD on the target. With the original second OSD still masked, match its
recorded identity and require `ceph osd safe-to-destroy` to succeed before replacing
the second device. If the second stock OSD has already been purged, confirm its
device is empty and remove the original masks before creating the replacement.
If both new OSDs exist, check the headers, the verifier result above and full placement
before resuming rotation.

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
`wolfssl-fips-pve-verify --ceph-cluster` on every node. Require no `FAIL` and `PASS 24`
for every OSD, and resolve any warnings for your deployment. Check that any local storage still available for plaintext content has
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
