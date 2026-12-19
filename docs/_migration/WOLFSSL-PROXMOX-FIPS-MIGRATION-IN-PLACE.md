# wolfSSL FIPS for Proxmox VE — In-place conversion

Use this guide to convert existing Proxmox VE 9.2 nodes. Install the wolfSSL packages, reboot,
then replace the existing storage encryption and keys.

For an existing Ceph cluster with an installer ZFS boot mirror, start with
[Experimental migration to encrypted ZFS root](https://github.com/wolfSSL/wolfssl-proxmox-fips/blob/v2.2.1/docs/_migration/WOLFSSL-PROXMOX-FIPS-MIGRATION-ENCRYPTED-ZFS-ROOT.md).

Run as root unless directed otherwise. Substitute site values for placeholders. Stop at failed
commands or checks except for the expected refusals identified below.

Complete section 1, then follow your storage path.

- **Three-node Ceph** with no spare host. Run section 2 once on the stock cluster. Run sections
  3.1, 4 and 5 on each node in turn, then sections 8–10 once all nodes are converted.
- **Standalone LUKS.** Follow sections 3.2, 4, 6 and 9–10.
- **Standalone ZFS.** Follow sections 4, 7 and 9–10.

## 1. Requirements and sequence

Require an **ext4/LVM root**, separate data disks and console access through reboot. Keep the
installed Proxmox version and wait for any missing support rebuilds. For Secure Boot, use the
[signed shim/GRUB path](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#4-enroll-the-kernel-signing-key).

The PVE 9.2.32 walkthroughs covered standalone LUKS, standalone ZFS guest storage, and three-node
Ceph with RBD and CephFS on Ready and licensed v5. RBD-only clusters, HA-managed guests, Proxmox
Backup Server, and separate OSD DB/WAL devices require separate qualification.

Record guest data checks. Keep current guest backups off-node or encrypted, and protected off-node
copies of LUKS headers and keys or ZFS keys. Existing archives on installer `local`
stay plaintext after its content list changes. Delete those copies after section 10 passes.

[Rewrap scrypt-protected PBS keys](WOLFSSL-PROXMOX-FIPS-MIGRATION-PVE.md#1-prepare-the-destination)
before conversion and retain the original backup keys. Review
[Foundation's cryptographic scope](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#1-requirements-and-repository-choice)
and use one channel across all nodes.

| Backend | Required starting state |
| --- | --- |
| Ceph | Three OSD hosts, quorum and capacity for all guests on two hosts. Stock Tentacle 20.2.5, cluster created on 20.2.4 or later. Existing encrypted OSDs will be recreated. Proxmox RBD and kernel CephFS use `client.admin`. |
| LUKS | LUKS2 data volume with key-file unlock in `/etc/crypttab`, an `/etc/fstab` mount and Proxmox directory storage with `is_mountpoint yes`. Require stock `cryptsetup` for section 3.2. |
| ZFS | Unencrypted data pool root, separate AES-256-GCM encryption root, raw key file and administrator-managed boot key-loading unit. |

On ZFS, inspect the data pool and old encrypted dataset before any change.

```sh
zfs get -H encryption,encryptionroot <pool> <old-dataset>
```

Require `<pool>` to show `encryption off` and `encryptionroot -`. Require `<old-dataset>` to show
`encryption aes-256-gcm` and itself as encryption root. Its tree must be disjoint from
`<pool>/secure`.

Budget full configured sizes for **all incoming volumes** plus the largest within-pool move and
operational headroom. `zsecure` uses thick provisioning. Section 7.2 checks space before each move.

Before any change, inventory snapshots on **every node**; these commands list that node's guests:

```sh
for id in $(qm list | awk 'NR>1 {print $1}'); do echo "== VM $id"; qm listsnapshot $id; done
for id in $(pct list | awk 'NR>1 {print $1}'); do echo "== CT $id"; pct listsnapshot $id; done
```

On every Ceph node, also record the hosted monitor, manager and metadata-server instances:

```sh
for d in /var/lib/ceph/mon/ceph-* /var/lib/ceph/mgr/ceph-* /var/lib/ceph/mds/ceph-*; do [ -d "$d" ] && echo "$d"; done
```

Record each hosted role and instance ID (after `ceph-`), even if the last MDS directory is absent
and the loop exits 1. Require three monitors with hostname IDs and an off-node standby for each
active manager and MDS. On RBD-only clusters, skip CephFS steps and absent MDS entities.

On one Ceph node, verify the starting state:

```sh
ceph versions
ceph -s
ceph osd pool ls detail
ceph osd crush rule dump
ceph pg stat
pveceph auth status
```

Require Tentacle 20.2.5 for every daemon, `HEALTH_OK`, replicated pools with size 3/min_size 2,
a host failure domain in each pool's CRUSH rule, all PGs `active+clean`, and current keys using
`aes256k` with no pending keys. Check the `mgr:` standbys and, with CephFS, at least one MDS
standby in `ceph -s`.

Before changing HA or storage, complete
[Foundation, section 3](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#3-add-the-repository-and-preferences)
on **every node**, including `ceph-tentacle` for Ceph or both preference packages for ZFS.
Then simulate the installation on each node, replacing `<profile>` with `ceph`, `luks` or `zfs`:

```sh
apt -s install --allow-downgrades wolfssl-fips-pve-<profile>
```

Check sources, versions and removals against section 4. For any downgrade of a security-updated
package, confirm the replacement includes the required fixes. Stop on a missing fix or
unsatisfied dependency. Defer general upgrades until the node completes Foundation section 5.

On one Ceph node, record the HA configuration and status before changing any resource:

```sh
ha-manager config
ha-manager status
```

Record each requested HA state (default `started`). Set every resource to `ignored` using its
`vm:<vmid>` or `ct:<ctid>` ID. HA migration omits storage mapping and HA recovery can repopulate
evacuated nodes.

```sh
ha-manager set <sid> --state ignored
```

Repeat both HA checks. Require `state ignored` for every configured resource until section 10
passes.

**Confirm the redundancy window.** Each OSD rebuild leaves two copies until backfill completes. A
second failure blocks I/O. Convert one node at a time and restore quorum, `HEALTH_OK` and clean PGs
between nodes. OSD changes, restarts and reboots can stall guests.

Schedule downtime for reboots, container moves and TPM-state moves. LUKS and ZFS guests may
otherwise stay online. LUKS re-encryption can stall I/O. Separate procedures are required for
dedicated Ceph DB/WAL devices, older clusters, dedicated storage users, external admin-key holders,
unencrypted ZFS guest datasets, HA failover and replication jobs.

After backups and the APT check, remove snapshots of volumes that must move (installer storage, old
ZFS dataset and local Ceph evacuation volumes). Before section 4 or any move, require only `current`
(`You are here!`) on affected guests. Snapshots on volumes staying in place, including RBD and the
LUKS directory, may remain. Keep `--delete 1` so sources can be retired within the ZFS space budget.

## 2. Prepare the stock Ceph cluster

Run once while all three nodes use stock packages. During rolling conversion, use a stock node for
web/API login. Stock nodes reject tickets issued by converted nodes. Complete the roll before
returning to normal operation.

### 2.1 Select corosync's OpenSSL crypto model

Require `Quorate: Yes` and all three members before editing the shared configuration:

```sh
corosync-cmapctl | grep -E "totem\.(crypto|secauth)|config_version"
cp /etc/pve/corosync.conf /etc/pve/corosync.conf.new
```

Edit `/etc/pve/corosync.conf.new`. In the existing `totem` section, set the following and
increment the existing `config_version` by one, preserving the other cluster settings:

```text
crypto_model: openssl
crypto_cipher: aes256
crypto_hash: sha256
secauth: on
config_version: <current-version + 1>
```

Publish the file, then check the live configuration and quorum:

```sh
mv /etc/pve/corosync.conf.new /etc/pve/corosync.conf
corosync-cmapctl | grep -E "totem\.(crypto|secauth)|config_version"
journalctl -u corosync --since -2min --no-pager | tail -15
pvecm status | grep -E "Quorate|Total votes|Config Version"
```

Require the new config version, `openssl`, `aes256`, `sha256`, `Quorate: Yes` and three votes. Stock
corosync applies the change live.

### 2.2 Prepare Ceph messaging and clients

Require `HEALTH_OK` before applying the transitional settings:

```sh
ceph -s
ceph osd set noout
for k in ms_cluster_mode ms_service_mode ms_client_mode ms_mon_cluster_mode ms_mon_service_mode ms_mon_client_mode; do
  ceph config set global $k 'secure crc'
done
ceph config set global ms_bind_msgr2 true
ceph config set global plugin_crypto_accelerator crypto_openssl
ceph config set global rbd_default_map_options ms_mode=secure
ceph osd unset noout
ceph config dump | grep -E "ms_|plugin_crypto|rbd_default"
```

Require all six modes `secure crc`, msgr2 enabled, `crypto_openssl` and RBD map option
`ms_mode=secure` until section 8.

```sh
cp /etc/pve/ceph.conf /root/ceph.conf.before-msgr2
ceph mon dump
```

Set `[global]` `mon_host` in `/etc/pve/ceph.conf` to every intended monitor's v2 endpoint on port
3300.
[Ceph monitor address format](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#41-kernel-cephfs)

```sh
grep -n mon_host /etc/pve/ceph.conf
```

For each kernel CephFS storage, replace `<cephfs-storage>` with its Proxmox storage ID. Inspect
the named storage first:

```sh
pvesh get /storage/<cephfs-storage>
```

If the storage has no `options` line:

```sh
pvesm set <cephfs-storage> --options ms_mode=secure
```

With existing options, resubmit the full list. Replace any existing `ms_mode=` entry so
`ms_mode=secure` appears once.

```sh
pvesm set <cephfs-storage> --options <existing-options>,ms_mode=secure
```

Check that earlier options remain and `ms_mode=secure` is present:

```sh
pvesh get /storage/<cephfs-storage>
ceph -s
```

Require the new option and `HEALTH_OK`. Kernel clients take the secure setting at their next
map or mount during each node's conversion reboot.

## 3. Prepare the node before package installation

### 3.1 Ceph: evacuate guests and drain OSDs

Keep HA resources `ignored`. Before each migration, run these checks on the target node.

```sh
pvecm status | grep -E "Quorate|Total votes"
ceph -s
ceph osd tree
```

Require `Quorate: Yes`, three votes, `HEALTH_OK`, and the target's OSDs `up` and `in`
(reweight `1.00000`). On a **converted** target, also inspect its kernel clients:

```sh
findmnt -t ceph -o TARGET,OPTIONS; grep -H . /sys/bus/rbd/devices/*/config_info 2>/dev/null || echo "no rbd maps on $(hostname)"
```

On converted targets require `ms_mode=secure` on every CephFS mount and RBD map. An empty RBD map
list is valid. Stock clients retain their modes until reboot. On the source, inventory guests.

```sh
qm list; pct list
```

For VMs and containers whose volumes are already on shared Ceph storage:

```sh
qm migrate <vmid> <target-node> --online
pct migrate <ctid> <target-node> --restart
```

For a VM with local disks, move them to encrypted RBD during migration:

```sh
qm migrate <vmid> <target-node> --online --with-local-disks --targetstorage <rbd-storage>
```

For a container with local volumes, map them to encrypted RBD during restart migration:

```sh
pct migrate <ctid> <target-node> --restart --target-storage <rbd-storage>
```

On `<target-node>`, check the migrated container's configuration:

```sh
pct config <ctid>
```

Require `rootfs` and every managed `mp<N>` on encrypted `<rbd-storage>`. Verify each migrated
guest's destination volumes. Leave the monitor, manager and MDS in place. Once evacuated, require
`HEALTH_OK` and check this node's OSDs.

```sh
IDS=$(ceph osd ls-tree $(hostname)); echo "OSDS on $(hostname): $IDS"
ceph -s | head -20
ceph osd ok-to-stop $IDS
```

Require `ok_to_stop` to be true with no unsafe PGs. Mark these OSDs out **before** stopping
them, then wait for Ceph to report them down:

```sh
for id in $IDS; do ceph osd out $id; done
sleep 10
for id in $IDS; do systemctl stop ceph-osd@$id; done
for id in $IDS; do for i in $(seq 1 30); do ceph osd dump | grep -q "^osd\.$id down" && break; sleep 2; done; done
ceph osd tree down
```

Wait for every ID in `$IDS` to report `down` (60-second timeout per OSD) before reading PG state.
Then wait for peering.

```sh
for i in $(seq 1 60); do ceph pg stat | grep -qE "peering|activating|unknown" || break; sleep 5; done; ceph pg stat
```

Require **every PG active**. A timeout fails this check. Undersized or degraded PGs are expected
with two copies.

**Warning.** The next commands destroy OSDs, headers and unlock keys. Confirm the two-copy window,
OSD IDs and this node's disk paths. Replace the example disks with the actual list.

```sh
for id in $IDS; do pveceph osd destroy $id --cleanup 1; done
blkid -t TYPE=crypto_LUKS -o device; echo "(LUKS devices left above)"
lsblk -o NAME,SIZE,TYPE,FSTYPE <osd-disk> <osd-disk>
ceph -s | head -20
```

Confirm the selected OSD disks are empty and their LUKS devices are gone. Repeat the PG check
above after destruction and require **every PG active** before installing packages. Confirm that
this node has no OSD left before disabling its stale activation units.

```sh
ceph osd ls-tree $(hostname)
```

Require an empty OSD list before disabling this node's stale activation units. The first unit
listing may already be empty.

```sh
ls /etc/systemd/system/multi-user.target.wants/ | grep '^ceph-volume@lvm-'
for u in $(ls /etc/systemd/system/multi-user.target.wants/ | grep '^ceph-volume@lvm-'); do systemctl disable "$u"; done
ls /etc/systemd/system/multi-user.target.wants/ | grep '^ceph-volume@lvm-' || echo "no ceph-volume activation units enabled"
```

Require no enabled activation units, then continue with section 4. Section 5 creates new OSDs
and enables their units before another node is converted.

### 3.2 LUKS: normalize keyslots and credentials with stock cryptsetup

Use stock cryptsetup before section 4. Keep the volume open and mounted. Use the persistent
data-device path, mapper name and third field of its boot entry (`<old-keyfile>`).

```sh
awk -v m='<mapping>' '$1 == m' /etc/crypttab
stat -c '%s bytes' <old-keyfile>
```

Require at least 14 bytes for every key file and passphrase. Check recovery passphrases separately.
LUKS stores no length. Count non-ASCII credentials in bytes.

If the boot key file is shorter than 14 bytes, choose an unused `<interim-keyfile>` path in
the protected key directory and replace it now using stock cryptsetup:

```sh
(umask 077; dd if=/dev/urandom of=<interim-keyfile> bs=64 count=1 status=none)
cryptsetup luksAddKey --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 --key-file <old-keyfile> <data-disk> <interim-keyfile>
cryptsetup open --test-passphrase -v --key-file <interim-keyfile> <data-disk>
```

Require `Key slot <n> unlocked.` and `Command successful.` Change the third field of the
`<mapping>` entry in `/etc/crypttab` to `<interim-keyfile>`, preserving its other fields, and
read it back:

```sh
awk -v m='<mapping>' '$1 == m' /etc/crypttab
```

Only after the new key works and the boot entry names it, remove the short key's slot and
test its refusal:

```sh
cryptsetup luksRemoveKey <data-disk> <old-keyfile>
cryptsetup open --test-passphrase --key-file <old-keyfile> <data-disk>
```

Require `No key available with this passphrase.` and exit status 2 before deleting the file:

```sh
shred -u <old-keyfile>
```

Use `<interim-keyfile>` as `<old-keyfile>` until section 6.

For each short passphrase, enter the old passphrase, then a replacement of at least 14 bytes.

```sh
cryptsetup luksChangeKey --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 \
  --keyslot-cipher aes-cbc-essiv:sha256 --keyslot-key-size 256 <data-disk>
```

Require success before continuing. Inventory every keyslot, including its iteration count:

```sh
for d in $(blkid -t TYPE=crypto_LUKS -o device); do echo "== $d"; cryptsetup luksDump "$d" | sed -n '/^Keyslots:/,/^Tokens:/p' | grep -E '^ +[0-9]+: luks2|PBKDF:|Iterations:'; done
```

Convert each Argon2 slot and each PBKDF2 slot above 10,000,000 iterations. For a key-file slot,
supply `--key-file <old-keyfile>` without brackets. For a passphrase slot, omit the option and enter
the passphrase.

```text
cryptsetup luksConvertKey --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 --key-slot <slot> [--key-file <old-keyfile>] <data-disk>
```

Check each slot after conversion.

```sh
cryptsetup luksDump <data-disk> | grep -E '^ +[0-9]+: luks2|PBKDF:|Iterations:|Cipher:|cipher:'
```

Require PBKDF2 at ≤10,000,000 iterations in every slot (1,000,000 for replaced or converted slots),
and credentials ≥14 bytes. Exclude the volume-key digest's final `Iterations:` line. Section 6
replaces XTS ciphers after reboot.

## 4. Install and activate the packages on this node

Review the actual transaction against section 1's simulation and security-fix check. Proxmox support
and authentication rebuilds can appear under `Upgrading:`. Other rebuilds can appear under
`Downgrading:`.

Both channels keep Debian OpenSSL, NSS and libgcrypt. Stop if APT proposes removing packages
from the stock node. On Ceph, installation restarts the manager and may trigger failover.
Monitors and MDS switch at reboot.

[Test admin SSH access](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#2-prepare-ssh-access)
and keep section 1's channel, components and preferences. Follow Foundation's
[signing-key enrollment](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#4-enroll-the-kernel-signing-key)
and [package installation and SSH refresh](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#5-install-the-packages).
Select the applicable storage profile and complete the backup-client and SSH steps.

For Ceph, require the monitor stop check to succeed before the conversion reboot:

```sh
ceph mon ok-to-stop $(hostname)
```

Then complete [Foundation, section 6: reboot and verification](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#6-reboot-and-verify).
Confirm the MOK promptly at the console, even with `mokutil --timeout -1`. For missed enrollment,
use Foundation's stock-kernel recovery. Guest wrappers activate at reboot, full stop/start or
migration to a rebooted converted node.

Require Foundation's kernel, provider, SSH and management-login checks. On Ceph, verify corosync
and the existing monitor, manager and MDS roles on the new packages. Before storage conversion,
allow only these findings for unfinished steps.

| Backend | Temporary findings |
| --- | --- |
| Ceph | `WARN 21` for absent dm-crypt mappings and `WARN 25` for installer `local` or `local-lvm`. The cluster verifier rejects transitional messenger modes until section 8.1. |
| LUKS | `FAIL 23` for existing XTS data or keyslots, pending packaged unlock and mount setup, or backup staging awaiting conversion. `FAIL 25` for installer `local` or `local-lvm`. |
| ZFS | `FAIL 22` for the pool-root mountpoint, old dataset overlay or pending packaged unlock. `FAIL 25` for installer `local` or `local-lvm`. |

For `WARN 11` or `WARN 13`, apply section 1's security-fix check and
[held-update procedure](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#1-update-the-installed-packages).
Keep preferences in place and contact wolfSSL for required rebuilds. Outbound notification delivery
uses the system OpenSSL. Check 34 lists `pve-notify-worker.service` as informational when it is running
and maps OpenSSL. In v2.2.3 the same unit appears as `WARN 34`. Review the cryptographic scope of
every other service named by `WARN 34`. Resolve or account for other warnings at every verification.

Resolve all other failures before continuing. Section 10 requires **0 FAIL**.

## 5. Ceph: recreate this node's encrypted OSDs

After section 4, follow
[Ceph's encrypted OSD creation and header checks](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds)
from the OSD-creation warning. Use only the disks emptied in section 3.1. Skip cluster
initialization and daemon creation.

Keep unfiltered `ceph-volume lvm list` private. For shared records, extract only OSD IDs, device
paths and LUKS cipher/KDF results.

Require AES-256-CBC with ESSIV-SHA256 and PBKDF2-SHA256 in the new OSD headers, including
keyslot metadata, within the documented iteration ceiling. Check placement and health:

```sh
ceph osd tree
ceph pg stat
ceph -s
ceph health detail
pvecm status
```

Wait for every PG to be `active+clean`, all intended OSDs up/in, `HEALTH_OK`, and `Quorate: Yes`.
Only then repeat sections 3.1, 4 and 5 on the next node. After all three nodes are converted,
continue with section 8.

## 6. LUKS: re-encrypt the existing data volume

### 6.1 Replace the volume key and cipher

Require the converted kernel and LUKS integration to be active using
[LUKS, section 2](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-LUKS.md#2-verify-the-luks-integration).
Keep the existing volume open and mounted. Identify the slot unlocked by the existing key file:

```sh
cryptsetup open --test-passphrase -v --key-file <old-keyfile> <data-disk>
```

Use the reported slot number for `<slot>` below.

**Warning.** Re-encryption rewrites the volume and removes all other keyslots, including the
recovery passphrase. Confirm current backups, header and key copies. Schedule a quiet period and
keep the working key until its replacement passes testing. **Never restore the pre-conversion header
after re-encryption starts.** It lacks the new volume key. If interrupted, follow the recovery steps
below.

```sh
cryptsetup reencrypt --cipher aes-cbc-essiv:sha256 --key-size 256 --pbkdf pbkdf2 --hash sha256 \
  --pbkdf-force-iterations 1000000 --key-file <old-keyfile> --key-slot <slot> <data-disk>
```

Require `Finished, time …`, successful completion and the original mount to remain available
before changing keyslots. If uninterrupted, continue at **Restore the recovery passphrase**.

#### Resume interrupted re-encryption

If interrupted while the volume remains open, resume with the same key file:

```sh
cryptsetup reencrypt --resume-only --key-file <old-keyfile> <data-disk>
```

After a crash or power loss, boot-time opening performs recovery but may leave re-encryption
unfinished. If the volume opens, check:

```sh
cryptsetup status <mapping>
```

If it reports `reencryption: in-progress`, run the resume command above even though the
volume is mounted and guests have started. If the volume does not open, preserve its current
header before explicit repair. Replace `<mountpoint>` with the existing mountpoint; its
original `fstab` entry is still present:

```sh
(umask 077; cryptsetup luksHeaderBackup <data-disk> --header-backup-file /root/<mapping>-header-interrupted.img)
cryptsetup repair --key-file <old-keyfile> <data-disk>
cryptsetup open --key-file <old-keyfile> <data-disk> <mapping>
mount <mountpoint>
```

Resume and require completion. If `--resume-only` reports no recorded re-encryption, no operation
remains. Resolve other errors. If recovery and resume fail, restore guests from pre-conversion
backups.

#### Restore the recovery passphrase

After re-encryption completes, the remaining keyslot still needs its cipher changed.
Convert it, then re-add a recovery passphrase of at least 14 bytes at the interactive prompts:

```sh
cryptsetup luksConvertKey --keyslot-cipher aes-cbc-essiv:sha256 --keyslot-key-size 256 --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 --key-file <old-keyfile> <data-disk>
cryptsetup luksAddKey --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 --keyslot-cipher aes-cbc-essiv:sha256 --keyslot-key-size 256 --key-file <old-keyfile> <data-disk>
```

### 6.2 Replace the boot key file

Generate and test the new key at an unused path in the protected key directory. Retain the old key
through the boot handoff.

```sh
(umask 077; dd if=/dev/urandom of=<new-keyfile> bs=64 count=1 status=none)
cryptsetup luksAddKey --pbkdf pbkdf2 --hash sha256 --pbkdf-force-iterations 1000000 --keyslot-cipher aes-cbc-essiv:sha256 \
  --keyslot-key-size 256 --key-file <old-keyfile> <data-disk> <new-keyfile>
cryptsetup open --test-passphrase --key-file <new-keyfile> <data-disk>
```

Require the new-key test to succeed before changing boot configuration.

### 6.3 Hand boot unlock to the package service

Use the existing mapping, mountpoint and directory storage ID. Complete the file edits and unit
enablement before reboot or guests will lose their storage. Read the volume UUID.

```sh
cryptsetup luksUUID <data-disk>
```

Use that value for `<luks-uuid>`. Edit `/etc/crypttab` directly, replacing the existing entry
for `<mapping>` with exactly:

```text
<mapping> UUID=<luks-uuid> <new-keyfile> luks,noauto
```

Remove only the `/etc/fstab` entry for `<mountpoint>`, regardless of its source. Check both files.

```sh
awk -v m='<mapping>' '$1 == m' /etc/crypttab
findmnt --fstab --mountpoint <mountpoint>; echo "findmnt rc=$?"
```

Require exactly one `crypttab` line matching the entry above, no `findmnt` output and
`findmnt rc=1`. Stop on a missing or duplicate unlock entry or a surviving mount entry.
Immediately configure and enable the packaged unit:

```sh
mkdir -p /etc/wolfssl-fips-pve-luks
printf '%s\n' 'MOUNTPOINT=<mountpoint>' > /etc/wolfssl-fips-pve-luks/<mapping>.conf
systemctl daemon-reload
systemctl enable wolfssl-fips-luks@<mapping>.service
```

**Enable only.** Starting the unit (including with `--now`) can double-mount the volume. Let it
start at next boot. Require the correct `MOUNTPOINT` and enablement links for `multi-user.target`
and `pve-guests.service.requires`. Stopping the unlock unit after startup can stop all guests.
[LUKS unlock recovery](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-LUKS.md#6-resolve-unlock-failures)

Only after the handoff succeeds, re-test the new key, remove the old keyslot and test refusal:

```sh
cryptsetup open --test-passphrase --key-file <new-keyfile> <data-disk> && cryptsetup luksRemoveKey <data-disk> <old-keyfile>
cryptsetup open --test-passphrase --key-file <old-keyfile> <data-disk>
```

Require `No key available with this passphrase.` and exit status 2 for the old key before
deleting its file and backing up the final header:

```sh
shred -u <old-keyfile>
(umask 077; cryptsetup luksHeaderBackup <data-disk> --header-backup-file /root/<mapping>-header.img)
```

Copy the new header and key to protected off-node recovery storage. The boot key remains on
the unencrypted root filesystem; possession of both disks also provides the key.

### 6.4 Move remaining guest volumes and configure backup staging

[Inventory guest volumes](WOLFSSL-PROXMOX-FIPS-MIGRATION-ACCEPTANCE.md#1-check-the-destination),
including detached disks and additional container volumes. Verify the LUKS mapping and mount. Use
the VM disk configuration key for `<disk>`.

**Warning:** `--delete 1` removes the source volume after the copy. Confirm the encrypted
destination and current backups before each move.

```sh
qm disk move <vmid> <disk> <luks-storage> --format qcow2 --delete 1
```

Move TPM state as a raw file with the VM stopped:

```sh
qm shutdown <vmid> --timeout 120
qm disk move <vmid> tpmstate0 <luks-storage> --format raw --delete 1
qm start <vmid>
```

For container root volumes:

```sh
pct shutdown <ctid> --timeout 60
pct move-volume <ctid> rootfs <luks-storage> --delete 1
pct start <ctid>
```

Check the final volume inventory and guest data, then
[restrict installer storage](#restrict-installer-storage).

Configure encrypted container-backup staging using [LUKS, section 4](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-LUKS.md#4-register-encrypted-proxmox-storage),
starting at the staging instructions and substituting `<mountpoint>` for its example mount.
Allow backups on the existing encrypted directory storage:

```sh
pvesm set <luks-storage> --content images,rootdir,backup
```

Continue with sections 9–10.

## 7. ZFS: move data to a new encryption root

### 7.1 Create encrypted storage on the existing pool

After reboot, complete
[ZFS activation checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md#2-verify-wolfzfs-activation).
Require unused paths for `<pool>/secure`, `/<pool>/secure` and `/etc/zfs/keys/<pool>-secure.key`. On
the existing pool, follow
[encrypted dataset and unlock setup](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md#3-create-the-encrypted-dataset-and-boot-unlock)
from key-directory creation. **Skip `zpool create`.** Enable the packaged unlock service. Defer the
pool-root mountpoint change until section 7.3. Check both roots.

```sh
zfs get -H encryption,keyformat,encryptionroot,keystatus,keyguid,mounted,overlay <pool>/secure <old-dataset>
```

Require the new root to use `aes-256-gcm`, a raw key, `keystatus available`, `overlay off`,
and a key GUID different from the old root's. Retain a protected off-node copy of the new key.

Register `zsecure` and `zbackup` using [ZFS, section 4](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md#4-register-encrypted-proxmox-storage),
through the two storage-registration commands. These are example IDs for the new guest and
backup storage; substitute consistently if already used. Verify the encrypted mount before
registration. Defer disabling installer storage until its volumes have moved below.

### 7.2 Move every volume individually

[Inventory every guest volume](WOLFSSL-PROXMOX-FIPS-MIGRATION-ACCEPTANCE.md#1-check-the-destination)
on the old dataset and installer storage. Use each disk or EFI-state configuration key for `<disk>`.
Section 7.3 resolves outstanding verifier findings.

Move one volume at a time. Before **each** move, check the destination's available capacity
and the source volume's configured `size=`:

```sh
zfs list -o name,avail,used <pool>/secure
qm config <vmid>
```

For a container, use `pct config <ctid>` for the configuration read. Require `avail` to exceed
the volume's full configured size plus headroom, using section 1's budget for the whole move
sequence. This applies to ordinary disks, EFI and TPM state, and container volumes.

**Warning:** These moves remove each source volume after copying it. Confirm the target
encryption root and current backups before proceeding. Move TPM state with the VM stopped;
containers also require a shutdown for the volume move.

```sh
qm disk move <vmid> <disk> zsecure --delete 1
```

For TPM state:

```sh
qm shutdown <vmid> --timeout 120
qm disk move <vmid> tpmstate0 zsecure --delete 1
qm start <vmid>
```

For container root volumes:

```sh
pct shutdown <ctid> --timeout 60
pct move-volume <ctid> rootfs zsecure --delete 1
pct start <ctid>
```

Require successful moves, verify guest data, and use the
[ZFS volume checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md#5-verify-data-and-unlock-after-reboot)
to confirm every destination volume inherits `<pool>/secure`. Review additional container
mounts and detached disks before retiring the source.

### 7.3 Retire the old dataset and key

Identify the old storage ID, unlock unit and key file. Require the old key to serve only the retired
dataset. The old unit must also be dedicated to that dataset, unless it runs `zfs load-key -a`. In
that case verify the packaged unlock service is enabled before disabling the old unit. List
remaining volumes.

```sh
pvesm list <old-zfs-storage>
```

Require an empty storage listing. Inspect the mounted dataset separately because backups,
ISOs, templates, scripts and other retained files can exist outside the Proxmox volume list.
Check the mount tree first. Account for any other filesystem mounted under the old dataset
before inventorying the dataset itself.

```sh
(
  set -e
  old_dataset='<old-dataset>'
  old_mount=$(zfs get -H -o value mountpoint "$old_dataset")
  test "$old_mount" != /
  test "$(findmnt -n -o SOURCE --mountpoint "$old_mount")" = "$old_dataset"
  findmnt --submounts --mountpoint "$old_mount"
  find "$old_mount" -xdev -mindepth 1 -print
)
```

Review the inventory, including hidden paths. To retain files, use an unused absolute
`<retained-directory>` on a verified encrypted dataset under `<pool>/secure`. Keep the source
quiesced, copy the data and require an empty checksum-based comparison:

```sh
(
  set -e
  old_dataset='<old-dataset>'
  old_mount=$(zfs get -H -o value mountpoint "$old_dataset")
  retained='<retained-directory>'
  test "$old_mount" != /
  test "$(findmnt -n -o SOURCE --mountpoint "$old_mount")" = "$old_dataset"
  test "$(realpath -m "$retained")" = "$retained"
  case "$retained/" in "$old_mount/"*) exit 1 ;; esac
  test ! -e "$retained"
  destination=$(findmnt -n -o SOURCE --target "$(dirname "$retained")")
  test "$(zfs get -H -o value encryptionroot "$destination")" = '<pool>/secure'
  mkdir -m 0700 "$retained"
  rsync -aHAXx --exclude='/.zfs/' "$old_mount/" "$retained/"
  changes=$(rsync -aHAXxnci --exclude='/.zfs/' "$old_mount/" "$retained/")
  test -z "$changes"
)
```

Record and verify access to retained files. Inspect every `dir` definition in `/etc/pve/storage.cfg`
for paths, custom content directories and mountpoint checks under the old mount. Stop affected
workloads and jobs. Record each definition, then remove and re-add it with the same ID, content
types and node restrictions. Remap paths and custom directories to encrypted storage and mountpoint
checks to the actual encrypted mount.

Require active storage in `pvesm status --storage <dir-storage>` and retained content in
`pvesm list <dir-storage>`. On failure restore the recorded definition and keep the dataset. Update
other path references and account for every item before the destruction preview.

```sh
zfs destroy -nvr <old-dataset>
```

**Warning.** Recursive destruction also removes descendants. Require a successful dry run listing
only `<old-dataset>`. Stop on any child, snapshot or entry under `<pool>/secure`. Verify all
required data is accounted for before retiring storage and keys.

```sh
(
  set -e
  pvesm remove <old-zfs-storage>
  zfs destroy -r <old-dataset>
  systemctl disable <old-loadkey-unit>
  shred -u <old-zfs-key>
  zfs set -u mountpoint=none <pool>
  zfs get -H mountpoint,mounted <pool> <pool>/secure
  mountpoint /<pool>/secure
)
```

Keep `-u`: changing the mountpoint without it attempts to unmount the busy pool root.
Require `mountpoint=none` on the pool and the new encrypted mount to remain available; the
pool-root change takes effect at the next boot.

[Restrict installer storage](#restrict-installer-storage) and complete
[Backup destination and staging configuration](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md#2-protect-the-destination-and-temporary-files),
then continue with sections 9–10.

## 8. Finalize the converted Ceph cluster

Begin after all three nodes have rebooted on wolfSSL, all OSDs have been recreated, quorum is
intact, PGs are `active+clean` and health is `HEALTH_OK`. Restart Ceph before rotating keys and
refresh every client before committing the admin key. Both steps replace stock-era sessions.

### 8.1 Require secure-only connections

Follow [Ceph's secure-only transition and verification](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#5-require-secure-connections-and-verify).
After each restart, require all monitors in quorum and clean PGs. Expect guest I/O stalls.

### 8.2 Replace the corosync key

Generate and stage the new key once on a converted node:

```sh
corosync-keygen -k /root/corosync-authkey.new
cp /root/corosync-authkey.new /etc/pve/priv/corosync-authkey.new && rm /root/corosync-authkey.new
```

Install the staged key on **every node before reloading**:

```sh
install -m 0400 /etc/pve/priv/corosync-authkey.new /etc/corosync/authkey
```

After all three installations succeed, reload once and check quorum:

```sh
corosync-cfgtool -R
journalctl -u corosync --since -1min --no-pager | grep -E 'crypto reconfigured' | tail -3
pvecm status | grep -E "Quorate|Total votes"
```

Require crypto reconfiguration, `Quorate: Yes` and three votes before removing the staged copy:

```sh
rm /etc/pve/priv/corosync-authkey.new
```

### 8.3 Replace the cephx keys

Rotate stock-generated cephx keys, including existing `aes256k` keys skipped by the service-key
migration helper. Retain the recreated OSDs' new OSD, lockbox and dm-crypt keys.

```sh
pveceph auth status
ceph auth ls | grep -E "^(osd|mon|mgr|mds|client)\." | sort
```

Require `aes256k` current keys and no pending keys. Use this entity listing and the per-node
daemon inventory from section 1 for the rotations below. Apply daemon keys only to instances
hosted on that node, using their actual IDs.

Create the protected directory for old-key probes on **every node**, before copying any keys:

```sh
install -d -m 0700 /root/cephx-compare
```

Choose an unused `<staging>` directory under the root-only, cluster-shared `/etc/pve/priv`.
Create it once on the node that will run the rotations and keep the cluster-wide old-key copies:

```sh
mkdir -p <staging>
```

Keep keyrings and JSON out of output and logs. Stop on the first rotation or keyring-update failure.
Keep old copies until refusal checks pass.

#### Monitor key

Once, on the rotation node, save its old monitor keyring before rotating:

```sh
(
  set -e
  cp /var/lib/ceph/mon/ceph-$(hostname)/keyring /root/cephx-compare/mon.old.keyring
  ceph auth rotate mon. --key_type aes256k -f json > /dev/null
  ceph auth get mon. > <staging>/mon.keyring
  ceph-authtool /etc/pve/priv/ceph.mon.keyring --import-keyring <staging>/mon.keyring
)
```

Update the local keyring on **every monitor node before any restart**:

```sh
(
  set -e
  ceph-authtool /var/lib/ceph/mon/ceph-$(hostname)/keyring --import-keyring <staging>/mon.keyring
  chown ceph:ceph /var/lib/ceph/mon/ceph-$(hostname)/keyring
)
```

Then process one monitor node at a time. Require the stop check to preserve quorum before
running the restart:

```sh
ceph mon ok-to-stop $(hostname)
```

```sh
systemctl reset-failed ceph-mon@$(hostname); systemctl restart ceph-mon@$(hostname)
ceph mon stat; ceph health
```

Require all three monitors in quorum and `HEALTH_OK` after each restart. After the last
restart, run both probes on the rotation node:

```sh
timeout 30 ceph -n mon. -k /root/cephx-compare/mon.old.keyring --connect-timeout 10 mon stat; echo "exit status $?"
timeout 30 ceph -n mon. -k /var/lib/ceph/mon/ceph-$(hostname)/keyring --connect-timeout 10 mon stat; echo "exit status $?"
```

For this and the following old/new-key checks, require the old key to fail with status 13 and
`RADOS permission denied (error connecting to the cluster)`, and the new key to return the
monitor map with status 0. A missing-file error or timeout is not proof of key refusal.

#### Manager, metadata-server, bootstrap and crash keys

On the rotation node, rotate each existing `client.bootstrap-{osd,mds,mgr,rbd,rbd-mirror,rgw}` and
`client.crash` once. Use the full entity name for `<entity>`. Rotate manager and MDS keys on their
hosts below.

```sh
(
  set -e
  ceph auth get <entity> > /root/cephx-compare/<entity>.old.keyring
  ceph auth rotate <entity> --key_type aes256k -f json > /dev/null
  ceph auth get <entity> > <staging>/<entity>.keyring
)
```

If `client.crash` is present, update and probe its shared keyring once:

```sh
(
  set -e
  ceph-authtool /etc/pve/ceph/ceph.client.crash.keyring --import-keyring <staging>/client.crash.keyring
  timeout 30 ceph -n client.crash -k /etc/pve/ceph/ceph.client.crash.keyring --connect-timeout 10 mon stat
)
```

Require the monitor map and exit status 0.
On each node in turn, check health and standby availability before rotating any hosted key:

```sh
ceph -s
```

Require `HEALTH_OK` and an off-node standby for each role active here. Check `mgr:` standbys and,
for active MDS, at least `1 standby` in `mds:`. Proceed only for hosted instances with the required
standby.

```sh
(
  set -e
  for d in /var/lib/ceph/mgr/ceph-* /var/lib/ceph/mds/ceph-*; do
    [ -d "$d" ] || continue
    t=$(basename "$(dirname "$d")"); i=${d##*/ceph-}
    cp "$d/keyring" /root/cephx-compare/$t.$i.old.keyring
    systemctl stop ceph-$t@$i
    ceph auth rotate $t.$i --key_type aes256k -f json > /dev/null
    ceph auth get $t.$i > <staging>/$t.$i.keyring
    ceph-authtool "$d/keyring" --import-keyring <staging>/$t.$i.keyring
    chown ceph:ceph "$d/keyring"
    systemctl reset-failed ceph-$t@$i
    systemctl restart ceph-$t@$i
  done
)
```

On this node, list every deployed bootstrap keyring, then update and probe each copy:

```sh
ls -l /var/lib/ceph/bootstrap-*/ceph.keyring
```

If no file exists, `ls` reports `No such file or directory` with status 2; there is no deployed
copy on this node. Otherwise, account for every listed file:

```sh
(
  set -e
  for f in /var/lib/ceph/bootstrap-*/ceph.keyring; do
    [ -f "$f" ] || continue
    e=client.$(basename "$(dirname "$f")")
    ceph-authtool "$f" --import-keyring <staging>/$e.keyring
    timeout 30 ceph -n $e -k "$f" --connect-timeout 10 mon stat
  done
)
```

Require a monitor map and status 0 for every deployed copy, including bootstrap keyrings beyond the
usual `client.bootstrap-osd`. Verify this node's manager and MDS instances.

```sh
sleep 15
for d in /var/lib/ceph/mgr/ceph-* /var/lib/ceph/mds/ceph-*; do
  [ -d "$d" ] || continue
  t=$(basename "$(dirname "$d")"); i=${d##*/ceph-}
  systemctl is-active ceph-$t@$i
  timeout 30 ceph -n $t.$i -k /root/cephx-compare/$t.$i.old.keyring --connect-timeout 10 mon stat; echo "OLD $t.$i exit status $?"
  timeout 30 ceph -n $t.$i -k "$d/keyring" --connect-timeout 10 mon stat; echo "NEW $t.$i exit status $?"
done
ceph -s
```

Before the next node, require all hosted services active, inventoried daemons present, quorum, clean
PGs, `HEALTH_OK` and passing old/new-key probes. Check active and standby roles after failover.
After the last node, probe each existing bootstrap and crash entity on the rotation node, including
entities without a deployed consumer.

```sh
for e in client.bootstrap-osd client.bootstrap-mds client.bootstrap-mgr client.bootstrap-rbd client.bootstrap-rbd-mirror client.bootstrap-rgw client.crash; do
  timeout 30 ceph -n $e -k /root/cephx-compare/$e.old.keyring --connect-timeout 10 mon stat; echo "OLD $e exit status $?"
  timeout 30 ceph -n $e -k <staging>/$e.keyring --connect-timeout 10 mon stat; echo "NEW $e exit status $?"
done
```

Require the same old-key refusal and new-key success. If a new-key probe instead reports
`Error EACCES: access denied` without `error connecting to the cluster`, authentication
succeeded but the command was denied; this still proves the new key authenticates.

#### Proxmox storage client key

Keep `client.admin`'s old key valid until every client has refreshed. On the rotation node,
inspect its pending-key promotion policy:

```sh
ceph config help mon_auth_client_pending_key_auto_promote
ceph config get mon mon_auth_client_pending_key_auto_promote
```

Require the original value to be the default `true`. Disable automatic promotion, retain
the old key and create the pending key:

```sh
(
  set -e
  ceph config set mon mon_auth_client_pending_key_auto_promote false
  cp /etc/pve/priv/ceph.client.admin.keyring /root/cephx-compare/admin.old.keyring
  ceph auth get-or-create-pending client.admin -f json > <staging>/admin-pending.json
)
```

From `pending_key` in the protected JSON file, update all these copies without changing
their format:

- `/etc/pve/priv/ceph.client.admin.keyring`: replace its `key` value.
- `/etc/pve/priv/ceph/<rbd-storage>.keyring`: replace its `key` value for each RBD storage.
- `/etc/pve/priv/ceph/<cephfs-storage>.secret`: replace the bare key for each CephFS storage.

Test the updated default keyring and then the old keyring, and confirm the key remains pending:

```sh
timeout 30 ceph --connect-timeout 10 mon stat; echo "new (pending) key exit status $?"
timeout 30 ceph -k /root/cephx-compare/admin.old.keyring --connect-timeout 10 mon stat; echo "old key exit status $?"
ceph auth get client.admin | grep -c "pending_key\|pending key"
```

Require **both keys to succeed with status 0**, including after the pending key has been used,
and one pending entry.

Refresh every running Ceph-backed VM and container using the migrations from section 3.1,
now between converted nodes. Refresh CephFS on every node after arranging for the mount to
be unused:

```sh
umount /mnt/pve/<cephfs-storage>; pvesm status --storage <cephfs-storage>
```

Wait for `pvesm status` to report `active` after remount, then inspect the mount.

```sh
pvesm status --storage <cephfs-storage>
findmnt -t ceph -o TARGET,OPTIONS
```

Require successful unmount, active storage and `ms_mode=secure` on the new mount. Commit
only after every client has refreshed:

```sh
ceph auth commit-pending client.admin
```

A successful commit is silent. Stop on `no pending key` even with status 0. Early automatic
promotion can invalidate the old key before clients refresh. Test both keys after commit.

```sh
timeout 30 ceph -k /root/cephx-compare/admin.old.keyring --connect-timeout 10 mon stat; echo "OLD admin exit status $?"
timeout 30 ceph --connect-timeout 10 mon stat; echo "NEW admin exit status $?"
```

Require old-key refusal with status 13 and the connection-authentication error described
above, and new-key success with status 0. Restore the default promotion policy:

```sh
ceph config rm mon mon_auth_client_pending_key_auto_promote
ceph config get mon mon_auth_client_pending_key_auto_promote
```

Require `true`, active RBD and CephFS storage, and `HEALTH_OK`. After every probe succeeds,
remove the old-key copies on **every node**:

```sh
rm -r /root/cephx-compare
```

Remove the staged keyrings and pending-key JSON once, from the rotation node:

```sh
rm -r <staging>
```

## 9. Replace SSH host keys and root's key

Rotate one node at a time with console access. Keep the old keys and their authorization
until fresh access works in both directions. The following procedure can also be used to rotate
existing host and cluster keys on nodes with the qualified managed OpenSSH package. Compare
root public-key digests across cluster nodes.

```sh
cut -d' ' -f2 /root/.ssh/id_rsa.pub | sha256sum
```

Require distinct root keys; shared clone keys need review before replacing entries in the
cluster-wide authorized-key file. Run this procedure after installing the applicable wolfSSL
packages. The sequence expects existing root RSA and host RSA/ECDSA key files. New connections can fail between moving the old keys and reloading SSH.

### 9.1 Retain the old keys

`/root/ssh-keys-old` must not exist. If an earlier attempt left it behind, preserve its files
and restore the keys as described in section 9.5 before starting again. Create the directory:

```sh
mkdir -m 0700 /root/ssh-keys-old
```

Stop if `mkdir` fails, including `File exists`. Only after it succeeds, move all six files:

```sh
mv /etc/ssh/ssh_host_rsa_key /etc/ssh/ssh_host_rsa_key.pub /etc/ssh/ssh_host_ecdsa_key /etc/ssh/ssh_host_ecdsa_key.pub /root/.ssh/id_rsa /root/.ssh/id_rsa.pub /root/ssh-keys-old/
```

Require the move to succeed before generating replacements.

### 9.2 Generate and inspect the replacements

The managed `ssh-keygen` selects the provider itself. The command prefixes also select
the provider for nodes using the earlier APT packages.

```sh
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf ssh-keygen -q -t rsa -b 3072 -N '' -f /etc/ssh/ssh_host_rsa_key
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf ssh-keygen -q -t ecdsa -b 256 -N '' -f /etc/ssh/ssh_host_ecdsa_key
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf ssh-keygen -q -t rsa -b 4096 -N '' -f /root/.ssh/id_rsa
ssh-keygen -lf /etc/ssh/ssh_host_rsa_key.pub
ssh-keygen -lf /etc/ssh/ssh_host_ecdsa_key.pub
ssh-keygen -lf /root/.ssh/id_rsa.pub
```

Require all three generation commands to succeed. Verify fingerprints for 3072-bit RSA, 256-bit
ECDSA and 4096-bit RSA, in order.

### 9.3 Serve the new host keys

```sh
/usr/sbin/sshd -t && systemctl reload ssh
systemctl is-active ssh
```

Require a successful configuration check and reload. If `ssh.socket` is active, restart
`ssh.service` in place of the reload, as in
[Installation, section 2](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#2-prepare-ssh-access).
Confirm that the listener reports `active`.

### 9.4 Refresh cluster host trust and authorization

On the rotated node, update the cluster's cached RSA host key and merge its new root public key.

```sh
pvecm updatecerts
ssh-keygen -lf /etc/pve/local/ssh_known_hosts
grep -cF "$(cut -d' ' -f2 /root/.ssh/id_rsa.pub)" /etc/pve/priv/authorized_keys
```

Require the cached RSA fingerprint to match the new console fingerprint from section 9.2.
Check that every peer sees the same cached fingerprint at `/etc/pve/nodes/<node>/ssh_known_hosts`.
Require a count of `1` for the new root key. Keep the old authorization through section 9.5.

### 9.5 Verify fresh access

At the console, read the new ECDSA fingerprint:

```sh
ssh-keygen -lf /etc/ssh/ssh_host_ecdsa_key.pub
```

On the workstation, repeat [Foundation's host-key refresh](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#5-install-the-packages)
and require a fresh administrative login with the matching fingerprint.

In a cluster, check Proxmox's migration SSH path from this node to every peer and from each
peer back to this node. Replace `<peer>` with the destination node's hostname and `<peer-ip>`
with its address for each direction:

```sh
/usr/bin/ssh -e none -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -i /root/.ssh/id_rsa -o HostKeyAlias=<peer> -o UserKnownHostsFile=/etc/pve/nodes/<peer>/ssh_known_hosts -o GlobalKnownHostsFile=none root@<peer-ip> 'echo REMOTE_OK $(hostname)' < /dev/null
```

Require `REMOTE_OK <peer>` in every direction before cleanup or processing another node.
If a check in sections 9.2–9.5 fails, keep the recovery copies. To restore the old keys,
put the old files back at their original paths, check and reload SSH as in section 9.3,
then run `pvecm updatecerts` to restore their cluster host trust and root authorization.
Repeat the access checks with the old host fingerprints. Remove the abandoned replacement
root public key from `/etc/pve/priv/authorized_keys` after confirming recovery.

### 9.6 Remove the old keys

After the access checks pass, remove the old root public-key entry from
`/etc/pve/priv/authorized_keys`. Match the public-key field to
`/root/ssh-keys-old/id_rsa.pub` and leave other accounts and nodes' entries in place.
Check access in both directions again, then remove the saved old keys.

```sh
shred -u /root/ssh-keys-old/ssh_host_rsa_key /root/ssh-keys-old/ssh_host_ecdsa_key /root/ssh-keys-old/id_rsa
rm /root/ssh-keys-old/ssh_host_rsa_key.pub /root/ssh-keys-old/ssh_host_ecdsa_key.pub /root/ssh-keys-old/id_rsa.pub
rmdir /root/ssh-keys-old
```

The old Ed25519 host-key files remain on disk but are not served.

## 10. Verify completion and retain recovery material

For standalone storage, follow the
[LUKS](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-LUKS.md#5-verify-data-and-unlock-after-reboot)
or
[ZFS](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md#5-verify-data-and-unlock-after-reboot)
test-file and reboot checks with the converted storage names. Repeat
[Foundation verification](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#6-reboot-and-verify).
Require an active packaged unlock unit, encrypted mount, active storage and guest startup. Verify
AES-CBC-ESSIV-SHA256 for LUKS data and keyslots with PBKDF2, or the new encryption root for every
ZFS volume.

For Ceph, run the final [Ceph verification checks](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#5-require-secure-connections-and-verify)
on every node after re-keying. Require all intended daemons, quorum, clean PGs and `HEALTH_OK`.
Complete a serial reboot check using
[Cluster maintenance](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#5-maintain-and-restart-the-cluster),
including applicable OSD and monitor stop checks. Verify again before proceeding to another
node. After a reboot, wait for any configured CephFS storage to report `active` in
`pvesm status --storage <cephfs-storage>` and for its kernel mount to report `ms_mode=secure`
in `findmnt -t ceph -o TARGET,OPTIONS` before checking the files there. Ceph can reach
`HEALTH_OK` before the Proxmox mount is ready.

For Ceph, [restrict installer storage](#restrict-installer-storage) and complete
[Backup destination checks](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md#2-protect-the-destination-and-temporary-files).
Repeat Foundation verification on every Ceph node.

Require **0 FAIL** and resolve warnings under section 4. Confirm only encrypted destinations accept
guest disks and backups. Compare volumes and guest data with pre-conversion records, test fresh
web/API and SSH logins, and
[back up and restore](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md#4-test-backup-and-restore) using the
retained keys. For later updates, see
[Node Configuration and Recovery](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md).

After all acceptance checks pass, restore every HA resource recorded in section 1. On one
Ceph node, run once per `<sid>`, using its original state for `<recorded-state>`:

```sh
ha-manager set <sid> --state <recorded-state>
ha-manager status
```

Read `ha-manager config` again; require each recorded state restored and its service listed
in the status output.

The PVE CA, node TLS certificate and management-plane keys, including ticket signing, can
predate conversion.
LUKS header UUID, ZFS pool GUID and Ceph cluster identity persist. Freed blocks on formerly
unencrypted storage can retain plaintext until media erasure. Boot key files stay on the
unencrypted root filesystem. Protect off-node recovery copies and external backup destinations.

### Restrict installer storage

After guest moves, check every node where installer `local-lvm` is configured.

```sh
pvesm list local-lvm
```

Require an empty volume list on every applicable node before disabling it. Change the storage
configuration once per cluster.

```sh
pvesm set local-lvm --disable 1
```

If installer `local` is configured, remove `backup`, `images` and `rootdir` from its existing
content list. Set `<local-content-without-backup>` to the rest of that list.

```sh
pvesh get /storage/local
pvesm set local --content <local-content-without-backup>
pvesh get /storage/local
```

Confirm the remaining content types, then resume your conversion path.
