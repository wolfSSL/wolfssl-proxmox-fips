# Adopt qualified wolfSSL ZFS guest storage on an existing node

Use this procedure when the signed release notice lists existing-node ZFS adoption for your
starting state. It applies to a standalone Proxmox VE 9.3.1 amd64 node with an ext4/LVM host
root and a separate ZFS data pool. Use the Ready or licensed v5 release for that node.

The source guest datasets can be unencrypted or use stock AES-256-GCM with a raw key file.
The procedure retains the installed host, moves guest data to a new wolfSSL encryption root,
and keeps the storage IDs and guest configurations. Allow downtime for guest shutdown, data
movement, and reboot. Run as root on the Proxmox node. Substitute your own values for the
placeholders below.

## Confirm the starting state

Keep verified off-node guest backups, a copy of the node configuration, and all existing
encryption keys. Record one application or data check for each guest. Check all configured
VM disks and container volumes, including cloud-init and separate mount-point volumes.
Record the full entries for the affected storage IDs in `/etc/pve/storage.cfg`.

The source and destination must be separate dataset trees on an unencrypted pool root
with `mountpoint=none`. This procedure covers guest volumes and filesystems directly
inside one source dataset, with independent snapshots. Require the source root itself
to contain only the child mount points. Use a separate transfer plan for root-level
files or root snapshot history.
Check for clone origins, additional encryption roots, replication
jobs, and guest disks on other storage before proceeding. Arrange a migration procedure
for any of those dependencies before changing the affected storage.

```sh
zpool status <pool>
zfs list -t filesystem,volume,snapshot -r <source-root>
zfs get -r encryption,encryptionroot,origin,refquota,refreservation,canmount,mountpoint,zoned,overlay,readonly,acltype,xattr <source-root>
pvesm status
```

Check that the pool can hold a second copy while retaining the source. Account for zvol
reservations, every transferred snapshot, and free space for ordinary operation. If using
`zfs send -nP` to estimate streams, account separately for destination reservations and
operational headroom. Stop if the destination root or key path already exists.

## Preflight and install the signed packages

Obtain the signed release notice and follow the authentication, extraction, import, SSH
and Secure Boot steps for your transport. If enrollment requires a reboot, stop the guests
for that reboot and verify the current storage before proceeding.
[Offline installer](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md) ·
[HTTPS installer](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md)

Run the imported tool's preflight before taking the guests down. For offline media run:

```sh
python3 '<imported-repo>/tools/offline.py' preflight '<imported-repo>' --signer '<archive-fingerprint>'
```

Add `--online` for the HTTPS installer. Review any reported package version or storage profile
incompatibility before proceeding. Recheck the package plan if the installed packages change.
Let any APT or Proxmox repository refresh finish before applying the installer. If the
installer reports a held APT lock before starting the transaction, retry after the task ends.
Follow the selected installer guide for package application and reboot. Shut down the guests
before applying packages and keep them stopped
until after the storage switch and verification reboot. Record the affected guests' automatic
startup settings and temporarily disable automatic startup during both maintenance reboots.

Verify that the expected kernel and wolfZFS module are active, the data pool is online, and
the source key is loaded if required. Require FIPS state `1` and the kernel's
`zfs using libwolfssl` message from the current boot.

```sh
uname -r
zfs version
cat /proc/sys/crypto/fips_enabled
journalctl -k -b --no-pager | grep -i 'zfs using libwolfssl'
zpool status <pool>
zfs get -H encryption,encryptionroot,keystatus <source-root>
```

## Move the data and switch the storage IDs

