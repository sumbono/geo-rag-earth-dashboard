"""Static serving of committed land-analysis fixtures at /analysis-assets.

Task 1: the mount is public (no auth) because the map image source and the
landing card fetch these files cookie-free through the Next /api proxy.
"""


def test_frame_served(create_client):
    r = create_client.get("/analysis-assets/frames/frame_2002.webp")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/webp")


def test_unknown_asset_404(create_client):
    r = create_client.get("/analysis-assets/frames/does_not_exist.webp")
    assert r.status_code == 404
