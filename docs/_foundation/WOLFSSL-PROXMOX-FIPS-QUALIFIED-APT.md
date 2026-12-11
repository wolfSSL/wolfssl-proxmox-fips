# Install and maintain Proxmox VE from a qualified APT repository

Use the installer named in your wolfSSL release notice for the installed node, channel and
storage profile. The reference installation is Proxmox VE 9.3.1 amd64, installed with an ext4
host root on LVM from `proxmox-ve_9.3-1.iso`. Select encrypted ZFS guest storage or a
three-node Ceph Tentacle cluster with encrypted OSDs and replicated RBD storage. If the
release notice lists your existing storage configuration, follow [ZFS adoption](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-ZFS-ADOPTION.md)
or [Ceph adoption](../_migration/WOLFSSL-PROXMOX-FIPS-QUALIFIED-CEPH-ADOPTION.md).

FIPS Ready is for evaluation. Obtain the licensed v5 installer and repository access from
wolfSSL. Confirm the applicable module versions, approved services and operating environment
against the module Security Policy before relying on licensed operation.

## Verify the release notice

Open the target release on the [GitHub releases page](https://github.com/wolfSSL/wolfssl-proxmox-fips/releases).
Follow the link for your channel. Download `RELEASE.md`, its detached signature
`RELEASE.md.gpg` from the same directory, and the archive keyring package linked in the
notice or on the release page. Obtain the approved signer fingerprint and installer digest
through your wolfSSL release channel. For licensed v5, use the access instructions supplied
with your entitlement.

Verify the notice on a system with `dpkg-deb`, `tar` and `gpgv`. Use `<keyring.deb>` for the
downloaded archive keyring package. Run the commands in the directory containing the downloads.

```sh
dpkg-deb --fsys-tarfile '<keyring.deb>' \
    | tar -xOf - ./usr/share/keyrings/wolfssl-fips-eval-archive-keyring.gpg \
    > wolfssl-fips-eval-archive-keyring.gpg
gpgv --status-fd 1 --keyring "$PWD/wolfssl-fips-eval-archive-keyring.gpg" \
    RELEASE.md.gpg RELEASE.md
```

Require `gpgv` to succeed and the fingerprint following `VALIDSIG` to match the approved
signer. When the notice supplies a keyring package SHA-256, require the downloaded
`.deb` to match it. Choose the download for the installed channel, storage profile and delivery mode.
Check the starting states, advisories and UTC expiry in the verified notice. Use the guide
supplied with the target release.

## Prepare the node

Have console access and prepare ECDSA or RSA management access as described in
[Foundation](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#2-prepare-ssh-access). Check that the node has
access to the HTTPS repository in the release notice. Use the same channel on each cluster
node. For a node enrolled in a qualified release, complete the [update preparation](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#prepare-a-qualified-update)
before importing the successor.

For a licensed repository requiring credentials, create or update
`/etc/apt/auth.conf.d/wolfssl-qualified.conf` as root with mode `0600`. Use the HTTPS host and
entitled path supplied by wolfSSL as `<repository-host>` and `<entitled-path>`. Enter the
supplied login and password in the protected file. Keep credentials out of repository URLs
and shell commands. [APT authentication file syntax](https://manpages.debian.org/trixie/apt/apt_auth.conf.5.en.html)

```text
machine https://<repository-host>/<entitled-path>
login <login>
password <password>
```

Run commands as root on the node. Use `<installer.tar>` for the downloaded online installer,
`<approved-sha256>` for its verified digest and `<approved-fingerprint>` for the confirmed signer.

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

Follow [Prepare Secure Boot](WOLFSSL-PROXMOX-FIPS-OFFLINE.md#prepare-secure-boot) for the
certificate at `<release-directory>/repo/kernel-signing.der`. If an enrollment is needed,
follow that procedure before preflight, including the Ceph preparation before any reboot.

## Run preflight

Before taking guests offline for the package transaction or changing storage, check the
starting state, boot trust and simulated package transaction. Preflight leaves installed
packages and the active release in place.

```sh
python3 '<release-directory>/repo/tools/offline.py' preflight '<release-directory>/repo' \
    --online --signer '<approved-fingerprint>'
```

Proceed when preflight succeeds. If it refuses an installed package version, hold or
dependency change, resolve the reported condition or contact wolfSSL with the diagnostic.
If preflight reports a local APT override, follow the [APT configuration checks](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release).
Repeat preflight after any package or repository access change.

## Apply the release

Stop concurrent package writers and close GUI and terminal package tasks. Wait for current
APT and dpkg operations to finish. For a rolling update of a qualified Ceph node that keeps
its OSDs, complete
[rolling maintenance preparation](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#prepare-a-ceph-node-for-maintenance)
before running `apply`. For qualified ZFS updates,
[quiesce locally managed guests](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#quiesce-locally-managed-guests).
Use the node console for the following step and the first reboot.
The installer downloads the signed package selection from the release repository and
activates its preferences for ordinary APT and Proxmox updates.

```sh
python3 '<release-directory>/repo/tools/offline.py' apply '<release-directory>/repo' \
    --online --signer '<approved-fingerprint>' || exit 1
apt-get indextargets --format '$(URI)'
```

Continue with the checks and reboot after apply or recovery succeeds. Require the effective
index URLs to match the release repository. The Proxmox repository panel
also displays source files from the standard APT directories. Use `apt-get indextargets` to
check the active view and `apt-cache policy` to check candidates. The release supplies the
effective package preferences. Earlier sources and pins remain on disk outside the active view.

Use [ordinary APT and Proxmox maintenance](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release)
after activating the release.

Reboot and check the kernel against `expected_kernel` in the release metadata. Complete
[Foundation verification](WOLFSSL-PROXMOX-FIPS-FOUNDATION.md#verify-the-running-node). Keep the
console available and confirm the ECDSA or RSA fingerprint if SSH reports a changed or
unknown host key. Use the [host-key verification steps](WOLFSSL-PROXMOX-FIPS-OFFLINE.md#apply-the-release).

On a new node, configure and verify encrypted guest storage with [ZFS Deployment](../storage-cluster/WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md)
or the [encrypted OSD and RBD procedure](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds).
The installer supplies the Tentacle packages. For Ceph, use [Cluster planning](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#1-plan-the-cluster)
before forming the new cluster and configuring OSDs.
Use the [Backup guide](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md) to configure and verify
backup destinations before placing guests on either profile.

## Update and recover

Follow [Prepare a qualified update](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#prepare-a-qualified-update)
to identify the active release, check which transitions are supported and handle an expired
active release. Start with [Verify the release notice](#verify-the-release-notice), then follow
this guide through import, preflight, apply and reboot.
For Ceph, preflight every node first. Apply and reboot one node at a time using the rolling
maintenance checks. [Verify storage and guests](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#verify-storage-after-a-qualified-update)
after each reboot, including on nodes converted through qualified ZFS or Ceph adoption.

Follow [Recover a failed maintenance operation](WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation)
if apply is interrupted or the host cannot boot. Keep access to the pending release's
original HTTPS repository and the credentials for its channel until recovery is complete.
