# wolfSSL FIPS for Proxmox VE — Cluster Configuration

Use this guide for new clusters made entirely of freshly prepared wolfSSL nodes, and for their
ordinary operation. Read section 1 before installing the first node. Run commands as root;
replace angle-bracket placeholders with site-specific values.

## 1. Plan the cluster

Use the [Proxmox Cluster Manager](https://pve.proxmox.com/pve-docs/chapter-pvecm.html) for network,
quorum and membership planning. Keep the normal UDP corosync transport. The wolfSSL integration
blocks SCTP module loading; do not configure `knet_transport: sctp`. A QDevice uses NSS rather
than this corosync OpenSSL path; use a third Proxmox node when a tie-breaking vote is required
within this deployment model.

For an existing stock cluster, follow [In-place conversion](../_migration/WOLFSSL-PROXMOX-FIPS-MIGRATION-IN-PLACE.md)
within its preconditions. Mixed stock/wolfSSL membership is a transitional state during that
procedure only, not a supported steady state.

For a new cluster, prepare nodes in this order:

1. For a qualified PVE 9.3.1 release, follow its [online APT](../_foundation/WOLFSSL-PROXMOX-FIPS-QUALIFIED-APT.md)
   or [offline installation](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md) procedure through
   reboot and verification on every node. The qualified Ceph release supplies Tentacle.
   For the earlier APT procedure, prepare stock Tentacle on Ceph nodes as described in
   [Ceph, section 1](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#1-prepare-the-ceph-packages),
   then complete [Foundation](../_foundation/WOLFSSL-PROXMOX-FIPS-FOUNDATION.md), including the selected
   storage metapackage, SSH key preparation, reboot and verification, on every node. Use the
   same wolfSSL channel throughout the cluster. FIPS Ready is not a FIPS-validated module;
   Foundation describes the licensed module's scope.
2. Complete local [ZFS](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-ZFS.md) or
   [LUKS](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-LUKS.md) configuration where selected. For the
   earlier APT Ceph procedure, complete [Ceph, section 2](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#2-install-and-activate-the-wolfssl-integration).
   Wait until after section 2 below to initialize Ceph. Prepare each NFS client using
   [NFS, section 1](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS.md#1-prepare-every-client).
3. Create the Proxmox cluster, configure corosync and verify every member as below. Only then
   initialize Ceph or place production guests on the cluster.

A new member must complete the same preparation before joining; do not add stock nodes to a
converted cluster. Returning a node to stock requires reinstallation.

Keep joining nodes free of guests. A join replaces their `/etc/pve`, including storage
configuration and PBS encryption keys, with the cluster's copy. Before joining, retain any
backup encryption keys outside the cluster and plan one cluster-wide storage definition for
each shared service. Limit node-local storage definitions to the nodes that actually provide
them. A `localhost` PBS address refers to a different server on each node.

## 2. Create and verify the cluster

Follow Proxmox's [create and join procedure](https://pve.proxmox.com/pve-docs/chapter-pvecm.html)
with the network options chosen for the site. On the first node only, create the cluster:

```sh
pvecm create <cluster-name>
```

Before joining other nodes, configure the OpenSSL crypto model. The generated configuration
defaults to NSS, which can prevent corosync from starting. Without quorum, `/etc/pve` is not
writable, so first edit the local copy as described in Proxmox's
[configuration recovery procedure](https://pve.proxmox.com/pve-docs/chapter-pvecm.html#pvecm_edit_corosync_conf):

```sh
cp /etc/corosync/corosync.conf /etc/corosync/corosync.conf.new
nano /etc/corosync/corosync.conf.new
```

In the existing `totem` section, set these entries and increment the existing `config_version`
by one. Preserve the other cluster settings.

```text
crypto_model: openssl
secauth: on
crypto_cipher: aes256
crypto_hash: sha256
```

Publish the local file and restart corosync:

```sh
mv /etc/corosync/corosync.conf.new /etc/corosync/corosync.conf
systemctl restart corosync
pvecm status
pvecm nodes
```

Require `Quorate: Yes` and only the first node as a member. Then publish the same configuration
to the shared filesystem before any joins:

```sh
cp /etc/corosync/corosync.conf /etc/pve/corosync.conf.new
mv /etc/pve/corosync.conf.new /etc/pve/corosync.conf
cmp /etc/corosync/corosync.conf /etc/pve/corosync.conf
```

Require `cmp` to report no differences and exit zero. Foundation supplies the node-local
service configuration; joining nodes receive the shared corosync configuration.
The OpenSSL model is required even on FIPS Ready nodes that have wolfSSL-backed NSS packages.
Do not select the NSS model.

On each joining node, run:

```sh
pvecm add <existing-member-address>
```

The join prompts for authentication. After each join, check membership on every current member;
a refused `pvecm add` can return zero, so command exit status alone is insufficient:

```sh
pvecm status
pvecm nodes
```

Require `Quorate: Yes` and the intended members before continuing.

Reboot one node at a time, waiting for it to return to quorum before rebooting another. This
activates the service configuration and corrects the corosync authkey permissions on joined
nodes. Keep console access available: a provider-load failure prevents corosync from starting.
If `/etc/wolfprovider/openssl.cnf` is missing or empty, corosync instead starts on OpenSSL's
default provider, outside wolfCrypt and without error; `wolfssl-fips-pve-verify` fails.
Restore the file as described in
[Node Configuration, section 4.2](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#42-provider-cannot-load).

```sh
reboot
```

Reconnect to each returned node and run:

```sh
pvecm status
wolfssl-fips-pve-verify
```

Require the corosync check to pass, including provider use, AES-256/SHA-256 settings and key
permissions. Quorum alone does not prove that corosync uses wolfCrypt. Resolve applicable
failures before continuing; on Ceph-prepared nodes, the no-running-Ceph-daemon check remains
expected only until [Ceph initialization](../ceph/WOLFSSL-PROXMOX-FIPS-CEPH-DEPLOYMENT.md#3-create-the-cluster-and-encrypted-osds).

After a join, review `/etc/pve/storage.cfg` and its node restrictions. The joining node must
meet every assigned backend's prerequisites. Shared definitions do not create or unlock
local volumes, or provision NFS machine credentials. Verify NFS access before enabling
storage on the new member.

## 3. Check storage before migrating guests

Keep Proxmox's migration type `secure`. If setting it in `/etc/pve/datacenter.cfg`, preserve
any selected migration network:

```text
migration: secure
```

Secure migration transports memory and local disks over SSH. Foundation provides the compatible
SSH implementation and keys. The receiving node's SSH server uses wolfCrypt; the sending
node's `ssh` client uses OpenSSL's default provider, outside wolfCrypt. Do not select `insecure`,
which can send guest memory unencrypted.
Use Proxmox's [migration procedure](https://pve.proxmox.com/pve-docs/chapter-pvecm.html#_guest_migration)
for the workload, including `--with-local-disks` when live-migrating a VM with local disks.
Containers use restart migration. Check every guest volume, including EFI and TPM-state storage,
and any explicit target-storage mapping.

Before migration, restore or replication, check the receiving storage on the **target node**:

| Target | Required check |
| --- | --- |
| ZFS | `zfs get encryption,encryptionroot,keystatus <pool/dataset>` must show the intended encrypted root and `available`. An `active` Proxmox storage status alone does not prove the key is loaded. |
| LUKS | `cryptsetup status <mapper-name>` must show the intended active mapping; `findmnt --mountpoint <mountpoint>` must show that mapping as the filesystem source. |
| Ceph | Complete the Ceph guide's OSD, secure-client and cluster-health checks. |
| NFS | Run the [client and mount checks](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS.md#3-verify-access-on-every-assigned-node), requiring `vers=4.2,proto=tcp,sec=krb5p`. Verify filer encryption separately. |

**Warning:** An offline VM or container migration to a closed LUKS directory can write the disk
onto the unencrypted root filesystem, report success and remove the source. The storage's
`is_mountpoint` safeguard does not prevent this offline path. Confirm the target mount and
mapping immediately before the operation. Abort if either is missing. Unlocking later can
hide the plaintext copy beneath the mount; use the LUKS guide's recovery procedure before
starting the guest.

After the move, confirm all guest disks landed on the intended encrypted target and verify the
guest's data. Encryption of the source does not ensure encryption at the destination.

## 4. Replicate and back up encrypted guests

Use [Proxmox storage replication](https://pve.proxmox.com/pve-docs/chapter-pvesr.html) for local
ZFS storage. LUKS directories do not support `pvesr`; shared NFS does not use it.
Replication uses SSH with the same
server and client providers as migration; the receiving ZFS dataset encrypts the data under
its own encryption root. Apply section 3's
unlock check before replication and check the received volume:

```sh
zfs get encryption,encryptionroot,keystatus <target-pool/dataset/guest-volume>
```

For backups and restores, follow [Backup](../_shared/WOLFSSL-PROXMOX-FIPS-BACKUP.md). Use an
encrypted destination or PBS client-side encryption as that guide requires. Keep the PBS
address reachable from every participating node and retain encryption keys outside `/etc/pve`.
Removing a PBS storage definition deletes its local encryption-key file; preserve the key
before replacing that definition. Test a restore from another member onto its encrypted
storage before relying on a cluster-wide backup policy.

## 5. Maintain and restart the cluster

Follow [Node maintenance](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md) for APT updates.
Update and reboot one node at a time. Evacuate guests only to targets that pass section 3,
and wait for quorum and verification to recover before continuing. Keep console access for
provider or boot recovery. Restarting services or rebooting is required to activate new
libraries; installed package versions alone do not establish activation.

### Prepare a Ceph node for maintenance

For a three-node replicated RBD cluster with one OSD per host, require all members online
and full Corosync and Ceph quorum. Verify that surviving nodes have enough resources to run
the evacuated guests and meet the configured HA placement rules. Check that their required RBD
storage and networks are available. If the cluster uses HA, record placement and requested
states before changing them. Use `<resource-id>` for a resource such as `vm:100` or `ct:101`
and `<node>` for the node being updated. See the [Proxmox HA maintenance controls](https://pve.proxmox.com/pve-docs/chapter-ha-manager.html#ha_manager_node_maintenance).

```sh
pvecm status
ceph -s
ceph fsid
ceph osd dump -f json
```

Save the FSID and OSD IDs and UUIDs with the existing storage configuration. On a cluster
using HA, check placement rules, confirm eligible surviving nodes and record the HA
configuration and status. Confirm no other node is in maintenance mode. Finish active
backup and replication jobs and pause scheduled jobs for the maintenance window.

```sh
ha-manager config
ha-manager rules config
ha-manager status
```

For each HA resource that must stay down during maintenance, request `stopped` and wait for
HA and the VM or container status to show that it has stopped. Leave resources already
intended to stay down in their recorded states.

```sh
ha-manager set <resource-id> --state stopped
ha-manager status
```

After the requested stops have completed, enable node maintenance. Leave the requested
states in effect for HA resources that should remain available.

```sh
ha-manager crm-command node-maintenance enable <node>
ha-manager status
```

If you enabled maintenance mode, wait until HA reports it and all running HA workloads have
left the target. Wait for HA migrations and relocations to finish. Resolve HA errors before
continuing. Allow for container restart during relocation. Verify placement and application
access on the surviving nodes. If HA cannot place a guest elsewhere, keep the target online
until you can provide an eligible destination or take the guest down using its HA state.
[Quiesce locally managed guests](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#quiesce-locally-managed-guests).
Run `qm list` and `pct list` on the target and confirm that it runs no guests. Require
`HEALTH_OK` and clean placement groups. From the target, identify its OSD and monitor in `ceph osd tree`
and `ceph mon dump`. Use the recorded OSD number for `<osd-id>` and monitor ID for
`<mon-id>`. Check that a Ceph manager is available on a surviving node.

```sh
ceph -s
ceph osd ok-to-stop <osd-id>
ceph mon ok-to-stop <mon-id>
```

Run the applicable stop checks and confirm Corosync quorum before applying packages.
Repeat these checks immediately before reboot. Proceed when each check succeeds.
Keep any HA maintenance mode enabled across the package transaction and reboot.

### Restore HA operation

After reboot, confirm the expected kernel and complete the Ceph checks in Node maintenance.
Require Corosync and Ceph quorum, all expected OSDs up/in, the expected managers, clean
placement groups, active RBD storage and successful `wolfssl-fips-pve-verify --ceph-cluster`.
Confirm that the returning monitor has rejoined quorum and that HA resources held down
are still stopped. If you enabled maintenance mode, verify the target still reports it
from a surviving node, then clear it.

```sh
ha-manager crm-command node-maintenance disable <node>
ha-manager status
```

Wait until HA reports that the node has left maintenance mode and any return migrations
have finished. Restore each resource's recorded requested state and check that the
resources reach those states. Use `<recorded-state>` for the state recorded before maintenance.

```sh
ha-manager set <resource-id> --state <recorded-state>
ha-manager config
ha-manager status
```

Verify placement and application data before advancing to another node.

If the package transaction is interrupted or a verification step fails, leave any HA
maintenance mode enabled and keep workloads intended for downtime stopped. Follow
[package recovery](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation)
when there is a pending transaction. Complete kernel, quorum and storage verification before
restoring HA operation or updating a second member.

### Shut down the whole cluster

For a full shutdown, follow Proxmox's
[Ceph HCI shutdown sequence](https://pve.proxmox.com/pve-docs/chapter-pveceph.html#pveceph_shutdown)
when using Ceph. Before powering off any node, set each HA resource to `ignored` and wait until
`ha-manager status` shows every node's LRM `idle`; otherwise an armed HA watchdog can reset a
node when quorum is lost. For each configured resource:

```sh
ha-manager set <resource-id> --state ignored
ha-manager status
```

After a cold start, quorum can return while local encrypted storage is still locked. Complete
the ZFS or LUKS guide's unlock and mount checks before starting guests or accepting migrations.
Ceph OSDs unlock through their cluster-managed keys. For NFS, repeat its client and mount
checks before guest startup. Restore each HA resource's intended state
only after storage and cluster verification succeed; for a resource intended to run:

```sh
ha-manager set <resource-id> --state started
```
