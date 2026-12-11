#!/usr/bin/env python3
"""Check acting replica placement during a qualified Ceph host conversion."""

import argparse
from collections import Counter
import json
import subprocess
import sys


def ceph(*args):
    return json.loads(subprocess.check_output(["ceph", *args, "-f", "json"], timeout=45))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(target, per_host, stage, replacement_capacity=False):
    osdmap = ceph("osd", "dump")
    osds = {row["osd"]: row for row in osdmap["osds"]}
    tree = ceph("osd", "tree")
    host_nodes = [row for row in tree["nodes"] if row["type"] == "host"]
    roots = [row for row in tree["nodes"] if row["type"] == "root"]
    require(len(roots) == 1 and set(roots[0]["children"]) == {row["id"] for row in host_nodes},
            "expected one CRUSH root directly containing the three hosts")
    hosts = {row["name"]: row["children"] for row in host_nodes}
    owners = {osd: host for host, members in hosts.items() for osd in members}
    require(len(hosts) == 3 and target in hosts, "expected three OSD hosts including the target")
    require(sum(map(len, hosts.values())) == len(osds) and set(owners) == set(osds),
            "expected every OSD directly under exactly one CRUSH host")

    peers = set(hosts) - {target}
    clean = stage in {"complete", "one-target"}
    required_hosts = set(hosts) if clean else peers
    require(len(hosts[target]) <= per_host, f"{target}: more OSDs than expected")
    for host in required_hosts:
        if stage == "one-target" and host == target:
            require(sum(bool(osds[o]["up"] and osds[o]["in"]) for o in hosts[host]) == 1
                    and sum(bool(osds[o]["in"]) for o in hosts[host]) == 1,
                    f"{target}: expected one OSD up and in and any other OSD out")
            continue
        require(len(hosts[host]) == per_host and all(osds[o]["up"] and osds[o]["in"] for o in hosts[host]),
                f"{host}: expected {per_host} OSDs up and in")
    if stage == "removed":
        require(all(not osds[o]["up"] and not osds[o]["in"] for o in hosts[target]),
                f"{target}: a target OSD is still up or in")
    if replacement_capacity:
        require(stage == "complete", "check replacement capacity before removing an OSD")
        disk = {row["id"]: row for row in ceph("osd", "df")["nodes"]}
        for host, members in hosts.items():
            used = sum(disk[o]["kb_used"] for o in members)
            available = min(disk[o]["kb"] for o in members) * osdmap["nearfull_ratio"]
            require(used < available, f"{host}: combined OSD usage exceeds one disk's near-full threshold")
            print(f"{host}: {used} KiB used, {int(available - used)} KiB before the smaller OSD becomes near-full")

    rules = {rule["rule_id"]: rule for rule in ceph("osd", "crush", "rule", "dump")}
    pools = {str(row["pool"]): row for row in osdmap["pools"]}
    for pool in pools.values():
        steps = rules[pool["crush_rule"]]["steps"]
        require(pool["type"] == 1 and pool["size"] == 3 and pool["min_size"] == 2
                and len(steps) == 3 and steps[0]["op"] == "take"
                and steps[0]["item"] == roots[0]["id"]
                and steps[1] == {"op": "chooseleaf_firstn", "num": 0, "type": "host"}
                and steps[2]["op"] == "emit",
                f"{pool['pool_name']}: expected a replicated size 3/min_size 2 host CRUSH rule")

    pgmap = ceph("pg", "dump", "pgs")
    pg_list = pgmap["pg_stats"]
    require(pgmap["pg_ready"] and pg_list, "placement group statistics are unavailable")
    health = ceph("health", "detail")
    if clean:
        require(health["status"] == "HEALTH_OK" and not health["checks"], "Ceph health must be HEALTH_OK")
    else:
        require(health["status"] in {"HEALTH_OK", "HEALTH_WARN"} and set(health["checks"]) <= {"PG_DEGRADED"},
                "Ceph reports health issues beyond the expected replica degradation")
    per_pool = Counter()
    populated = Counter()
    for pg in pg_list:
        pgid = pg["pgid"]
        pool_id = pgid.split(".", 1)[0]
        per_pool[pool_id] += 1
        acting = pg["acting"]
        stats = pg["stat_sum"]
        states = set(pg["state"].split("+"))
        required_states = {"active", "clean"} if clean else {"active"}
        require(required_states <= states and not states & {"stale", "incomplete", "inconsistent"}
                and (not clean or states == required_states) and stats["num_objects_unfound"] == 0
                and stats["num_objects_missing_on_primary"] == 0,
                f"{pgid}: placement is not ready ({pg['state']})")
        require(all(o in osds and osds[o]["up"] and osds[o]["in"] for o in acting),
                f"{pgid}: at least one acting OSD is unavailable")
        acting_hosts = {owners[o] for o in acting}
        require(len(acting_hosts) == len(acting) and required_hosts <= acting_hosts,
                f"{pgid}: missing distinct replicas on {', '.join(sorted(required_hosts))}")
        if stage == "removed":
            require(acting_hosts == peers and states in ({"active", "undersized", "degraded"},
                                                       {"active", "undersized"})
                    and stats["num_objects_misplaced"] == 0
                    and stats["num_objects_degraded"] == stats["num_objects"],
                    f"{pgid}: expected stable two-host placement")
        if stats["num_objects"] and "rbd" in pools[pool_id]["application_metadata"]:
            populated.update(acting)

    require(per_pool == {key: row["pg_num"] for key, row in pools.items()}, "incomplete PG inventory")
    require(ceph("osd", "dump")["epoch"] == osdmap["epoch"], "OSD map changed during the check. Retry.")
    quorum = set(ceph("quorum_status")["quorum_names"])
    require(required_hosts <= quorum, f"required monitor quorum is missing on {', '.join(sorted(required_hosts))}")
    managers = ceph("mgr", "dump")
    mgr_hosts = {row["name"] for row in managers["standbys"]}
    if managers["available"]:
        mgr_hosts.add(managers["active_name"])
    require(bool(peers & mgr_hosts), "no Ceph manager available on a surviving host")
    print(f"{osdmap['fsid']} {stage}: checked {len(pg_list)} PGs")
    for host, ids in sorted(hosts.items()):
        print(f"{host}: " + ", ".join(f"osd.{o} ({populated[o]} populated RBD PGs)" for o in sorted(ids)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="CRUSH host name of the current target")
    parser.add_argument("--osds-per-host", required=True, type=int, choices=(1, 2))
    parser.add_argument("--stage", choices=("complete", "one-target", "removed"), default="complete")
    parser.add_argument("--replacement-capacity", action="store_true",
                        help="check whether each device can hold the host's current data below near-full")
    args = parser.parse_args()
    try:
        check(args.host, args.osds_per_host, args.stage, args.replacement_capacity)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        print(f"Ceph placement check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
