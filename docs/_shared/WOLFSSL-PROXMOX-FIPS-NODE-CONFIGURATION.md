# wolfSSL FIPS for Proxmox VE — Node Maintenance and Recovery

Use this guide after [Installation](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md)
and the selected storage guide for routine maintenance. Sections 5 and 6 apply to unused
standalone nodes immediately after Installation, before guest, storage or cluster configuration.
Commands run as root on the Proxmox node unless labeled otherwise. Keep console access
available during updates and recovery.

An active experimental encrypted-ZFS-root node uses the separate
[root maintenance and recovery procedure](../_foundation/WOLFSSL-PROXMOX-FIPS-ENCRYPTED-ZFS-ROOT.md#11-maintain-an-accepted-encrypted-root-node).
Require a healthy mirror and both ESPs, and explicitly update its root cohort
after APT, including common-config-only upgrades. The manual kernel-pin and
unused-Foundation stock-return procedures below do not apply to active encrypted
root; do not remove its protected integration package or disable root policy.

## Maintain a qualified release

If `/var/lib/wolfssl/offline/pending.json` exists,
[recover the pending transaction](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation)
before running APT commands.

These steps cover qualified PVE 9.3.1 nodes installed on ext4/LVM with the ZFS or Ceph
profile, including nodes converted through qualified adoption. Check the effective APT
view and refresh it using the CLI or **Node > Updates > Refresh** in Proxmox. Require the
refresh task to finish successfully.

```sh
apt-get update
apt-get indextargets --format '$(URI)'
apt-cache policy pve-manager
apt-get --simulate dist-upgrade
```

The index URLs must point to the selected release's HTTPS repository or its imported
local `file:` repository. The Proxmox repository panel can still list earlier source files
on disk. Keep the managed sources and preferences intact. Review the simulated transaction
before using `apt-get dist-upgrade` or starting a Proxmox upgrade. Stop on unexpected
package changes or removals. A fully applied release can have no pending package actions.

If preflight reports that local APT configuration overrides a managed setting, review the
named setting in `/etc/apt/apt.conf` and `/etc/apt/apt.conf.d/`. Resolve the local override
while preserving the signed sources, preferences, transaction guard and expiry checks.
Repeat preflight. Contact wolfSSL if the setting is required by another package or your site.

The active release provides a fixed package selection. Follow wolfSSL release notices for
security updates, including updated Debian and Proxmox dependencies. Apply a signed
successor to advance to new selected package versions. If preflight admitted an extra
package outside the signed selection, it remains installed and outside managed updates and
qualification. Track its advisories separately. If it requires maintenance, arrange a
supported plan with wolfSSL before changing packages or dependencies on the node.

### Prepare a qualified update

If `/var/lib/wolfssl/offline/pending.json` exists,
[recover the pending transaction first](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation).
Find the effective preferences file and record the running kernel. The active `release.json`
is in the same `repo` directory as that preferences file. Read its `release_id`, `channel`,
`profile`, `expected_kernel` and `valid_until`.

```sh
apt-config shell preferences Dir::Etc::Preferences/f
uname -r
dpkg --audit
```

Boot the active release's expected kernel and require an empty dpkg audit.
Retain the original staged release directory and active APT settings. Record the existing
storage and guest configuration. Confirm successful off-node backup and restore, retain access
to storage keys, and keep the previous trusted kernel and matching modules.

Check available space with `df -h /var/tmp /var/lib /boot`. Allow for the downloaded archive,
its extraction, the imported release, package downloads and the new kernel and initramfs.
On each Ceph monitor, check `df -h /var/lib/ceph` and
`ceph config get mon mon_data_avail_warn`. After removing the installer extraction and
before apply, allow about 4 GiB for the v2.2.1 package changes and leave free space above the
monitor warning threshold. Require `HEALTH_OK` after all imports and before disrupting
any node.

If the Ceph monitor and package store share the host root and need more space, use
`findmnt -no SOURCE,FSTYPE /`, `vgs` and `lvs` to confirm the ext4 root logical volume and
the available space in its volume group. With a verified boot-disk backup and enough free
extents, extend the root and filesystem together. The following example adds 4 GiB to the
default root LV. Use the root LV and capacity required on your node.

```sh
lvextend --resizefs --size +4G /dev/pve/root
df -h / /var/lib/ceph
ceph health
```

If the root volume group lacks the required free extents, provision more root capacity
before you start the package update.

To reclaim space between releases, keep verified off-node copies and retire only inactive
staged releases older than the previous release. Use the active APT selector above to
identify the active directory. Keep that directory, the previous release directory and any
directory required by recovery. You can also retire a preflight-only import when it has
never been active and no planned operation uses it. Wait until package writers have
finished. If a pending transaction exists, leave all staged directories in place and
recover the transaction first.

| Installed release | Update to v2.2.1 |
| --- | --- |
| v2.2.0 | Apply v2.2.1 directly, including when v2.2.0's active metadata has expired. |
| v2.1.0, v2.1.1 or v2.1.2 | Apply [v2.2.0](https://github.com/wolfSSL/wolfssl-proxmox-fips/releases/tag/v2.2.0) while its signed metadata is valid. Boot and verify v2.2.0 before applying v2.2.1. |
| Another release, or a required intermediate release has expired | Contact wolfSSL for a supported transition. |

Keep the channel and storage profile. Use the verified notice for each target release and
require its installer preflight to succeed for the actual installed package state. If the
active metadata expires with a clean package state, ordinary APT and Proxmox refreshes
reject it. Import and apply a current release that admits the installed predecessor. Keep
the node clock accurate and leave signature and date checks enabled.

### Quiesce locally managed guests

Finish active backup and replication jobs and pause scheduled jobs for the maintenance
window. Migrate locally managed guests that must remain available to an eligible node and
verify application access there. These steps also apply to HA resources set to `ignored`.
For each locally managed guest that will remain on the node, record its **Start at boot**
setting, disable automatic startup and shut it down. Keep the recorded settings until the
kernel and storage checks pass.

### Apply a qualified update

Run the installer preflight before disrupting guests for the package transaction. On Ceph,
preflight every node before starting the first package update. For a rolling Ceph update,
complete [rolling maintenance preparation](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#prepare-a-ceph-node-for-maintenance)
before applying packages or rebooting. Keep the OSDs, pool and storage configuration in place.
On other nodes, [quiesce locally managed guests](#quiesce-locally-managed-guests).

For ZFS, [check the existing encrypted mounts](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md#check-existing-encrypted-mounts-before-a-package-update)
before the reboot.

Follow the [HTTPS apply procedure](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md#apply-the-release)
or the [offline apply procedure](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#apply-the-release)
to install the successor.

### Verify storage after a qualified update

After reboot, confirm the expected kernel, node verification and the effective APT source
for the successor. Keep existing storage IDs, mounts and guest configuration. On a node
converted through adoption, use the same storage and guest acceptance checks as at cutover.

- **ZFS.** Confirm the pool is online and the encrypted root's key is `available`. Check the
  unlock service and the mount source for each required filesystem. Use `pvesm path` to
  confirm that affected guest volumes resolve to their original storage IDs on the encrypted
  datasets. If unlock or mount verification fails, keep the guests stopped and follow
  [ZFS mount recovery](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md#verify-reboot-and-data-access).
- **Ceph.** Compare the FSID, OSD IDs and UUIDs, and storage configuration to the recorded
  baseline. Require Corosync and Ceph quorum, the expected OSDs up/in, `HEALTH_OK`, all PGs
  `active+clean`, and active RBD storage. Require `wolfssl-fips-pve-verify --ceph-cluster`
  to succeed before proceeding to the next node.

After the kernel and storage checks pass, restore the recorded **Start at boot** settings
and start the locally managed guests that are meant to be running. For HA-managed
guests, follow [Restore HA operation](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#restore-ha-operation).
Check that a guest can read known application data and persist a new write on the intended
storage. Run the APT or Proxmox refresh against the successor. Resume paused jobs when
the maintenance window is complete.

## 1. Update the installed packages

This section applies to the earlier APT procedure. For a qualified release, follow
[Maintain a qualified release](#maintain-a-qualified-release).

Plan a maintenance window and confirm that backups and encryption keys are available.
On a cluster, follow the [Cluster guide](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md)
and update one node at a time, preserving quorum and storage availability.

Refresh the preferences before the general upgrade. APT reads them when each command starts;
installing new preferences in the same transaction as the other packages is too late.

```sh
apt update
apt install wolfssl-fips-pve-apt
```

On nodes using the encrypted wolfZFS guest-storage profile, replace the install command above with:

```sh
apt install wolfssl-fips-pve-apt wolfssl-fips-pve-apt-zfs
```

The Ready Ceph evaluation with an unencrypted ZFS boot mirror uses only the general
preference package. Do not add the wolfZFS preference merely because the root is on ZFS.

Then review and apply the upgrade:

```sh
apt full-upgrade --allow-downgrades
```

`--allow-downgrades` permits compatible wolfSSL rebuilds whose versions sort below the
upstream versions. Use this command instead of `apt upgrade`. Do not accept unexpected
removal of the integration or storage packages. In particular, refreshing both ZFS
preferences first keeps the userspace tools and kernel modules on the same OpenZFS release.

**Important:** Upstream security fixes for pinned components become available on these nodes
only after wolfSSL publishes compatible rebuilds. A newly installed stock Proxmox kernel
does not replace the wolfSSL kernel pinned for boot. Review held packages and verifier
warnings, and contact wolfSSL when a required security update is awaiting a rebuild; do not
remove the preferences to bypass the dependency constraints.

```sh
apt list --upgradable
```

Keep `wolfssl-fips-pve-nfs` installed on NFS clients. Quiesce guests, backup jobs
and other export I/O before credential or service changes; reboot to establish fresh contexts.

Package installation does not replace every running process. Evacuate or shut down guests
using the cluster's normal maintenance procedure, then reboot:

```sh
reboot
```

## 2. Verify activation

After reboot, wait for `pve-guests` to finish starting the configured guests:

```sh
uname -r
systemctl is-active pve-guests
wolfssl-fips-pve-verify --login
```

The kernel must be the intended `+wolfcrng` release and `pve-guests` must be `active`.
The verifier prompts for the root password to check management login. Resolve every `FAIL`
and assess each warning before returning the node to service. Open a fresh SSH connection
with the ECDSA or RSA key configured during Installation.

Repeat the storage guide's readiness, placement and data checks, including NFS
[client and mount checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS.md#3-verify-access-on-every-assigned-node).
On a cluster, confirm `pvecm status` reports `Quorate: Yes`; on Ceph, also require the health
and OSD conditions in its deployment guide before advancing to another node. A verifier pass does
not prove that every backup destination, restored guest or application is correctly configured.

For the Ready ZFS boot-mirror evaluation, repeat Foundation's
[root, module and ESP checks](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#6-reboot-and-verify)
after updates and reboot. Require the intended kernel on both configured ESPs and the
matching stock ZFS module before returning the node to service.

The packaged wrappers cover QEMU, PBS restore and backup clients. They survive ordinary
package updates through dpkg diversions; do not recreate the old manual wrappers or package
holds. If a VM was started while wrappers were disabled during recovery, shut it down fully
and start it again. A reboot inside the guest does not replace its QEMU process.

## 3. Retain a working kernel

Keep the previous wolfSSL kernel as a boot fallback. The preference package retains its
matching wolfCrypt module and, on encrypted ZFS nodes, its wolfZFS modules for as long as
Proxmox retains that kernel. Review `apt autoremove` proposals as a set: kernel and matching
modules must be removed together. Do not remove the running kernel or the last working
fallback.

For a ZFS root, retained boot kernels must also be able to import the root pool. Preserve
that compatibility when selecting ZFS versions or enabling pool features. Follow
[Proxmox boot management](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#sysboot_proxmox_boot_tool)
for synchronized ESPs, and the
[bootable-disk replacement procedure](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#sysadmin_zfs_change_failed_dev)
when replacing a failed mirror member. Pool resilvering and a bootable replacement ESP
are separate recovery requirements.

To boot an installed previous wolfSSL kernel once, replace `<kernel-version>` with its full
version from the installed package list:

```sh
dpkg -l 'proxmox-kernel-*+wolfcrng*'
proxmox-boot-tool kernel pin <kernel-version> --next-boot
reboot
```

The verifier reports the temporary kernel selection. The following reboot returns to the
normal pinned kernel. Use this for diagnosis; a previous release may lack newer security fixes.
For general boot and retention administration, see
[Proxmox boot management](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#sysboot).

## 4. Recover administrative access

### 4.1 SSH key rejection

An Ed25519 key cannot authenticate under the packaged SSH policy. At the node console,
authorize an ECDSA or RSA public key as described in
[Installation, section 2](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#2-prepare-ssh-access).
Test a fresh connection with that key before closing the console. If the server configuration
was changed, validate it before restarting SSH:

```sh
sshd -t && systemctl restart ssh
```

### 4.2 Provider cannot load

A missing or damaged provider module can disable SSH, management login, corosync and storage
access. If `/etc/wolfprovider/openssl.cnf` is missing or empty, these services start on
OpenSSL's default provider, outside wolfCrypt and without error; `wolfssl-fips-pve-verify`
fails. Diagnose at the console before restarting services:

```sh
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf openssl list -providers
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf openssl dgst -sha256 /dev/null
echo $?
```

The listing must show `name: wolfSSL Provider FIPS` with `status: active`, and the digest must
be `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` with exit status `0`.
An empty listing means the module is missing or cannot load, despite exit status `0`.
OpenSSL's default provider in the listing means the configuration file is missing or empty;
the digest still succeeds, so rely on the listing. Keep the `OPENSSL_CONF` prefix:
without it, `openssl` uses OpenSSL's default provider and prints the digest even when
wolfProvider is missing.

If the configuration file is missing or empty, restore it from the package. Move an empty or
edited file aside first so dpkg treats it as missing, then reboot to activate wolfProvider
in every service that started without it:

```sh
[ -e /etc/wolfprovider/openssl.cnf ] && mv /etc/wolfprovider/openssl.cnf /root/openssl.cnf.old
apt install --reinstall -o Dpkg::Options::=--force-confmiss wolfprovider-fips
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf openssl list -providers
```

If `libwolfprov.so` was moved, restore it. If deleted, reinstall the provider on the affected
node. APT does not use wolfProvider and works even when the provider cannot load:

```sh
apt install --reinstall wolfprovider-fips
test -s /etc/wolfprovider/openssl.cnf
```

If the configuration check fails, or the provider still fails to load, stop and obtain
wolfSSL support for package recovery. To regain access meanwhile, mask the SSH, management
interface and corosync drop-ins. These services then use OpenSSL's default provider,
outside wolfCrypt and without error:

```sh
for u in ssh pveproxy corosync; do
  mkdir -p /etc/systemd/system/$u.service.d
  ln -sf /dev/null /etc/systemd/system/$u.service.d/50-wolfssl-fips.conf
done
systemctl daemon-reload
systemctl restart ssh pveproxy
```

Leave corosync running; if it failed to start, `systemctl restart corosync` starts it on the
default provider. Once the provider loads again, remove the three masks before the reboot below:

```sh
rm /etc/systemd/system/{ssh,pveproxy,corosync}.service.d/50-wolfssl-fips.conf
systemctl daemon-reload
```

Removing service drop-ins alone does not restore native package versions. Repair the
installed integration as below; returning a configured node to stock requires
reinstallation. Unused Foundation nodes may use section 6 within its limits.

Once the configuration file exists and the digest check succeeds again, APT can repair the
shared packages. Reinstall provider, library and config in the same transaction; the APT
hook requires config to be installed or included in that transaction:

```sh
apt install --reinstall --allow-downgrades wolfprovider-fips libwolfssl-fips wolfssl-fips-pve-config
test -s /etc/wolfprovider/openssl.cnf
```

Stop if the transaction or configuration check fails. Verify both provider content and a
cryptographic operation:

```sh
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf openssl list -providers
OPENSSL_CONF=/etc/wolfprovider/openssl.cnf openssl dgst -sha256 /dev/null
echo $?
sshd -t
```

Require `name: wolfSSL Provider FIPS`, `status: active`, the digest above, exit status `0`,
and no SSH configuration error. Shut down guests from inside their operating systems if
Proxmox cannot control them, then reboot the node and complete section 2. Confirm encrypted
storage has unlocked before restarting affected guests. Recover cluster nodes serially,
checking quorum before continuing to another node.

This procedure repairs the installed wolfSSL configuration. Returning permanently to stock
Proxmox on a configured node requires reinstallation. Only an unused standalone Foundation
node within [section 6's limits](#6-return-an-unused-foundation-node-to-stock) can use the
coordinated package-removal procedure.

### 4.3 Resume guests after an unlock failure

A failed storage-unlock dependency blocks automatic startup of all guests on the node,
including guests on other storage. Identify the failure:

```sh
systemctl --failed
journalctl -b -u 'wolfzfs-unlock@*' -u 'wolfssl-fips-luks@*'
```

Restore the missing key or correct the mount failure using the selected storage guide,
start its unlock service, and confirm the intended encrypted backing mount. Then start
guests configured for boot:

```sh
pvesh create /nodes/$(hostname)/startall
```

Wait for that task to complete; start any other required guests individually with `qm start`
or `pct start`. Do not use `systemctl start pve-guests`: the unit only permits dependency
activation. It remains inactive until the next boot, so section 2's wait for `active` does
not apply to this recovery session. Run the verifier once guest startup finishes; its
warning about inactive `pve-guests` is expected until the next successful boot.

**Important:** An inactive `pve-guests` will not stop guests during the next shutdown.
Before the next reboot, explicitly stop them and wait for the task to complete:

```sh
pvesh create /nodes/$(hostname)/stopall
qm list
pct list
```

Confirm the guests are stopped before rebooting. After a successful boot, repeat section 2
and the storage guide's unlock checks.

### 4.4 Recover a ZFS boot mirror

For the Ready Ceph evaluation with an unencrypted ZFS root, follow Proxmox's
[bootable-disk replacement procedure](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#sysadmin_zfs_change_failed_dev)
to restore the mirror and its bootloader. Confirm the device identities before replacement.
Rebuild or synchronize the replacement ESP as required, and verify both ESPs with
`proxmox-boot-tool status`. Resilvering the pool does not make an ESP bootable.

After a missing member returns or a replacement resilvers, inspect the pool:

```sh
zpool status -P rpool
```

Require the intended members ONLINE, a completed resilver without scan errors and no known
data errors. Verify guest data and Ceph health using the Ceph and Backup guides. In a planned
redundancy test with current backups, confirm each boot disk can boot independently, and
that the recovered member alone can read test data written while it was absent.

Stock Proxmox/OpenZFS can report import-time checksum faults on a returning mirror member
before its missing-write history is loaded. This behavior was also reproduced without the
wolfSSL stack: the current member supplied valid data and the recovered member retained
the writes it had missed. A nonzero returning-member checksum counter alone therefore
does not establish recovery failure. Assess it together with resilver and data-readback
results against that stock behavior.
Retain the status, counters and event evidence. Do not clear counters as a recovery check,
and investigate failures or checksum reports not explained by that stock behavior.

## 5. Change a Ready Foundation node to licensed v5

Use this procedure on an unused standalone node installed from the earlier FIPS Ready
`pve9` APT source. For a node enrolled in a qualified release, contact wolfSSL for a
procedure for that release. Complete the change before creating storage, configuring
guests or forming or joining a cluster. Obtain licensed
repository access and the applicable module documentation from wolfSSL first. Keep console
access and the ECDSA or RSA SSH key tested during Installation.

This procedure does not qualify conversion of existing encrypted storage, backup keys or
application data. In particular, Ready's NSS/wolfPKCS11 databases are not converted by the
package upgrade. A node with such data requires a separately reviewed migration before the
libraries are replaced.

Run `wolfssl-fips-pve-verify --login` before changing the source. Require the kernel, provider,
SSH and management-login checks to pass. Only the expected findings described in
[Installation, section 6](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#6-reboot-and-verify)
for unconfigured storage or Ceph may remain at this stage.

Replace the contents of `/etc/apt/sources.list.d/wolfssl-fips-pve.sources` with the licensed
source below. Preserve `Components: main ceph-tentacle` on a Ceph-prepared node; use `main`
for the other profiles. Keep the existing Debian and Proxmox sources enabled.

```text
Types: deb
URIs: https://packages.wolfssl.com/fips-v5/debian
Suites: pve9
Components: main
Signed-By: /usr/share/keyrings/wolfssl-fips-eval-archive-keyring.gpg FA9AC3974B0099D415C7367319D1F0DB1F304C7B
```

Replace the Ready source rather than adding a second wolfSSL source. Both channels use the
archive key verified during Installation. Do not bypass signature errors. Refresh the indexes
and preferences in a separate transaction:

```sh
apt update
apt install wolfssl-fips-pve-apt
apt update
apt-cache policy wolfssl-fips-pve-libs
```

If the ZFS profile was installed, include `wolfssl-fips-pve-apt-zfs` in the preference-package
install command, as in section 1. Require the library-metapackage candidate to come from the
licensed v5 source at version `1.0.3-1+fipsv5.1` or later. Stop if that candidate is unavailable.
The fixed metapackage selects native Debian libgcrypt and NSS, replacing Ready's library
substitutes without pinning the native libraries to an exact security-update version. Native
libgcrypt and NSS are outside wolfCrypt's validated boundary.

Keep the integration and selected storage metapackages installed. Reinstalling an unchanged
storage metapackage does not upgrade its already-satisfied dependencies. Review and apply a
full upgrade instead:

```sh
apt full-upgrade --allow-downgrades
```

For the standard Foundation installation, removal of the two Ready-only packages
`libgcrypt20-1.11.0-wolfssl` and `libwolfpkcs11` is expected. Proxmox, QEMU, corosync and the
selected storage metapackage must remain installed. Stop if APT proposes removing them or
the wolfSSL integration. Do not bypass a package-removal guard. The Debian, Proxmox and
licensed wolfSSL repositories must remain available throughout the transaction.

After the upgrade succeeds, reboot and verify the running implementation:

```sh
reboot
```

After reconnecting:

```sh
uname -r
cat /proc/sys/crypto/fips_enabled
dpkg-query -W libwolfssl-fips wolfprovider-fips wolfssl-fips-pve-libs
dmesg | grep -F 'wolfCrypt-fips v5.2.4 startup self-test succeeded'
systemctl is-active pve-guests
wolfssl-fips-pve-verify --login
```

Require a kernel containing `+wolfcrng` and ending in `v5-pve`, `fips_enabled` equal to `1`,
and `+fipsv5` in all three package versions. Require the v5 startup self-test success message,
active guest-startup service, and passing kernel, provider, SSH and management-login checks.
Test a fresh SSH connection with the prepared key. The same pre-storage verifier findings
may remain until the selected storage and cluster guides are completed; resolve them before
putting the node into service. The Ready kernel remains available as a fallback.

## 6. Return an unused Foundation node to stock

This procedure applies to an unused standalone Foundation node installed from the earlier
`pve9` APT source on amd64, with GRUB and no ESPs managed by `proxmox-boot-tool`. For a node
enrolled in a qualified release, contact wolfSSL for a procedure for that release. It excludes
nodes with `wolfssl-fips-pve-nfs`
installed. The node must have no guests, cluster membership,
configured Ceph or ZFS storage, LUKS devices or encrypted mappings, unlock instances, or custom
NSS/wolfPKCS11 databases. Installer-created unencrypted root and local storage may remain.
An installed stock Proxmox kernel with its image and initrd must be available.

Configured nodes return to stock by reinstallation. Do not delete storage, guest definitions,
keys or databases to make this helper accept a node. Modified package configuration, custom
provider scopes, APT preferences, package holds or kernel pins can also cause refusal and
require review. The helper checks common NSS locations but cannot discover arbitrary
application database paths; confirm that no custom data exists before proceeding.

Keep console access throughout both reboots. Keep the ordinary Debian and Proxmox sources
enabled and authenticated. Refresh APT and install the removal helper from the selected wolfSSL
source. Use the first command block on a node without the ZFS preference package:

```sh
apt update
apt install wolfssl-fips-pve-apt
dpkg-query -W wolfssl-fips-pve-apt
```

If the node has the ZFS preference package, refresh APT and install both preference packages
in one transaction. Verify that their versions match:

```sh
apt update
apt install wolfssl-fips-pve-apt wolfssl-fips-pve-apt-zfs
dpkg-query -W wolfssl-fips-pve-apt wolfssl-fips-pve-apt-zfs
```

Require version `1.0.20-1` or later on nodes with a dated wolfCRNG kernel or the stock
Proxmox Secure Boot preference. Other supported nodes require version `1.0.19-1` or later.
Review the coordinated native replacement and removal plan:

```sh
wolfssl-fips-pve-remove --plan
```

The plan must retain all native Proxmox packages and replace the wolfSSL rebuilds with
authenticated Debian or Proxmox packages. A refusal must be resolved before proceeding;
do not substitute a broad `apt remove` or `apt purge`. The plan is a simulation, so the helper
checks the actual transaction again before package changes.

Prepare a one-time boot of the verified stock kernel with FIPS disabled:

```sh
wolfssl-fips-pve-remove --prepare-boot
```

Only after preparation succeeds, reboot:

```sh
reboot
```

After the console reboot, confirm the selected native kernel and disabled FIPS state:

```sh
uname -r
if [ -e /proc/sys/crypto/fips_enabled ]; then
    cat /proc/sys/crypto/fips_enabled
else
    echo 'fips_enabled is unavailable; require helper validation of the native kernel.'
fi
```

The kernel must match the stock version reported by the helper and contain no `+wolfcrng`;
`fips_enabled` must be `0` when present. Some native Proxmox kernels do not expose that file.
Accept its absence only when the helper validates the running native kernel's installed image
and configuration and confirms that FIPS is disabled. An absent file alone is insufficient;
a present invalid value is refused. This boot still has the integration's userspace packages
installed. Review a new plan and apply it only after these checks succeed:

```sh
wolfssl-fips-pve-remove --plan
wolfssl-fips-pve-remove --apply
```

Read the displayed plan and confirm interactively. The helper restores native packages in
the same transaction that purges the enumerated integration packages and non-running FIPS
kernels and modules. It preserves Proxmox packages, keys and data. It retains the Foundation
source as `/etc/apt/sources.list.d/wolfssl-fips-pve.sources.disabled` and keeps root-only
transaction records under `/var/lib/wolfssl-fips-pve-remove/`. It also removes its temporary
boot override and restores normal stock-kernel selection.

If the helper reports an APT error or incomplete postcondition, stop and retain its error and
transaction record for support. A failed package transaction is not an automatic rollback.
After successful completion, reboot again:

```sh
reboot
```

After reconnecting, check native packages and services:

```sh
uname -r
if [ -e /proc/sys/crypto/fips_enabled ]; then
    cat /proc/sys/crypto/fips_enabled
else
    echo 'fips_enabled is unavailable; require helper validation of the native kernel.'
fi
cat /proc/cmdline
dpkg-query -W proxmox-ve proxmox-default-kernel pve-manager qemu-server
dpkg-query -W apt openssl libssl3t64 libgcrypt20 libnss3
dpkg --audit
openssl list -providers
systemctl is-active ssh pveproxy pvedaemon pve-cluster pve-guests
apt update
apt -s full-upgrade
```

Require the same stock kernel validated before apply, without `+wolfcrng`. Where present,
`fips_enabled` must be `0`; where absent, require the already validated native image and
configuration. The last `fips=` argument on the kernel command line must be `0`, or no such
argument may be present. Require installed Proxmox metapackages and management components, no
audit findings, the active OpenSSL default provider, and active services. The listed APT and
cryptographic-library versions must contain no `wolf` build suffix. The stock update plan
must not remove Proxmox packages or reintroduce wolfSSL packages. Test a fresh SSH connection
and a new Proxmox web-management login. Keep the disabled source and transaction record
until these checks pass.
