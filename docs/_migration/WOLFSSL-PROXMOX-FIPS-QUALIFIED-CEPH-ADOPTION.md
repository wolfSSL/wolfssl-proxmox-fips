# Adopt qualified wolfSSL Ceph packages on an existing RBD cluster

Use this procedure when the signed release notice lists existing Ceph adoption for your
starting state. It covers Proxmox VE 9.3.1 amd64 with ext4/LVM host roots and Tentacle
20.2.5. Use the same Ready or licensed v5 release across the cluster. The starting
cluster has three IPv4 monitor and OSD hosts with synchronized clocks, replicated RBD guest
storage, and one dedicated whole-device OSD on each host. This procedure covers RBD
guests outside HA, with BlueStore data and metadata on each OSD device. Stock
unencrypted and stock LUKS-encrypted OSDs are replaced one host at
a time. The cluster retains its identity, guest storage and guest configuration.
For a cluster already using ordinary wolfSSL APT packages and wolfSSL-encrypted OSDs,
follow [Move an existing wolfSSL cluster to managed APT](#move-an-existing-wolfssl-cluster-to-managed-apt).

Keep current guest backups and cluster configuration off-node. Test a restore before
starting. Use console access for every node. Run as root on the Proxmox node unless
directed otherwise. Arrange maintenance for migration, reboots and potential I/O stalls.

## Check quorum, redundancy and the packages

Require `HEALTH_OK`, all placement groups `active+clean`, and every intended monitor
and OSD active. Require a host CRUSH failure domain, pool size 3, min_size 2, and enough
usable space for recovery. Confirm a manager standby on another node. Identify each OSD
and persistent backing device. Keep external clients and their credential owners in the
maintenance plan and confirm the current monitor and service-key state.
Require existing Ceph keys to use `aes256k` with no pending keys and Proxmox RBD storage
to use `client.admin`. Use a separate conversion procedure for clusters with CephFS or
metadata servers.

```sh
pvecm status
ceph fsid
ceph versions
ceph -s
ceph fs ls
ceph osd pool ls detail
ceph osd crush rule dump
pveceph auth status
```

Use the signed release's transport instructions to verify and import the package
selection on every node. Prepare SSH and check the kernel certificate as described in
the installer guide. If Secure Boot enrollment requires a reboot, evacuate guests from that
node and perform the [Ceph stop checks](../storage-cluster/WOLFSSL-PROXMOX-FIPS-CLUSTER.md#5-maintain-and-restart-the-cluster).
Restore quorum and full redundancy before proceeding to the next node. Run preflight on
every node before changing cluster storage.
[Offline installer](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md) ·
[HTTPS installer](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md)

```sh
python3 '<imported-repo>/tools/offline.py' preflight '<imported-repo>' --signer '<archive-fingerprint>'
```

Add `--online` for the HTTPS installer. Resolve any package, held upgrade or profile
diagnostic before taking an OSD out. Retain the verified installer for recovery. Let any
APT or Proxmox repository refresh finish before applying packages on a node.

## Prepare mixed operation

Set up mixed Corosync and Ceph operation before converting the first node. Follow
[Corosync and mixed-cluster preparation](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#2-prepare-the-stock-ceph-cluster).
Use a stock node for web and API login while the cluster has both package sets.
Test migration SSH between the relevant nodes before evacuating guests.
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

On the healthy cluster, migrate the node's RBD guests to another host. Confirm the
VMs, containers and every managed volume are available on the destination.

```sh
qm migrate <vmid> <target-node> --online
pct migrate <ctid> <target-node> --restart
```

Before taking the OSD out, repeat the signed preflight on this node with the selected
transport. Confirm that the release remains valid through its expected package operation
and that HTTPS access still works if used. If preflight refuses the plan, keep the OSD
in service while resolving the error.

Identify the evacuated node's OSD and match it to the recorded backing device.
Require `ok_to_stop` and zero unsafe PGs before marking the OSD out and stopping it.
Require the monitor stop check to preserve quorum.

```sh
ceph osd ls-tree "$(hostname)"
ceph osd metadata <osd-id>
ceph osd ok-to-stop <osd-id>
ceph mon ok-to-stop "$(hostname)"
```

After both stop checks succeed and you confirm the OSD and device, remove it from
placement and stop its service.

```sh
ceph osd out <osd-id>
systemctl stop ceph-osd@<osd-id>
ceph osd tree down
ceph pg stat
```

Wait for the OSD to report down and every PG to become active with at least two
acting replicas. One more host or OSD failure can interrupt I/O during this window.
Destroy the verified OSD on the evacuated node. This clears its backing device and
lockbox credentials. Verify the device is empty. If the removed OSD still has an
enabled `ceph-volume` activation unit, disable that unit before applying packages.

```sh
pveceph osd destroy <osd-id> --cleanup 1
lsblk -o NAME,SIZE,TYPE,FSTYPE <osd-device>
ceph osd ls-tree "$(hostname)"
ceph pg stat
```

Recheck that every PG is active. Apply the imported package selection using the
selected installer guide. Run `ceph mon ok-to-stop "$(hostname)"` before reboot.
Require the expected kernel and active FIPS mode after reboot. Verify Corosync
quorum, the monitor and manager services, and administrative SSH.

On the existing cluster, compare the cleared device's persistent identifier with the
one you recorded before reboot, then create the encrypted OSD. Use the deployment
guide's OSD header checks to confirm the cipher and
PBKDF2 keyslots.
[Encrypted OSD creation and header checks](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds)

```sh
pveceph osd create <osd-device> --encrypted 1
ceph -s
```

Require the OSD up and in and all PGs `active+clean` with `HEALTH_OK`. Repeat the guest
data checks before converting another node.

If interrupted after OSD removal, preserve the two remaining replicas and keep the
node out of further storage rotation. Use the installer recovery procedure for a
pending package transaction. Confirm quorum and active PGs before resuming work on
that node. The old OSD is no longer a rollback source after its device is cleared.

## Require secure connections and verify guest access

After all nodes complete and all placements are clean, apply the secure-only settings
and remove the v1 monitor endpoints one monitor at a time. Preserve the IPv4 `mon_host`
format above. Use the RBD client checks for this cluster, including active RBD mapping
options, and check the monitor map and listeners.
[Require secure-only msgr2 connections](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#5-require-secure-connections-and-verify)

Rotate the Corosync key and the deployed Ceph monitor, manager, bootstrap and crash
keys. For the storage client key, update the admin and RBD storage keyrings as directed.
Refresh every RBD client while both keys are valid. Require active RBD storage, healthy
quorum and successful guest data checks. Confirm the new key works and the previous key
is refused after committing the rotation.
[Rotate Corosync and Ceph keys](WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md#82-replace-the-corosync-key)

Verify the guests can read and write their data. Confirm the intended storage IDs,
configuration and workloads, and restore a backup into a test guest. Run
`wolfssl-fips-pve-verify --ceph-cluster` on every node and resolve findings for your
deployment. Check that any local storage still available for plaintext content has
the intended content settings. Follow the same signed release path for subsequent
package updates and restore quorum and full redundancy after each reboot.
[Qualified release maintenance](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#maintain-a-qualified-release)

## Move an existing wolfSSL cluster to managed APT

Use this path if the signed release notice lists the ordinary wolfSSL installation as an
eligible starting state. Keep verified backups and console access. Confirm the PVE and
Ceph versions, the installed channel, the FSID, the current OSD IDs and UUIDs, and the
active RBD storage. Record `/etc/pve/ceph.conf`, `/etc/pve/corosync.conf`, and
`/etc/pve/storage.cfg` so you can verify that the cluster retained its settings.

Verify and import the qualified release, prepare SSH and Secure Boot as above, then run
the signed preflight on every node.
Move any guests off the node being updated. Check `ceph osd ok-to-stop <osd-id>` and
`ceph mon ok-to-stop "$(hostname)"`, then follow the selected installer guide to apply
and reboot that node with its existing OSD in place. Verify the expected kernel,
Corosync and Ceph quorum, the original FSID and OSD UUIDs, `HEALTH_OK`, and all
PGs `active+clean` before proceeding to the next node. Check the effective APT source with
`apt-get indextargets --format '$(URI)'` and repeat the RBD guest data checks. The adopted
node's regular APT and Proxmox refreshes should use the qualified release.
