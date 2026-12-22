import time

import pytest
from fastapi.testclient import TestClient

from mesh_graph.api.app import create_app
from mesh_graph.db import get_routes_links_between_nodes, parse_node_id, upsert_node
from mesh_graph.graph.builder import build_routes_graph, compute_route_paths

from .conftest import insert_link

NOW = int(time.time())
NODE_A = 0xAAAA0001
NODE_B = 0xBBBB0002
NODE_C = 0xCCCC0003
NODE_D = 0xDDDD0004


@pytest.fixture
def client(db):
    return TestClient(create_app(db))


def test_parse_node_id_accepts_formatted_display_string():
    assert parse_node_id("Alpha Peak (ALPK) - !aabbccdd") == 0xAABBCCDD
    assert parse_node_id("!aabbccdd") == 0xAABBCCDD


def test_api_nodes_search_query(client, db):
    upsert_node(db, nodenum=NODE_A, long_name="Alpha Peak", short_name="ALPK")
    upsert_node(db, nodenum=NODE_B, long_name="Bravo Base", short_name="BRVO")
    resp = client.get("/api/nodes?q=Alpha")
    assert resp.status_code == 200
    assert [n["nodenum"] for n in resp.json()] == [NODE_A]


def test_get_routes_links_isolates_composite_key_and_time_bounds(db):
    # Same trace_id=999, different (from_id, to_id) composite keys
    # Key 1 touches A -> C only
    insert_link(
        db, trace_id=999, from_id=NODE_A, to_id=NODE_C, link_start=NODE_A, link_end=NODE_C, ts=NOW
    )
    # Key 2 touches C -> B only (should NOT join with Key 1 across composite key!)
    insert_link(
        db, trace_id=999, from_id=NODE_C, to_id=NODE_B, link_start=NODE_C, link_end=NODE_B, ts=NOW
    )
    # Key 3 touches A -> B but outside time window
    insert_link(
        db,
        trace_id=999,
        from_id=NODE_A,
        to_id=NODE_B,
        link_start=NODE_A,
        link_end=NODE_B,
        ts=NOW - 10000,
    )
    assert get_routes_links_between_nodes(db, NODE_A, NODE_B, start_ts=NOW - 60) == []
    # Without time bound, only Key 3 should be returned
    rows = get_routes_links_between_nodes(db, NODE_A, NODE_B)
    assert len(rows) == 1
    assert (rows[0]["trace_id"], rows[0]["from_id"], rows[0]["to_id"]) == (999, NODE_A, NODE_B)


def test_compute_route_paths_and_build_routes_graph_averages_all_snrs(db):
    # Trace 1: A -> B with SNR 2.0
    insert_link(
        db,
        trace_id=101,
        from_id=NODE_A,
        to_id=NODE_B,
        link_start=NODE_A,
        link_end=NODE_B,
        snr=2.0,
        is_reply=0,
        ts=NOW,
    )
    # Trace 2: A -> B with SNR 8.0 (avg should be 5.0, not 2.0)
    insert_link(
        db,
        trace_id=102,
        from_id=NODE_A,
        to_id=NODE_B,
        link_start=NODE_A,
        link_end=NODE_B,
        snr=8.0,
        is_reply=0,
        ts=NOW,
    )
    # Trace 2 reply: B -> A with SNR -4.0
    insert_link(
        db,
        trace_id=102,
        from_id=NODE_A,
        to_id=NODE_B,
        link_start=NODE_B,
        link_end=NODE_A,
        snr=-4.0,
        is_reply=1,
        ts=NOW,
    )

    counts, snrs = compute_route_paths(db, NODE_A, NODE_B, direction="both")
    assert counts[((NODE_A, NODE_B), False)] == 2
    assert counts[((NODE_B, NODE_A), True)] == 1
    assert snrs[((NODE_A, NODE_B), False)][(NODE_A, NODE_B)] == [2.0, 8.0]

    G_both = build_routes_graph(db, NODE_A, NODE_B, direction="both")
    labels = [data["label"] for _, _, data in G_both.edges(data=True)]
    assert any("Count: 2" in lbl and "Avg SNR: 5.0 dB" in lbl for lbl in labels)
    assert any("Count: 1" in lbl and "Avg SNR: -4.0 dB" in lbl for lbl in labels)

    # min_count filters out paths with count <= min_count
    G_filtered = build_routes_graph(db, NODE_A, NODE_B, direction="both", min_count=1)
    assert G_filtered.number_of_edges() == 1

    # direction='out' only includes outbound
    G_out = build_routes_graph(db, NODE_A, NODE_B, direction="out")
    assert G_out.number_of_edges() == 1

    # from == to returns empty paths
    assert compute_route_paths(db, NODE_A, NODE_A) == ({}, {})


