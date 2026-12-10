# Install and maintain Proxmox VE from a qualified APT repository

Use the installer named in your wolfSSL release notice for the installed node, channel and
storage profile. The reference installation is Proxmox VE 9.3.1 amd64, installed with an ext4
host root on LVM. Select encrypted ZFS guest storage or a three-node Ceph Tentacle cluster
with encrypted OSDs and replicated RBD storage. If the release notice lists your existing
storage configuration, follow [ZFS adoption](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md)
or [Ceph adoption](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-CEPH-ADOPTION.md).

FIPS Ready is for evaluation. Obtain the licensed v5 installer and repository access from
wolfSSL. Confirm the applicable module versions, approved services and operating environment
against the module Security Policy before relying on licensed operation.

## Prepare the node

Have console access and prepare ECDSA or RSA management access as described in
[Foundation](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#2-prepare-ssh-access). Check that the node has
access to the HTTPS repository in the release notice. For a repository requiring credentials,
configure the access supplied by wolfSSL in a root-readable APT authentication file. Keep
the credentials out of repository URLs. Use the same channel on each cluster node.

For a previously installed wolfSSL node, review [Update and recover](#update-and-recover)
before applying the release. The release notice identifies the previous node inventories
eligible for the transition.

Run the following commands as root. Obtain the installer and confirm its digest and OpenPGP
archive signer independently through the wolfSSL release channel. Use `<installer.tar>` for
the downloaded installer, `<approved-sha256>` for its digest and `<approved-fingerprint>` for
the confirmed signer.

```sh
printf '%s  %s\n' '<approved-sha256>' '<installer.tar>' | sha256sum -c - || exit 1
installer_dir=$(mktemp -d /var/tmp/wolfssl-installer.XXXXXXXX) || exit 1
tar -xf '<installer.tar>' -C "$installer_dir" || exit 1
python3 "$installer_dir/tools/offline.py" import "$installer_dir" --online \
    --signer '<approved-fingerprint>'
```

Use the printed directory as `<release-directory>` below. Read
`<release-directory>/repo/release.json` for the expected starting states and kernel,
release ID, expiry and advisory list. Keep the clock set from a trusted time source.
If the release notice documents a preflight step, run it before changing the node or
taking guests offline. It checks the signed starting state and simulates the package
transaction without changing installed packages or activating the release.

```sh
python3 '<release-directory>/repo/tools/offline.py' preflight '<release-directory>/repo' \
    --online --signer '<approved-fingerprint>'
```

For an earlier release that lists full inventory digests, compare the installed inventory
with the digest for the documented starting state.

```sh
python3 '<release-directory>/repo/tools/offline.py' inventory | sha256sum
```

Follow [Prepare Secure Boot](WOLFSSL-PROXMOX-FIPS-OFFLINE.md#prepare-secure-boot) for the
certificate at `<release-directory>/repo/kernel-signing.der`. If an enrollment is needed,
confirm it at the console before applying the release.

## Apply the release

Stop concurrent package writers and close GUI and terminal package tasks. Wait for current
APT and dpkg operations to finish. Use the node console for the following step and the first
reboot. The installer downloads the signed package selection from the release repository and
activates its preferences for ordinary APT and Proxmox updates.

```sh
python3 '<release-directory>/repo/tools/offline.py' apply '<release-directory>/repo' \
    --online --signer '<approved-fingerprint>'
apt-get indextargets --format '$(URI)'
```

Require the effective index URLs to match the release repository. The Proxmox repository panel
also displays source files from the standard APT directories. Use `apt-get indextargets` to
check the active view and `apt-cache policy` to check candidates. The release supplies the
effective package preferences. Earlier sources and pins remain on disk outside the active view.

Ordinary APT and Proxmox refreshes use the active release's immutable package list. Follow
your wolfSSL release channel for security and maintenance notices, and apply the signed successor
to receive new package versions.

Reboot and check the kernel against `expected_kernel` in the release metadata. Complete
[Foundation verification](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#6-reboot-and-verify). Keep the
console available and confirm the ECDSA or RSA fingerprint if SSH reports a changed or
unknown host key. Use the [host-key verification steps](WOLFSSL-PROXMOX-FIPS-OFFLINE.md#apply-the-release).

On a new node, configure and verify encrypted guest storage with [ZFS Deployment](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md)
or the [encrypted OSD and RBD procedure](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds).
The installer supplies the Tentacle packages. For Ceph, use [Cluster planning](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#1-plan-the-cluster)
before forming the new cluster and configuring OSDs.
Use the [Backup guide](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md) to configure and verify
backup destinations before placing guests on either profile.

## Update and recover

Use a release for the installed channel and profile that lists the current package inventory
and release, when already managed, as a supported starting state. Confirm the digest and signer
through the release channel. Review the advisories and expiry, check the off-node guest and
boot-disk backups, and retain the previously trusted kernel and matching modules.
For an existing wolfZFS node, [check its encrypted mounts before rebooting](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md#check-existing-encrypted-mounts-before-a-package-update).

Repeat the download, import and apply steps, then reboot. Keep the existing storage and
cluster configuration. On a Ceph cluster, update one node at a time and verify quorum and
redundancy between nodes. Verify the running kernel, encrypted storage unlock and guest reads
and writes before resuming service.

For an interrupted package transaction, stop package writers and use the staged pending
release. Keep access to its HTTPS repository available.

```sh
python3 '<release-directory>/repo/tools/offline.py' resume
dpkg --audit
```

Require a successful resume and clear dpkg audit before continuing. Follow the
[recovery procedure](WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation)
if the pending release has expired or the host cannot start. For an expired pending
release, keep access to its original signed HTTPS repository and the credentials
required by its channel. Keep a verified copy of the previous boot disk, firmware
trust and storage keys so you can recover independently of package repository access.
