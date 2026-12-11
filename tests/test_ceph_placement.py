"""Regression checks for the documented host-level PG gate."""

from copy import deepcopy
from pathlib import Path
import runpy

import pytest


CHECKER = Path(__file__).resolve().parents[1] / "docs/_migration/scripts/check-ceph-placement.py"


@pytest.fixture
def placement():
    check = runpy.run_path(str(CHECKER))["check"]
    responses = {
        ("osd", "dump"): {
            "epoch": 99,
            "fsid": "test-fsid",
            "osds": [{"osd": index, "up": 1, "in": 1} for index in range(6)],
            "pools": [{"pool": 1, "pool_name": "guests", "type": 1, "size": 3,
                       "min_size": 2, "crush_rule": 0, "pg_num": 1, "application_metadata": {"rbd": {}}}],
        },
        ("osd", "tree"): {"nodes": [
            {"id": -1, "type": "root", "children": [-2, -3, -4]},
            {"id": -2, "name": "one", "type": "host", "children": [0, 1]},
            {"id": -3, "name": "two", "type": "host", "children": [2, 3]},
            {"id": -4, "name": "three", "type": "host", "children": [4, 5]},
        ]},
        ("osd", "crush", "rule", "dump"): [{"rule_id": 0, "steps": [
            {"op": "take", "item": -1}, {"op": "chooseleaf_firstn", "num": 0, "type": "host"}, {"op": "emit"},
        ]}],
        ("pg", "dump", "pgs"): {"pg_ready": True, "pg_stats": [{
            "pgid": "1.0", "acting": [0, 2, 4], "state": "active+clean",
            "stat_sum": {"num_objects": 16, "num_objects_unfound": 0, "num_objects_missing_on_primary": 0,
                         "num_objects_misplaced": 0, "num_objects_degraded": 0},
        }]},
        ("health", "detail"): {"status": "HEALTH_OK", "checks": {}},
        ("quorum_status",): {"quorum_names": ["one", "two", "three"]},
        ("mgr", "dump"): {"available": True, "active_name": "two", "standbys": []},
    }
    check.__globals__["ceph"] = lambda *args: deepcopy(responses[args])
    return check, responses


def test_admits_clean_placement(placement):
    check, _ = placement
    check("one", 2, "complete")


def test_does_not_count_two_osds_on_one_host_as_two_replicas(placement):
    check, responses = placement
    responses["pg", "dump", "pgs"]["pg_stats"][0]["acting"] = [0, 2, 3]
    with pytest.raises(ValueError, match="missing distinct replicas"):
        check("one", 2, "complete")


def test_refuses_more_missing_objects_than_one_replica_explains(placement):
    check, responses = placement
    for osd in responses["osd", "dump"]["osds"][:2]:
        osd.update(up=0, **{"in": 0})
    pg = responses["pg", "dump", "pgs"]["pg_stats"][0]
    pg.update(acting=[2, 4], state="active+undersized+degraded")
    pg["stat_sum"]["num_objects_degraded"] = 16
    check("one", 2, "removed")
    pg["stat_sum"]["num_objects_degraded"] += 1
    with pytest.raises(ValueError, match="expected stable two-host placement"):
        check("one", 2, "removed")


def test_partial_host_requires_clean_redundancy_on_the_first_replacement(placement):
    check, responses = placement
    responses["osd", "dump"]["osds"][1].update(up=0, **{"in": 0})
    check("one", 2, "one-target")
    with pytest.raises(ValueError, match="expected 2 OSDs up and in"):
        check("one", 2, "complete")


def test_drained_osd_cannot_remain_in_the_acting_set(placement):
    check, responses = placement
    responses["osd", "dump"]["osds"][1]["in"] = 0
    responses["pg", "dump", "pgs"]["pg_stats"][0]["acting"] = [1, 2, 4]
    with pytest.raises(ValueError, match="acting OSD is unavailable"):
        check("one", 2, "one-target")


def test_refuses_incomplete_pg_inventory(placement):
    check, responses = placement
    responses["osd", "dump"]["pools"][0]["pg_num"] += 1
    with pytest.raises(ValueError, match="incomplete PG inventory"):
        check("one", 2, "complete")


def test_refuses_concurrent_osd_epoch_change(placement):
    check, _ = placement
    read = check.__globals__["ceph"]
    epochs = iter((99, 100))

    def changing_map(*args):
        response = read(*args)
        if args == ("osd", "dump"):
            response["epoch"] = next(epochs)
        return response

    check.__globals__["ceph"] = changing_map
    with pytest.raises(ValueError, match="OSD map changed"):
        check("one", 2, "complete")


def test_refuses_unrelated_health_errors_during_recovery(placement):
    check, responses = placement
    for osd in responses["osd", "dump"]["osds"][:2]:
        osd.update(up=0, **{"in": 0})
    responses["health", "detail"] = {"status": "HEALTH_ERR", "checks": {"OSD_FULL": {}}}
    with pytest.raises(ValueError, match="health issues beyond"):
        check("one", 2, "removed")


def test_refuses_rule_that_takes_a_subset_of_the_root(placement):
    check, responses = placement
    responses["osd", "crush", "rule", "dump"][0]["steps"][0]["item"] = -100
    with pytest.raises(ValueError, match="host CRUSH rule"):
        check("one", 2, "complete")


def test_refuses_missing_monitor_on_a_surviving_host(placement):
    check, responses = placement
    responses[("quorum_status",)]["quorum_names"] = ["one", "two"]
    with pytest.raises(ValueError, match="required monitor quorum is missing"):
        check("one", 2, "complete")


def test_checks_rebuild_capacity_on_both_devices(placement):
    check, responses = placement
    responses["osd", "dump"]["nearfull_ratio"] = 0.85
    disks = [{"id": index, "kb": 100, "kb_used": 40} for index in range(6)]
    responses["osd", "df"] = {"nodes": disks}
    check("one", 2, "complete", replacement_capacity=True)
    disks[1]["kb"] = 80
    with pytest.raises(ValueError, match="combined OSD usage exceeds"):
        check("one", 2, "complete", replacement_capacity=True)
