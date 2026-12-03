# Experimental migration to an encrypted ZFS boot mirror with existing Ceph

Replace one node's unencrypted Proxmox installer ZFS mirror with an encrypted mirror. Keep the
original boot disks powered off for rollback. The node rejoins with its existing identity and encrypted Ceph
OSDs. This is a replacement-disk procedure for FIPS Ready.

**Evaluation status.** One node in a populated three-node PVE 9.2.32 FIPS Ready lab cluster
completed cutover, original-mirror rollback and a second encrypted boot using a temporary boot
disk. All six existing OSDs returned up and in, and files written from the guest survived each
transition. Each replacement disk also booted the encrypted root independently under Secure Boot.
An AWS operator rehearsal started from an independently verified cold staging copy. The internal
lab USB booted with the enrolled lab MOK. It used separate read-only input media and two encrypted
removable key copies. Both the original and staging mirrors were unchanged by the offline copy.
Cutover, rollback and the second encrypted boot preserved host-local data and guest writes.
Both disks booted independently, with the second using the separately recovered key copy.
Qualification of the final release-signed image on physical hardware is pending.

## 1. Record the node and cluster

Require an unencrypted installer mirror, a separate bootable staging copy of that mirror, two
empty replacement disks, a temporary boot environment, console access, tested guest backups,
and external custody of the new wrapping key.
Verify the cluster can keep quorum and maintain the required replicas while one host is offline.
Plan guest placement and check the existing OSD encryption before scheduling downtime. Stock OSD conversion and reuse of the original boot pair need separate
procedures. Freeze configuration changes through the rollback decision.

Record the following off-node. Keep an actual copy of the installed node's four-byte
`/etc/hostid` for the temporary environment. Record each boot disk and OSD by serial and stable
device ID. Record the existing OSD IDs, OSD UUIDs and encrypted flags without logging lockbox keys.

```sh
hostname -s
sha256sum /etc/hostname /etc/hostid /etc/machine-id /etc/pve/{corosync.conf,storage.cfg}
lsblk -o PATH,SIZE,SERIAL,MODEL,FSTYPE,MOUNTPOINTS
zpool status -P rpool
zpool get guid,bootfs rpool
zfs list -r -t filesystem,volume,snapshot rpool
pvecm status
ceph fsid
ceph -s
ceph osd tree
ceph-volume lvm list --format json | python3 -c 'import json,sys
for osd, devices in json.load(sys.stdin).items():
    for d in devices:
        print(osd, d["type"], d["tags"].get("ceph.osd_fsid"), d["tags"].get("ceph.encrypted"))'
```

Require quorum, healthy mirrors, all intended OSDs up/in, clean PGs and the expected encrypted
OSD headers. Record hashes inside a Ceph-backed guest and verify a fresh write. Record every
filesystem and local guest volume. The verified copy covers `rpool/ROOT/pve-1` and
`rpool/var-lib-vz`. Stop for additional data-bearing datasets, zvols or required snapshots.
Inspect even unmounted installer parent datasets for files outside these two filesystems.

## 2. Prepare an unencrypted copy

Evacuate or stop guests and prevent HA from restarting them here. Run the applicable monitor and
OSD stop checks. Record existing OSD flags. If maintenance requires `noout`, record who set it.
Shut down the node normally. Preserve its original boot mirror offline. Make a consistent,
bootable working copy of both stopped boot disks. Boot the copy with the node's firmware trust
state and keep other copies of the same identity offline.

