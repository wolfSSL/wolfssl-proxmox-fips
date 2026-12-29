# Install and maintain Proxmox VE offline

Use an approved offline bundle on an amd64 Proxmox VE 9.3.1 node with an ext4 host root
on LVM. Fresh installations start with `proxmox-ve_9.3-1.iso`. For an installed wolfSSL
node, use a bundle that lists its installed inventory as a supported starting state.
Choose the release for your wolfSSL channel and storage profile. The ZFS profile uses
encrypted local guest storage. The Ceph profile uses encrypted OSDs and replicated RBD
storage on a three-node Tentacle cluster. If the release notice lists your existing
storage configuration, follow [ZFS adoption](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md)
or [Ceph adoption](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-CEPH-ADOPTION.md).

FIPS Ready is for evaluation. For licensed FIPS v5, confirm the applicable module versions,
approved services and operating environment with wolfSSL. Obtain licensed artifacts through
the authorized delivery channel.

## Acquire and verify the bundle

For a node enrolled in a qualified release, complete the [update preparation](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#prepare-a-qualified-update).
On a connected workstation,
[verify the release notice](WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md#verify-the-release-notice)
and download the bundle for your channel and profile. Allow time for transfer approval,
import and apply before the signed UTC expiry. Transfer the bundle with its approved
SHA-256, signer fingerprint and Secure Boot certificate SHA-256. Keep a verified copy off-node.
Allow space on the node for the archive, temporary extraction, durable imported release
and APT cache while retaining the previous release.

Run the following commands as root on the disconnected PVE node. Use `<bundle.tar>` for the
transferred archive, `<approved-sha256>` for the digest from the release notice and
`<approved-fingerprint>` for the signer confirmed above. Extract each release into a new
directory, including when applying an update.

```sh
printf '%s  %s\n' '<approved-sha256>' '<bundle.tar>' | sha256sum -c - || exit 1
transfer_dir=$(mktemp -d /var/tmp/wolfssl-bundle.XXXXXXXX) || exit 1
tar -xf '<bundle.tar>' -C "$transfer_dir" || exit 1
python3 "$transfer_dir/tools/offline.py" import "$transfer_dir" \
    --signer '<approved-fingerprint>'
```

Import checks the signed manifest, APT metadata and policy. Use the printed directory
as `<release-directory>`. Remove the temporary extraction after verifying import and
retaining the off-node copy.

## Review the release metadata

Read `<release-directory>/repo/release.json` for the channel, storage profile, release ID,
expected boot kernel, starting states, input cutoff, advisory list and expiry.

Use a node clock set from your site's trusted time source. Acquire a current replacement
bundle if its signed expiry has passed. For archive key rotation, confirm the new fingerprint
and the precise release digest through wolfSSL before importing. Repeat this check if the
kernel signing certificate changes. Maintain your site's record of withdrawn keys and releases
on both sides of the air gap.

## Prepare SSH access

Installing OpenSSH restarts the service during apply. The packaged SSH configuration
rejects Ed25519 user keys. If you use SSH, authorize an ECDSA or RSA key for each
administrative account and test a new connection before applying the release. Run the
[Foundation SSH procedure](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#2-prepare-ssh-access)
from a management host that can reach the node inside the disconnected network. Keep
console access through the reboot after apply and until the new SSH login succeeds.

## Prepare Secure Boot

If Secure Boot is enabled, use the signed Proxmox shim and GRUB path. Use
`<approved-certificate-sha256>` for the DER file digest listed for your profile in the
verified release notice. If the notice omits the digest, confirm it through the wolfSSL
release channel. Require the digest check to succeed before checking enrollment.

```sh
printf '%s  %s\n' '<approved-certificate-sha256>' '<release-directory>/repo/kernel-signing.der' | sha256sum -c - || exit 1
mokutil --test-key '<release-directory>/repo/kernel-signing.der'
```

If the certificate is absent, print the fingerprint shown by the enrollment menu and
queue the certificate. Use a one-time enrollment password.

```sh
openssl x509 -inform DER -in '<release-directory>/repo/kernel-signing.der' -noout -fingerprint -sha1
mokutil --timeout -1
mokutil --import '<release-directory>/repo/kernel-signing.der'
```

On an existing qualified Ceph cluster, enroll one node at a time and
[prepare each node for rolling maintenance](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#prepare-a-ceph-node-for-maintenance)
before its enrollment reboot. For Ceph conversion, use the
[adoption reboot checks](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-CEPH-ADOPTION.md#check-quorum-redundancy-and-the-packages).
Reboot before applying packages. At the console, choose **Enroll MOK** in
**Perform MOK management**. View the certificate and compare its fingerprint with the
one you printed. Select **Continue** and **Yes**, enter the enrollment password, then
select **Reboot**. Boot the kernel in use before enrollment. Run `mokutil --test-key` again
with the bundled certificate path. Require `is already enrolled` or `is already in db`.
For an existing qualified Ceph cluster,
[verify Ceph and restore HA](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#verify-ceph-and-restore-ha),
then [restore guest operation](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#restore-guest-operation)
before moving to another node.

## Run preflight

Before taking guests offline for the package transaction or changing storage, check the
starting state, boot trust and simulated package transaction. Preflight leaves installed
packages and the active release in place.

**Warning.** Schedule an uninterrupted maintenance window for package installation and
updates. Pause scheduled package jobs and finish all other APT and dpkg work before apply.
An interruption can leave package changes pending and block further APT writes. Signed
resume may be unable to finish the operation. If it refuses, save the diagnostic, leave the
package state, journal and logs intact, and contact wolfSSL support.

```sh
python3 '<release-directory>/repo/tools/offline.py' preflight '<release-directory>/repo' \
    --signer '<approved-fingerprint>'
```

Proceed when preflight succeeds. If it refuses an installed package version, hold or
dependency change, resolve the reported condition or contact wolfSSL with the diagnostic.
If preflight reports a local APT override, follow the [APT configuration checks](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release).
Repeat preflight after any package state change.

## Apply the release

Use the node console for apply and reboot. Keep other package jobs paused through apply.
When updating an already qualified node, [prepare the node for apply](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#prepare-the-node-for-apply).

```sh
python3 '<release-directory>/repo/tools/offline.py' apply '<release-directory>/repo' \
    --signer '<approved-fingerprint>'
```

Continue with the checks and reboot after apply or recovery succeeds. The tool validates
the starting package inventory and selects the signed package repository
and preferences. The bundle includes the packages needed for supported starting states.
APT uses the local release without network access after the transfer media is removed.
Keep the release directory on the node and keep a verified copy off-node.

Use the offline bundle tool to select releases. The Proxmox repository panel displays files
from the standard APT directories. Check the sources used for actual package operations with
`apt-get indextargets --format '$(URI)'`. The active entries are local files from the
selected release directory. The release supplies the effective preferences. Previously
configured sources and package pins remain on disk outside the effective APT configuration.

Use [ordinary APT and Proxmox maintenance](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release)
after activating the release.

For a rolling Ceph update, [repeat the stop checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#check-that-the-node-can-stop)
immediately before reboot. Reboot and compare `uname -r` with `expected_kernel` in the
release metadata. Check Secure Boot
with `mokutil --sb-state` when enabled and kernel FIPS mode with
`cat /proc/sys/crypto/fips_enabled`. Check the kernel, provider, SSH and management services
as described in [Foundation verification](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#verify-the-running-node).

If you use SSH, open a new connection with the management key you tested before apply.
If the client reports a changed or unknown host key, read the ECDSA or RSA fingerprint
at the node console.

```sh
ssh-keygen -lf /etc/ssh/ssh_host_ecdsa_key.pub
ssh-keygen -lf /etc/ssh/ssh_host_rsa_key.pub
```

If the client refuses the connection because of a changed host key, run `ssh-keygen -R '<node>'`
on the management host using the entry shown by the client, then reconnect. Accept the offered
host key only if its fingerprint matches the console output for that key type.

After a qualified update, [verify storage and guests](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#verify-storage-after-a-qualified-update)
before updating another node.

On a new node, follow [ZFS Deployment](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md)
for encrypted guest storage. For Ceph, read [Cluster planning](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#1-plan-the-cluster),
form the new all-wolfSSL Proxmox cluster and use the encrypted OSD and RBD portions of
[Ceph Deployment](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds).
The offline bundle supplies the Tentacle packages. Run the profile's storage checks and repeat
`wolfssl-fips-pve-verify` before placing guests on the node.

Restrict installer-created storage to the content permitted by the profile. Disable
unused unencrypted guest disk and backup destinations before running the node verifier.
Configure and check backup destinations with the [Backup guide](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md).

## Update a node

Start at [Acquire and verify the bundle](#acquire-and-verify-the-bundle) and follow the
procedure through post-reboot verification.

## Recover a failed maintenance operation

Keep a verified copy of the active and previous bundles, node configuration, storage keys
and guest backups off-node. Keep an off-node boot-disk backup that includes the disk layout,
EFI system partition, and LVM root. Record the release IDs and the exact running kernels
before updating. Retain the firmware trust configuration needed to boot the restored disk.
For a backup intended for boot-disk recovery, record each local guest's **Start at boot**
setting and capture the boot disk with those settings disabled.

If apply reports that it is waiting for a package finalization lock, let the running
installer finish. Wait for any other APT or dpkg process to exit before starting recovery.
If apply failed before creating `/var/lib/wolfssl/offline/pending.json` and before any
package writes, resolve the error and repeat preflight before retrying apply.
If package writes may have started and the journal is absent, stop and contact wolfSSL.

If the journal exists, stop other package maintenance and keep the journal and original
staged release in place. On a bootable node, use the console and resume with
`<release-directory>` from the original import. For HTTPS, keep access to the original
repository and its APT credentials. On Ready 5.9.4, an interrupted provider update can
prevent new SSH and Proxmox HTTPS connections until the matching packages are installed.

```sh
python3 '<release-directory>/repo/tools/offline.py' resume || exit 1
test ! -e /var/lib/wolfssl/offline/pending.json || exit 1
dpkg --audit
```

If the pending release has expired, use an approved installer with expired-transaction
recovery. Confirm its digest through the wolfSSL release channel. Follow the
[archive verification and extraction steps](#acquire-and-verify-the-bundle) through `tar -xf`
using the recovery installer archive. Transfer it across the air gap for a disconnected
node. Use the extraction directory as `<installer-directory>` and run the verified client
from there. It authenticates the original staged release and attempts to resume the pending operation.

```sh
python3 '<installer-directory>/tools/offline.py' resume
```

Expired recovery finishes only the exact pending transaction when the client confirms that
package changes started. If the client reports expiry before any observed package changes,
retain the pending release, journal and logs and contact wolfSSL for recovery.

Before rebooting into the intended kernel, require successful resume, an absent journal and
an empty `dpkg --audit`. If the recovered release has expired, apply a valid supported
successor before resuming normal package maintenance. If resume refuses, retain the
original release, journal and logs, leave the package state intact and contact wolfSSL support.

During Ceph rolling maintenance, confirm HA maintenance mode and requested stops from a
surviving node where applicable. [Repeat the stop checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#check-that-the-node-can-stop)
before reboot and keep HA holds in effect through kernel and storage verification.

If a candidate kernel cannot start, use the console GRUB menu to select the previous trusted
wolfSSL kernel with its matching modules. Under **Advanced options for Proxmox VE GNU/Linux**,
select the entry for the recorded prior kernel. Keep guests stopped while restoring
administrative access and repairing the intended release. Use a stock kernel only for
administration and leave encrypted storage offline if its required modules are unavailable.
After repair, boot the intended kernel and verify storage before restoring guest startup.

If the system cannot reach the installed boot menu or neither trusted kernel can boot the
host, recover the boot disk from its off-node copy using the restore method qualified for
your platform. Preserve the guest storage and retain its keys separately. On Ceph, confirm
the surviving nodes have quorum and restore one node at a time.

1. Verify the boot-disk backup against the recorded checksum and confirm the disk it will
   replace. Disconnect the failed boot disk before starting the restored copy.
2. Restore the boot disk and its firmware trust configuration. Keep the original encrypted
   guest disks attached. For a cluster member, preserve its node identity and network
   configuration. Confirm that the recovery image keeps local guests from starting on first
   boot. If you cannot confirm this, contact wolfSSL before booting the restored disk.
3. Boot the restored node and verify the recorded kernel, Secure Boot, and active APT
   release. On Ceph, check that the original OSDs return and the cluster is healthy. On ZFS,
   verify pool import, dataset key availability and the configured unlock service.
4. Apply any needed release transition listed for the recovered state. Boot the intended
   kernel and verify storage. On Ceph,
   [verify Ceph and restore HA](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#verify-ceph-and-restore-ha).
   [Restore guest operation](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#restore-guest-operation)
   and confirm new guest writes persist across reboot.
