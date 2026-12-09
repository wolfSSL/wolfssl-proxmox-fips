# Adopt qualified wolfSSL Ceph packages on an existing RBD cluster

Use this procedure when the signed release notice lists existing Ceph adoption for your
starting state. It covers Proxmox VE 9.3.1 amd64 with ext4/LVM host roots and Tentacle
20.2.5. Use the same Ready or licensed v5 release across the cluster. The starting
cluster has three monitor and OSD hosts, replicated RBD guest storage, and an OSD device
on each host. Stock unencrypted and stock LUKS-encrypted OSDs are replaced one host at
a time. The cluster retains its identity, guest storage and guest configuration.

Keep current guest backups and cluster configuration off-node. Test a restore before
starting. Use console access for every node. Run as root on the Proxmox node unless
directed otherwise. Arrange maintenance for migration, reboots and potential I/O stalls.

## Check quorum, redundancy and the packages

Require `HEALTH_OK`, all placement groups `active+clean`, and every intended monitor
and OSD active. Require a host CRUSH failure domain, pool size 3, min_size 2, and enough
usable space for recovery. Confirm a manager standby on another node. Identify each OSD
and persistent backing device. Keep external clients and their credential owners in the
maintenance plan and confirm the current monitor and service-key state.

```sh
pvecm status
ceph fsid
ceph versions
ceph -s
ceph osd pool ls detail
ceph osd crush rule dump
pveceph auth status
```

Use the signed release's transport instructions to verify and import the package
selection on every node. Run preflight on every node before changing cluster storage.
[Offline installer](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md) ·
[HTTPS installer](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md)

```sh
python3 <imported-repo>/tools/offline.py preflight <imported-repo> --signer <archive-fingerprint>
```

Add `--online` for the HTTPS installer. Resolve any package, held upgrade or profile
diagnostic before taking an OSD out. Follow the selected installer guide to prepare SSH
access, confirm the kernel certificate, and retain the verified installer for recovery.
Let any APT or Proxmox repository refresh finish before applying packages on a node.

## Prepare mixed operation

Set up mixed Corosync and Ceph operation before converting the first node. Follow
[Corosync and mixed-cluster preparation](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#2-prepare-the-stock-ceph-cluster).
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

1. Check the cluster is healthy and evacuate the node's guests. Confirm the VMs,
   containers, and every managed volume on the destination. [Guest evacuation and OSD removal](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#31-ceph-evacuate-guests-and-drain-osds)
2. Mark the verified OSDs out, then stop them. Require every PG to remain active.
   With two copies, a second host or OSD failure can interrupt access. Destroy only
   the verified OSDs on the evacuated node. Recheck that every PG remains active.
3. Apply the verified package selection using the selected installer guide. Confirm
   the monitor stop check permits the reboot. Reboot and require the expected kernel
   and active FIPS mode. Verify Corosync quorum, the monitor and manager services,
   and administrative SSH before restoring capacity.
4. Create the encrypted OSDs on the verified cleared devices. Check the LUKS header,
   cipher and PBKDF2 keyslots. Require the OSDs up and in and wait for all PGs to be
   `active+clean` with `HEALTH_OK`. Repeat the guest data checks before converting
   another node. [Create and verify encrypted OSDs](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds)

If interrupted after OSD removal, preserve the two remaining replicas and keep the
node out of further storage rotation. Use the installer recovery procedure for a
pending package transaction. Confirm quorum and active PGs before resuming work on
that node. The old OSD is no longer a rollback source after its device is cleared.

## Require secure connections and verify guest access

After all nodes complete and all placements are clean, require secure-only msgr2
connections. Verify the monitor map, listeners and active RBD mapping options.
Rotate Corosync and Ceph credentials in the documented order. Refresh every RBD
client while the previous storage key remains valid. Confirm the new key works
and the previous key is refused after committing the rotation.
[Secure-only transition and key rotation](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#8-finalize-the-converted-ceph-cluster)

Verify the guests can read and write their data. Confirm the intended storage IDs,
configuration and workloads, and restore a backup into a test guest. Run
`wolfssl-fips-pve-verify --ceph-cluster` on every node and resolve findings for your
deployment. Check that any local storage still available for plaintext content has
the intended content settings. Follow the same signed release path for subsequent
package updates and restore quorum and full redundancy after each reboot.