Follow the signed Ready package selection, exact pins and checksum checks in
[Encrypted ZFS root, section 1](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#1-prepare-and-boot-the-provisioning-source).
Stage the cohort on this **unencrypted working copy**, before creating the encrypted target.
Use PVE 9.2.32 for this evaluation. Require an unencrypted root, Secure Boot and kernel FIPS
mode. Simulate the installation. Stop
on unrelated changes, removals, Ceph package changes or missing required security fixes.
Confirm the installed revisions against the manifest, a clean `dpkg --audit` and
`ENABLED=no` in `/etc/wolfssl-fips/zfs-root.conf`. Shut down cleanly. First installation
directly into an encrypted-target chroot fails the package's root check. Verify the plan against
the signed sources; the current package validation expects a known unencrypted root at staging.

## 3. Import the prepared mirror and create the replacement

Boot the temporary environment with the installed node's ZFS host ID already active. Verify
`hostid` against the installed node and compare `/etc/hostid` byte-for-byte with the saved file.
Use a temporary root independent of both mirrors. Require Secure Boot, the qualified kernel and
loaded wolfZFS cohort, kernel FIPS mode, and the key-generation readiness checks in the
encrypted-root guide. Disable storage auto-import in the temporary environment.
For offline USB use, bring the saved host ID and any supplemental files on separate read-only
media. Verify the files against a manifest whose digest you recorded separately.
Disconnect the original boot
pair and OSDs from this environment. Attach the prepared copy read-only and both empty targets
read/write. Match serials against the inventory. Run the remaining commands in Bash as root.
Substitute the prepared mirror member partitions and its verified pool GUID.

```sh
set -euo pipefail
src=/mnt/hydra-source
target_root=/mnt/new-zfs-root
target_pool=rootpool
source_root=rpool/ROOT/pve-1
source_vz=rpool/var-lib-vz
source_pool=rpool
source_a='/dev/disk/by-id/<prepared-member-a-part3>'
source_b='/dev/disk/by-id/<prepared-member-b-part3>'
source_guid='<prepared-pool-guid>'
test "$(blockdev --getro "$source_a")" = 1
test "$(blockdev --getro "$source_b")" = 1
test -z "$(zpool list -H -o name)"
test ! -e "$src"
install -d -m 0700 "$src"
zpool import -N -f -o readonly=on -d "$source_a" -d "$source_b" -R "$src" "$source_guid"
test "$(zpool get -H -o value guid rpool)" = "$source_guid"
test "$(zpool get -H -o value readonly rpool)" = on
test "$(zpool get -H -o value bootfs rpool)" = "$source_root"
zfs mount -o ro "$source_root"
zfs mount -o ro "$source_vz"
cmp /etc/hostid "$src/etc/hostid"
findmnt -R "$src"
```

Require exactly the expected source datasets mounted read-only. Set `target_a` and `target_b`
to the two approved whole-disk IDs. Apply the device checks in
[sections 2–5](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#2-select-the-final-devices)
to **the two targets only**. Use the imported source paths above in place of the running root.
Require distinct empty disks, no partitions, signatures, holders, mounts or open users, and
capacity for both source filesystems. Create the provisioning directory and apply the swap and
core-dump safeguards. Partition only those two disks. Follow sections 4–5 for external key
retention and target creation. For an offline USB session, use separately encrypted removable
storage for key custody. Verify each copy without displaying the key, then unmount, close and
remove the custody devices. Confirm the inventory after the devices disappear from `lsblk`.
Require both new datasets mounted at the expected paths, inheriting AES-256-GCM from `rootpool`,
and a healthy mirror with zero device errors.

## 4. Copy the stopped node

Use the two `rsync` commands and exclusions in
[section 6](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#6-quiesce-and-snapshot-the-fresh-source).
Skip live-source quiescing and snapshots. First confirm the target datasets are empty except for
the mountpoint directories. Review excluded paths for site data. In the first command replace the
snapshot source with `"$src/"`; in the second use `"$src/var/lib/vz/"`. Keep the trailing slashes
and quote each exclude pattern. Repeat both commands with `--dry-run --checksum --itemize-changes`
and require empty output before changing the target.

The offline `/etc/pve` directory should be empty. Its contents come from the pmxcfs database on
boot. Check that the cleanly stopped source has no database sidecars and verify the copied database.

```sh
db=var/lib/pve-cluster/config.db
test -d "$src/etc/pve"
test -z "$(find "$src/etc/pve" -mindepth 1 -print -quit)"
for suffix in -wal -shm -journal; do test ! -e "$src/$db$suffix"; done
test "$(stat -c '%a:%u:%g' "$target_root/$db")" = 600:0:0
cmp "$src/$db" "$target_root/$db"
python3 - "$target_root/$db" <<'PY'
from pathlib import Path
import sqlite3, sys
with sqlite3.connect(Path(sys.argv[1]).as_uri() + "?mode=ro&immutable=1", uri=True) as db:
    assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
    assert db.execute("SELECT count(*) FROM tree").fetchone()[0] > 0
PY
```

Compare source and target host ID, machine ID, hostname, network configuration, corosync and SSH
keys, and expected local Ceph daemon stores. Check that `/etc/ceph/ceph.conf` still links to
`/etc/pve/ceph.conf`. Restore the immutable bit on the copied `/etc/pve` backing directory if it was set on the
source. Require the copied target's installed cohort to match the manifest.

## 5. Prepare both boot paths

Follow [sections 7–8](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#7-configure-target-only-boot-inputs-and-disk-backed-tmp)
for target-only boot configuration and a private chroot. Retain the copied host ID. Use
`source_root=rpool/ROOT/pve-1` and the approved target disk IDs. Use the manifest's kernel
release for `selected_kernel`; check it explicitly against the temporary runtime. Require
`grub-probe` to resolve exactly the two new ZFS partitions. Initialize both new ESPs, then run
the unmodified cohort probe and updater. A host-ID or pool-health failure stops the build.

Check each target ESP for its managed shim, fallback loader `EFI/BOOT/BOOTX64.EFI`, GRUB dispatch
and approved menu entry pointing to `rootpool/ROOT/pve-1`. Require both ESPs to match the approved
kernel and initramfs. Leave the private namespace, unmount the target and export it as in
[section 9](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#9-cleanly-export-and-remove-source-from-the-boot-topology).
Require a successful export of `rootpool`. If exporting the prepared `rpool` reports it is busy,
verify that every source dataset is unmounted and that the pool and both devices are still
read-only. Then shut down the temporary runtime normally and remove the prepared mirror and
temporary medium.
Connect the replacement mirror and the same OSDs in their recorded positions.

## 6. Accept or roll back

Boot the replacement mirror, select the approved encrypted-root entry and unlock at the console.
Run [section 10's host checks](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#10-accept-the-actual-target-root-before-ceph-configuration).
Require all seven encrypted-root checks, both managed ESPs and Secure Boot. Resolve every verifier
failure. If the host has no standalone LUKS data volume, confirm that warning matches the inventory.
The 9.2.32 evaluation also detected OpenSSL without wolfProvider in `pve-notify-worker.service`.
Resolve notification TLS scope before accepting that service. Skip section 10.1's Ceph creation steps.

Repeat section 1's identity and cluster checks. Require the original node ID, Ceph FSID, OSD IDs
and UUIDs, and passing OSD crypto checks (AES-CBC-ESSIV-SHA256 data and keyslot ciphers,
PBKDF2 keyslots). Require the recorded daemon roles, quorum, all OSDs up/in and
all PGs active+clean. Read the guest's pre-cutover data and make and verify a fresh write.
Clear only the maintenance flag set for this migration and require `HEALTH_OK`.

For rollback, quiesce guests, repeat the stop checks and shut down normally. Disconnect both
replacement disks. Boot the intact original mirror with the same OSDs. Verify quorum, identities,
OSD health, and the guest's baseline and post-cutover writes. Rollback restores the old local
root and local files to their shutdown state. Keep changes on the replacement root accounted for
before selecting either mirror. A second cutover uses the same shutdown and disk isolation.
Repeat the checks, including guest data written during rollback, before releasing the node.

For a single-member recovery boot, use the surviving disk's approved entry and validate the
encrypted root, host-data mount, node configuration and surviving ESP. The strict checker will
report the degraded pool and the absent ESP while the other member is disconnected. After the
member returns, wait for resilver and scrub, inspect the counters and events, and repeat the
full two-member boot checks before returning the node to service. Follow the reporting and
recovery checks in [section 12](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#12-preserve-recovery-access-and-check-the-mirror)
if the returned member reports import-time checksum events. Preserve the failed check and
event records before a synchronized cold boot.