def test_graph_routes_endpoint(client, db):
    insert_link(
        db, trace_id=201, from_id=NODE_A, to_id=NODE_B, link_start=NODE_A, link_end=NODE_B, ts=NOW
    )
    assert client.get("/graph/routes").status_code == 400
    assert client.get("/graph/routes?from=not-a-node&to=!bbbb0002").status_code == 422
    resp = client.get(f"/graph/routes?from=!{NODE_A:08x}&to=!{NODE_B:08x}&format=svg")
    assert resp.status_code == 200
    assert b"<svg" in resp.content


def test_api_routes_max_count(client, db):
    insert_link(
        db,
        trace_id=301,
        from_id=NODE_A,
        to_id=NODE_B,
        link_start=NODE_A,
        link_end=NODE_B,
        ts=NOW,
    )
    resp = client.get(f"/api/routes_max_count?from=!{NODE_A:08x}&to=!{NODE_B:08x}")
    assert resp.status_code == 200
    assert resp.json() == {"max_frequency": 1, "total_paths": 1, "path_frequencies": [1]}

    # from == to yields empty stats
    same = client.get(f"/api/routes_max_count?from=!{NODE_A:08x}&to=!{NODE_A:08x}")
    assert same.status_code == 200
    assert same.json() == {"max_frequency": 0, "total_paths": 0, "path_frequencies": []}

    # Bad timestamp returns 422 instead of 500
    bad = client.get(f"/api/routes_max_count?from=!{NODE_A:08x}&to=!{NODE_B:08x}&start=not-a-date")
    assert bad.status_code == 422


def test_routes_page_has_no_bom(client):
    resp = client.get("/routes")
    assert resp.status_code == 200
    assert not resp.content.startswith(b"\xef\xbb\xbf")
    assert b"\xef\xbb\xbf" not in resp.content


def test_routes_page_resolves_canonical_ids_and_uses_ids_in_urls(client, db):
    upsert_node(db, nodenum=NODE_A, long_name="Alpha Peak", short_name="ALPK")
    upsert_node(db, nodenum=NODE_B, long_name="", short_name="")
    upsert_node(db, nodenum=NODE_C, long_name="Charlie", short_name="")
    resp = client.get(f"/routes?from=!{NODE_A:08x}&to=!{NODE_B:08x}")
    assert resp.status_code == 200
    assert f'fromNode: "Alpha Peak (ALPK) - !{NODE_A:08x}"' in resp.text
    assert f'toNode: "!{NODE_B:08x}"' in resp.text
    assert "() - !" not in resp.text
    assert "q.set('from', this.fromId)" in resp.text
    assert "q.set('to', this.toId)" in resp.text
    assert "u.searchParams.set('from', this.fromId)" in resp.text
    assert "u.searchParams.set('to', this.toId)" in resp.text

    resp_long_only = client.get(f"/routes?from=!{NODE_C:08x}&to={NODE_A}")
    assert resp_long_only.status_code == 200
    assert f'fromNode: "Charlie - !{NODE_C:08x}"' in resp_long_only.text
    assert f'toNode: "Alpha Peak (ALPK) - !{NODE_A:08x}"' in resp_long_only.text
    assert "() - !" not in resp_long_only.text