Create the new AES-256-GCM root on the existing pool and set up its fail-closed boot unlock.
In the deployment guide, use the key-generation commands and the `zfs create` and unlock
steps with your existing pool and new dataset. Keep a protected off-node copy of the new
raw key and verify you can read it before changing the storage definitions.
[Create and unlock an encrypted wolfZFS dataset](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md#3-create-the-encrypted-dataset-and-boot-unlock)

Confirm every affected guest is stopped and pause all writers, backup and replication
jobs that use the affected storage until the storage IDs have switched. Take one final
recursive snapshot on the source. Use new, unoccupied mount paths for the destination.
For each direct child filesystem or volume, identify its oldest snapshot and replicate
through its final snapshot. Keep the destination child name identical to the source child
name. Use non-raw streams so the received datasets inherit the destination encryption root.
For a child with one snapshot, use only the first send.

```sh
set -o pipefail
zfs snapshot -r <source-root>@adoption-cutover
zfs list -H -t snapshot -d 1 -s createtxg -o name <source-child>
zfs send <source-child>@<oldest-snapshot> | zfs receive -u <destination-child>
zfs send -I <source-child>@<oldest-snapshot> <source-child>@adoption-cutover \
  | zfs receive -u <destination-child>
```

Verify the required snapshots on the destination. Compare each snapshot GUID with its source
and require the new encryption root on every received dataset. Reapply each source filesystem's
effective `acltype` and `xattr` values and its recorded quotas before mounting the received
filesystem. Verify zvol sizes and reservations. For each filesystem required at startup, use a
unique absolute mountpoint within the destination tree, `canmount=on`, `zoned=off` and
`overlay=off`. Confirm the paths are unoccupied before mounting. Use a separate procedure
for legacy mounts, manual mounts, or delegated filesystems. Mount the destination filesystems
and verify any files that also move outside the Proxmox guest volumes.

```sh
zfs set acltype=<recorded-acltype> xattr=<recorded-xattr> <destination-filesystem>
zfs get -r canmount,mountpoint,zoned,overlay,acltype,xattr <destination-root>
```
Compare the source and destination. Keep the affected source root and its direct child
filesystems read-only after the final snapshot. Record their original `readonly` values and
property sources so you can undo the setting if you revert the storage switch.

```sh
zfs set readonly=on <source-root>
zfs set readonly=on <source-child-filesystem>
```

Keep a copy of `/etc/pve/storage.cfg` before switching storage. Re-register each affected
storage ID with the same name, content and applicable options, pointing it at the new pool
dataset or directory. Set the `zfspool` storage's `mountpoint` to the root of the new tree.
Proxmox uses that setting to locate container volumes. Give the ancillary directory storage
the mount path of its own destination dataset. Retain other applicable options. In the
example, `<destination-root-mount>` is the absolute filesystem mountpoint of
`<destination-root>`, and `<destination-directory-mount>` is the mountpoint of the encrypted
backup and ISO filesystem. Verify both sources before changing storage registrations.

```sh
cp /etc/pve/storage.cfg /root/storage.cfg.before-zfs-adoption
findmnt --mountpoint <destination-root-mount>
findmnt --mountpoint <destination-directory-mount>
pvesm remove <zfs-storage-id>
pvesm add zfspool <zfs-storage-id> --pool <destination-root> --mountpoint <destination-root-mount> --content images,rootdir
pvesm remove <directory-storage-id>
pvesm add dir <directory-storage-id> --path <destination-directory-mount> --content backup,iso --is_mountpoint 1
pvesm status
```

If registration fails, restore the saved storage configuration while the guests remain
stopped and check the original storage. For each container volume, including extra mount-point
volumes, use its full volume ID to check the actual path and mount source. Require `SOURCE` to
be that volume's received dataset and the path to be beneath `<destination-root-mount>`.
For each VM volume, use `pvesm path` and verify it points to the zvol in `<destination-root>`.
Confirm the guest configurations still reference their original storage and volume IDs.

```sh
container_path=$(pvesm path <container-volume-id>) && findmnt -n -o SOURCE,TARGET --target "$container_path"
pvesm path <vm-volume-id>
```

## Verify reboot and data access

Reboot with the affected guests' automatic startup still disabled. Check that the new root
unlocks and the storage is active. Check the unlock service journal and use
`findmnt --mountpoint <destination-mount>` to confirm the source is the intended encrypted
dataset for each required filesystem. If a mount path contains files from another filesystem,
preserve them and resolve the conflict before retrying. Restore the recorded automatic startup
settings only after repeating the Proxmox volume-path and mount-source checks above and
restricting unencrypted destinations. Preserve the converted storage IDs. Confirm that no
volumes or backup jobs still use a destination before changing its content settings or
disabling it. If installer-created `local` exists, retain only ISO and container templates.

```sh
pvesm set local --content iso,vztmpl
```

If installer-created `local-lvm` exists and is unused, disable it.

```sh
pvesm set local-lvm --disable 1
```

Restore the recorded startup settings, compare the guest configurations with the recorded
copies, and start the guests. Repeat application
and data checks with the usual guest user identities, including required ACL and xattr
behavior. Confirm a new test write reaches the destination. Verify a backup and restore
before retiring the source datasets and keys.

If the root does not unlock, leave the guests stopped. Restore the protected raw key to
its configured path with owner-only permissions. Check the unlock service and confirm the
expected datasets are mounted before starting guests. The retained source is a rollback
point for the storage switch until the guests write to the destination. For a rollback,
keep automatic startup disabled, restore the source `readonly` settings, and verify the
original mounts and volume paths before manually starting any guests. After new writes,
use a verified backup or reconcile those changes before reverting.

Use an encrypted off-node backup and verify restore before putting the new storage into
service. Use the selected signed release path for subsequent maintenance.
[Test backup and restore](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md#4-test-backup-and-restore) ·
[Offline updates](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#update-a-node) ·
[HTTPS updates](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md#update-and-recover)

## Check existing encrypted mounts before a package update

The updated ZFS package mounts automatically managed child filesystems that inherit the
unlock root's key before the guests start. Before rebooting, check the configured
mountpoints of those filesystems. For each currently unmounted filesystem, check the
underlying directory for files and preserve any data already there before mounting the
dataset. Resolve duplicate paths and leave `overlay=off` for mounts required at startup.
If a mount fails at boot, keep the guests stopped and use the journal and `findmnt` to
check the mount sources before retrying.
