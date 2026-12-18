# wolfSSL FIPS for Proxmox VE — Cluster Configuration

Use this guide for new clusters made entirely of freshly prepared wolfSSL nodes, and for their
ordinary operation. Read section 1 before installing the first node. Run commands as root;
replace angle-bracket placeholders with site-specific values.

## 1. Plan the cluster

Use the [Proxmox Cluster Manager](https://pve.proxmox.com/pve-docs/chapter-pvecm.html) for network,
quorum and membership planning. Use UDP for corosync links. This profile uses the corosync
OpenSSL backend. Use a third Proxmox node when a tie-breaking vote is required.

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
   Wait until after section 2 below to initialize Ceph. Prepare each NFS client for its
   profile: [Kerberos NFS, section 1](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS.md#1-prepare-every-client)
   or, where the release notice lists it, [NFS over TLS](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS-TLS.md).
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
Use the OpenSSL crypto model in both channels.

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
local volumes, provision Kerberos NFS machine credentials, or install NFS over TLS packages
and trust. Prepare the new member as a client of the selected NFS profile before adding it
to the storage's node list. Then complete that guide's access checks on the new member
before placing guests on it or migrating guests to it.

## 3. Check storage before migrating guests

Keep Proxmox's migration type `secure`. If setting it in `/etc/pve/datacenter.cfg`, preserve
any selected migration network:

```text
migration: secure
```

Secure migration transports memory and local disks over SSH. Foundation provides the compatible
SSH implementation and keys. Both endpoints apply the managed policy when both nodes
have the qualified managed OpenSSH package. The earlier APT package set routes the
receiving server. Check SSH access in both directions after joining, updating or rotating
keys. A stock endpoint uses its own SSH implementation during a rolling conversion.
Keep `secure` selected to encrypt guest memory over the migration connection.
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
| Kerberos NFS | Run the [client and mount checks](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS.md#3-verify-access-on-every-assigned-node), requiring `vers=4.2,proto=tcp,sec=krb5p`. Verify filer encryption separately. |
| NFS over TLS | Run `wolfssl-fips-pve-nfs-tls-verify <storage>` and read known data from the export, as in [NFS over TLS](WOLFSSL-PROXMOX-FIPS-DEPLOYMENT-NFS-TLS.md#register-and-verify-storage). Verify encryption at rest on the NFS server separately. |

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
Replication uses the same managed SSH transport as secure migration. The receiving ZFS
dataset encrypts the data under its own encryption root. Apply section 3's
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

Rolling package and kernel updates support Proxmox HA for VMs and containers on qualified
three-node IPv4 Ceph RBD clusters running PVE 9.3.1 amd64 with ext4/LVM host roots.
This covers one OSD per host, and two per host when the signed release notice includes
that layout.

Service one node at a time. Start with all nodes online and full Corosync and Ceph quorum.
Finish active backup and replication jobs and pause scheduled jobs. Record the FSID,
OSD IDs and UUIDs, and storage configuration. On a two-OSD host, confirm available
capacity in case one OSD remains offline and Ceph starts backfilling its data onto the
other device.

```sh
pvecm status
ceph -s
ceph fsid
ceph osd dump -f json
```

For HA, confirm no other node is in maintenance mode. Record requested states and
placement. Check that eligible destinations have the required capacity, RBD access and
networks. [Proxmox HA maintenance controls](https://pve.proxmox.com/pve-docs/chapter-ha-manager.html#ha_manager_node_maintenance)

```sh
ha-manager config
ha-manager rules config
ha-manager status
```

Request `stopped` for each HA guest that must be shut down for maintenance. Use its HA
resource ID as `<resource-id>`, for example `vm:100` or `ct:101`. Confirm the stop in
both HA and the VM or container status before enabling maintenance mode.

```sh
ha-manager set <resource-id> --state stopped
ha-manager status
```

Leave other requested states in effect. Enable maintenance mode on the node being
serviced, using its name as `<node>`.

```sh
ha-manager crm-command node-maintenance enable <node>
ha-manager status
```

Wait for HA to report maintenance mode and finish evacuating the node. Allow for container
restart during relocation. Resolve HA errors and verify placement and application access.
If placement fails, keep the node online until an eligible destination is available or
request `stopped` and confirm the guest has shut down.
[Quiesce locally managed guests](../_shared/WOLFSSL-PROXMOX-FIPS-NODE-CONFIGURATION.md#quiesce-locally-managed-guests).
Check with `qm list` and `pct list` that the target has no running guests.

#### Check that the node can stop

Require Corosync quorum, `HEALTH_OK`, `active+clean` PGs and a Ceph manager available on a
surviving node. Use `ceph osd tree` and `ceph mon dump` to identify the target's full OSD
set and `<mon-id>`. Substitute every local OSD ID, separated by spaces, for `<osd-ids>`.
Check them together. Require the applicable checks to pass before apply and
immediately before reboot, including an enrollment or recovery reboot.

```sh
pvecm status
ceph -s
ceph osd ok-to-stop <osd-ids>
ceph mon ok-to-stop <mon-id>
```

Keep HA maintenance mode and requested stops in effect through apply and reboot.
If apply is interrupted, follow
[package recovery](../_foundation/WOLFSSL-PROXMOX-FIPS-OFFLINE.md#recover-a-failed-maintenance-operation)
before updating another node.

### Verify Ceph and restore HA

Confirm the intended kernel, full Corosync and Ceph quorum, the expected managers, all
OSDs up/in, `HEALTH_OK`, `active+clean` PGs and active RBD storage. Compare the FSID,
OSD IDs and UUIDs, and storage configuration with the recorded values. Require
`wolfssl-fips-pve-verify --ceph-cluster` to succeed before restoring HA or moving to
another node.

If you enabled maintenance mode, check from a surviving node that it is still in effect
and that held guests are stopped. Clear maintenance mode, then wait for HA to confirm
and finish any return migrations before restoring requested states.

```sh
ha-manager crm-command node-maintenance disable <node>
ha-manager status
```

For each changed resource, use its original requested state as `<recorded-state>`.
Verify that the guests reach their intended states and placements.

```sh
ha-manager set <resource-id> --state <recorded-state>
ha-manager config
ha-manager status
```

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
