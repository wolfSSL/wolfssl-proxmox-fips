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

On a connected workstation, download the bundle named in the release notice. Record its
approved SHA-256 and OpenPGP archive signer fingerprint through the wolfSSL release channel.
Check the expiry in the signed release notice before starting your site's transfer
procedure. Allow time to approve the transfer, import the bundle and complete the package
operation before that UTC deadline. Transfer the bundle, digest and fingerprint. The
workstation needs only a browser and any site-required file verification tools.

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

The import checks the signed file manifest, APT metadata and policy. It prints the durable
directory for the release. In the following commands, use that directory as
`<release-directory>`. Read its [release metadata](#review-the-release-metadata).

## Review the release metadata

Read `<release-directory>/repo/release.json` for the channel, storage profile, release ID,
expected boot kernel, starting states, input cutoff, advisory list and expiry. If the release
notice documents a preflight step, run it before changing the node or taking guests offline.
It checks the signed starting state and simulates the package transaction without changing
installed packages or activating the release.

```sh
python3 '<release-directory>/repo/tools/offline.py' preflight '<release-directory>/repo' \
    --signer '<approved-fingerprint>'
```

For an earlier release that lists full inventory digests, compare the installed inventory
with the digest for the documented starting state.

```sh
python3 '<release-directory>/repo/tools/offline.py' inventory | sha256sum
```

Use a node clock set from your site's trusted time source. Acquire a current replacement
bundle if its signed expiry has passed and no package operation is pending. For an expired
pending release, follow [Recover a failed maintenance operation](#recover-a-failed-maintenance-operation).
The expiry is within 30 days of the input cutoff.
For archive key rotation, confirm the new fingerprint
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

If Secure Boot is enabled, use the signed Proxmox shim and GRUB path. Compare the certificate
digest with the approved release notice and check the enrolled certificate.

```sh
sha256sum '<release-directory>/repo/kernel-signing.der'
mokutil --test-key '<release-directory>/repo/kernel-signing.der'
```

If the certificate is absent, print the fingerprint shown by the enrollment menu and
queue the certificate. Use a one-time enrollment password.

```sh
openssl x509 -inform DER -in '<release-directory>/repo/kernel-signing.der' -noout -fingerprint -sha1
mokutil --timeout -1
mokutil --import '<release-directory>/repo/kernel-signing.der'
```

Reboot before applying packages. At the console, choose **Enroll MOK** in
**Perform MOK management**. View the certificate and compare its fingerprint with the
one you printed. Select **Continue** and **Yes**, enter the enrollment password, then
select **Reboot**. Boot the stock Proxmox kernel on a new node or the active trusted
wolfSSL kernel on a managed node. Run `mokutil --test-key` again with the bundled
certificate path. Require `is already enrolled` or `is already in db` before applying
the release.

## Apply the release

Use the node console. Close package management sessions, stop concurrent package writers and
wait for any active APT or dpkg operation to finish. Schedule a reboot and verify console
access before applying the release. If packages are already installed, follow
[Update a node](#update-a-node) to prepare the existing node.

```sh
python3 '<release-directory>/repo/tools/offline.py' apply '<release-directory>/repo' \
    --signer '<approved-fingerprint>'
```

The tool validates the starting package inventory and selects the signed package repository
and preferences. APT uses the local release after the transfer media is removed. Keep the
release directory on the node and keep a verified copy off-node.

Use the offline bundle tool to select releases. The Proxmox repository panel displays files
from the standard APT directories. Check the sources used for actual package operations with
`apt-get indextargets --format '$(URI)'`. The active entries are local files from the
selected release directory. The release supplies the effective preferences. Previously
configured sources and package pins remain on disk outside the effective APT configuration.

Reboot. Compare `uname -r` with `expected_kernel` in the release metadata. Check Secure Boot
with `mokutil --sb-state` when enabled and kernel FIPS mode with
`cat /proc/sys/crypto/fips_enabled`. Before creating encrypted storage, check the kernel,
provider, SSH and management services as described in [Foundation verification](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#6-reboot-and-verify).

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

Use only a release that lists the installed release and package inventory as a supported
starting state. For a first transition from previous wolfSSL packages, use the starting
inventory named for that installation. Use the same channel and storage profile. Back up node configuration and
guests, verify an off-node restore, and retain the previous trusted kernel and its modules.
On Ceph, follow the [cluster maintenance checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md)
and update one node at a time. Verify quorum and redundancy before proceeding to the next node.
For an existing wolfZFS node, [check its encrypted mounts before rebooting](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md#check-existing-encrypted-mounts-before-a-package-update).

Repeat the verification, import and apply steps for the new release. Reboot and repeat the
kernel and verifier checks. Keep the existing storage and cluster configuration. Confirm
that encrypted storage unlocks, the expected storage is available and a test guest can
read existing data and persist a new write.

Use the approved release channel on the connected side to receive update and urgent security
notices. Review the advisory IDs, superseded releases, cutoff and supported transition in each
notice. Transfer and apply the replacement bundle using the same steps.

## Recover a failed maintenance operation

Keep a verified copy of the active and previous bundles, node configuration, storage keys
and guest backups off-node. Keep an off-node boot-disk backup that includes the disk layout,
EFI system partition, and LVM root. Record the release IDs and the exact running kernels
before updating. Retain the firmware trust configuration needed to boot the restored disk.

For a broken package transaction on a bootable node, stop package writers. Authenticate the
retained pending bundle and resume it from its local directory.

```sh
python3 '<release-directory>/repo/tools/offline.py' resume
```

If the pending release has expired, use an approved installer with expired-transaction
recovery. Confirm its digest through the wolfSSL release channel. Follow the
[archive verification and extraction steps](#acquire-and-verify-the-bundle) through `tar -xf`
using the recovery installer archive. Transfer it across the air gap for a disconnected
node. Use the extraction directory as `<installer-directory>` and run the verified client
from there. It authenticates the original staged release and resumes the pending operation.

```sh
python3 '<installer-directory>/tools/offline.py' resume
```

If the recovery client reports expiry before any observed package changes, retain the
pending release, journal and logs and contact wolfSSL for recovery.

A package operation can make changes before stopping. Resume must finish and `dpkg --audit`
must be clear before normal package maintenance or reboot. Apply an approved current release
after recovering an expired release. If resume stops, retain the logs and use the recovery
procedure for the release.

If a candidate kernel cannot start, use the console GRUB menu to select the previous trusted
wolfSSL kernel with its matching modules. Under **Advanced options for Proxmox VE GNU/Linux**,
select the entry for the recorded prior kernel. Use that boot to restore console access
and repair the intended release. After repair, boot the intended kernel and check storage
before returning guests to service. A boot with a stock kernel is an administration path.
Keep encrypted guest storage and workloads stopped when its required modules are unavailable.

If the system cannot reach the installed boot menu or neither trusted kernel can boot the
host, recover the boot disk from its off-node copy using the restore method qualified for
your platform. Preserve the guest storage and retain its keys separately. On Ceph, confirm
the surviving nodes have quorum and restore one node at a time.

1. Verify the boot-disk backup against the recorded checksum and confirm the disk it will
   replace. Disconnect the failed boot disk before starting the restored copy.
2. Restore the boot disk and its firmware trust configuration. Keep the original encrypted
   guest disks attached. For a cluster member, preserve its node identity and network
   configuration.
3. Boot the restored node and verify the recorded kernel, Secure Boot, and active APT
   release. On Ceph, check that the original OSDs return and the cluster is healthy. On ZFS,
   verify pool import, dataset key availability and the configured unlock service.
4. Read known guest data and confirm a new write persists across reboot. Apply any needed
   release transition listed for the recovered state before restoring normal service.
