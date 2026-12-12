import json

import responses
from land_pipeline.discover import run_discover
from stac_fixtures import (
    PAGE1,
    PAGE2,
    STAC_SEARCH_FIXTURE,
    fc_body,
    register_search,
)


@responses.activate
def test_discover_writes_items_manifest(tmp_path, ksa_cfg):
    base = ksa_cfg.catalog_url

    def responder(request):
        return (200, {"Content-Type": "application/json"},
                fc_body(STAC_SEARCH_FIXTURE))

    register_search(responses, base, responder)
    out = run_discover(ksa_cfg)
    manifest = json.loads(out.read_text())
    assert manifest["catalog"] == "planetarycomputer"
    assert all("tile_id" in i and "cloud_cover" in i for i in manifest["items"])
    assert out == ksa_cfg.out_dir / "items_manifest.json"


@responses.activate
def test_discover_paginates_to_completion(ksa_cfg):
    base = ksa_cfg.catalog_url
    # next href must live on THIS test's base (PAGE1's canned next link
    # points at fixture.local, which this test does not register)
    page1 = {
        **PAGE1,
        "links": [{"rel": "next", "href": f"{base}/search?page=2",
                   "method": "GET"}],
    }

    def responder(request):
        if "page=2" in request.url:
            return (200, {"Content-Type": "application/json"}, fc_body(PAGE2))
        return (200, {"Content-Type": "application/json"}, fc_body(page1))

    register_search(responses, base, responder)
    manifest = json.loads(run_discover(ksa_cfg).read_text())
    assert len(manifest["items"]) == 3  # truncation bug would yield 2


def test_discover_from_local_catalog(tmp_path, ksa_cfg_local):
    # fixture catalog served THROUGH the mocked HTTP layer (pystac-client
    # cannot open a local directory as a STAC API): the ksa_cfg_local fixture
    # registers responses returning tests/fixtures/local_catalog/items_*.json
    # whose asset hrefs are paths to the committed scene-window COGs — stages
    # 2-4 then read those local files with zero network
    manifest = json.loads(run_discover(ksa_cfg_local).read_text())
    assert len(manifest["items"]) >= 2  # both fixture scenes present
