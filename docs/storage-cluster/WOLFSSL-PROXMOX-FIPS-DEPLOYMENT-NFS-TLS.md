# NFS over TLS storage

Use this optional profile on Proxmox VE 9.3.1 amd64 nodes with ext4/LVM host root
and the signed ZFS or Ceph Tentacle selection. It uses NFSv4.1 over TCP with
server-authenticated TLS 1.3. FIPS Ready is for evaluation. The licensed release
notice specifies its applicable validation and service scope.

The Linux NFS peer must require `xprtsec=tls` on the export and present a server
certificate for its DNS name. Use a trust anchor obtained through the site's
authenticated channel and available on the disconnected LAN. The peer authorizes
NFS operations using `sec=sys` and the export's client and identity rules. Plan
encryption at rest separately. For Kerberos privacy, use the
[NFSv4.2 Kerberos profile](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS.md).

Run the commands as root on each Proxmox node that will use the storage.

## Select the signed packages

Use a release notice that lists NFS over TLS for the channel, profile and
starting state. Verify and prepare the installer using the
[HTTPS procedure](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md)
or [disconnected procedure](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md).
Add `--with-nfs-tls` to **both** the `preflight` and `apply` commands in
that procedure. Retain `--online` for the HTTPS installer. Use the same
authenticated installer and transport to add the feature to its active
release or to reinstall the private packages. For an interrupted operation, run the documented `resume` command
from the installer. It reads the original selection from the pending transaction.

Keep the release-selected `ktls-utils` with the two wolfSSL NFS over TLS packages.
On a connected release that supports ordinary Debian maintenance, a compatible
`nfs-common` and its matching `libnfsidmap1` can follow
[connected APT maintenance](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release).
Use a supported signed successor for changes to the protected NFS over TLS packages.

Boot the selected primary wolfCRNG kernel. Check that
`wolfssl-fips-pve-nfs-tls` and `libwolfssl-nfs-tls` are configured:

```sh
uname -r
dpkg-query -W -f='${Package} ${Status} ${Version}\n' wolfssl-fips-pve-nfs-tls libwolfssl-nfs-tls ktls-utils
```

## Configure trust and activate TLS

Install the trusted server CA certificate or CA bundle at
`/etc/nfs-tls/peer-ca.pem`. Here `peer-ca.pem` is the verified CA file from the site.

```sh
install -D -m 0644 peer-ca.pem /etc/nfs-tls/peer-ca.pem
```

In `/etc/tlshd.conf`, set this value in the existing client authentication
section or add the section if absent. Keep the site's other settings.

```ini
[authenticate.client]
x509.truststore=/etc/nfs-tls/peer-ca.pem
```

If enabling the daemon after maintenance, first confirm that no affected
NFS over TLS mount remains active. Reload systemd and start the selected
daemon. These commands also apply when package installation suppressed
automatic service activation or restart. [Debian tlshd.conf manual](https://manpages.debian.org/trixie/ktls-utils/tlshd.conf.5.en.html)

```sh
systemctl daemon-reload
systemctl unmask tlshd.service
systemctl enable tlshd.service
systemctl restart tlshd.service
systemctl is-active tlshd.service
sleep 2
```

## Register and verify storage

In this example, `nfs-tls` is the Proxmox storage ID, `nfs.example.net`
is the name on the peer certificate, `/guest-storage` is the peer's NFSv4
export path, and `pve01` is the node with the configured packages and trust.
In a cluster, configure the packages, trust and daemon on each additional
node before adding it to the storage node list. Verify the active storage
before placing guests on it. [Proxmox NFS backend](https://pve.proxmox.com/pve-docs/pve-admin-guide.html#storage_nfs)

```sh
pvesm add nfs nfs-tls --server nfs.example.net --export /guest-storage \
    --content images --nodes pve01 --options vers=4.1,proto=tcp,sec=sys,xprtsec=tls
pvesm status --storage nfs-tls
wolfssl-fips-pve-nfs-tls-verify nfs-tls
```

Require both verifier checks and read a known file or guest data from the
export. The verifier checks the actual mount's required RPC transport
policy, the running daemon and its mapped libraries, and the package pins
for the running kernel. Proof of the negotiated TLS cipher and kernel record
dispatch requires handshake and kernel trace evidence.

If the mount fails, inspect `journalctl -u tlshd.service -b`. Check the peer
name, certificate chain, node clock, export rules and TLS policy. Keep
`xprtsec=tls` required on both endpoints.

## Update or rotate trust

Move or stop affected guests and stop other jobs using the storage. Disable the
storage in Proxmox, then unmount all affected exports on each node. Apply the
authenticated successor through the normal managed update or install the
new verified CA file. The installer preserves local conffiles, including
`/etc/tlshd.conf`. If prompted during separate Debian package maintenance,
keep the existing file and review the new maintainer version before adopting
any changes. Boot the selected primary kernel if the update requires a reboot.
Reload systemd and explicitly restart `tlshd.service` before re-enabling storage.
Repeat the verifier and known-data check on each affected node.

```sh
systemctl daemon-reload
systemctl restart tlshd.service
sleep 2
pvesm set nfs-tls --disable 0
pvesm status --storage nfs-tls
wolfssl-fips-pve-nfs-tls-verify nfs-tls
```

## Disable storage

Move or stop guests and stop jobs using the export. Disable the storage
in Proxmox and unmount it normally on each node. Use the actual storage ID and
mountpoint for your installation.

```sh
pvesm set nfs-tls --disable 1
umount /mnt/pve/nfs-tls
```

If the node has no other TLS handshake consumers, stop and mask the daemon
to prevent activation during later package maintenance. Keep installed
packages under the signed update policy and retain the site trust files.

```sh
systemctl disable --now tlshd.service
systemctl mask tlshd.service
```
