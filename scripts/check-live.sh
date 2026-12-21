#!/usr/bin/env bash
# Live health gate: geo.sumbono.dev must behave as ONE stack.
set -euo pipefail
BASE="${GEO_BASE:-https://geo.sumbono.dev}"
USER="${GEO_USER:-demo}"; PASS="${GEO_PASS:-demo-pass-123}"
fail() { echo "FAIL: $*" >&2; exit 1; }

# 1) OpenAPI shape consistent 20/20 (was: alternating 10/11 paths).
# Default is 17 post-Plan-2 (/coverage + five analysis GETs); override for
# older deploys via GEO_EXPECTED_PATHS.
EXPECTED="${GEO_EXPECTED_PATHS:-17}"
for i in $(seq 1 20); do
  paths=$(curl -sf "$BASE/api/openapi.json" | python3 -c "import json,sys; print(len(json.load(sys.stdin)['paths']))")
  [ "$paths" = "$EXPECTED" ] || fail "openapi paths=$paths (expect $EXPECTED) on request $i"
done

# 2) Login once; session must validate 20/20 (was: 50% 401)
HDR=$(mktemp); curl -sf -D "$HDR" -o /dev/null -X POST "$BASE/api/auth/token" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  -d "username=$USER&password=$PASS"
ACCESS=$(sed -n 's/.*access_token=\([^;]*\).*/\1/p' "$HDR" | tr -d '\r')
[ -n "$ACCESS" ] || fail "no access_token cookie"
for i in $(seq 1 20); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -H "Cookie: access_token=$ACCESS" "$BASE/api/auth/me")
  [ "$code" = "200" ] || fail "auth/me=$code on request $i"
done

# 3) One functional search + thumb (was: random 401 on thumbs)
JSON=$(curl -sf -H "Cookie: access_token=$ACCESS" -X POST "$BASE/api/search/vector" \
  -H 'Content-Type: application/json' -d '{"query":"turquoise coastal water"}')
ID=$(printf '%s' "$JSON" | python3 -c "import json,sys; r=json.load(sys.stdin)['results']; assert r, 'no results'; print(r[0]['id'])")
code=$(curl -s -o /dev/null -w '%{http_code}' -H "Cookie: access_token=$ACCESS" "$BASE/api/thumbs/$ID")
[ "$code" = "200" ] || fail "thumb=$code"

# 4) Polygon route exists (was: 404 on half the requests).
# Body field is `polygon` (PolygonSearchRequest, search.py:178-185) — not `ring`/`query`.
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/api/search/polygon" \
  -H 'Content-Type: application/json' -d '{"polygon":[[38,21],[38.1,21],[38.1,21.1],[38,21]]}')
[ "$code" != "404" ] || fail "polygon route 404 — old stack still serving"

# 5) Analysis endpoints (Plan 2) — PUBLIC, deliberately no auth cookie:
# precomputed data must be reachable cookie-free (the map image source and
# the <video> player fetch same-origin without a session; spec D9 gated the
# page, not the data).
curl -sf "$BASE/api/analysis/meta" | python3 -c "
import json, sys
kl = json.load(sys.stdin)['known_limitations']
assert isinstance(kl, list) and kl, 'known_limitations missing/empty'
"
REGIONS=$(curl -sf "$BASE/api/analysis/regions")
RID=$(printf '%s' "$REGIONS" | python3 -c "
import json, sys
g = json.load(sys.stdin)
assert len(g['features']) == 147, f\"regions={len(g['features'])}\"
print(g['features'][0]['properties']['region_id'])
")
curl -sf "$BASE/api/analysis/ranking?year=2026&metric=mean_c" | python3 -c "
import json, sys
rows = json.load(sys.stdin)['rows']
assert len(rows) == 147, f'ranking rows={len(rows)}'
"
curl -sf "$BASE/api/analysis/series?region_id=$RID" | python3 -c "
import json, sys
points = json.load(sys.stdin)['points']
assert len(points) == 25, f'points={len(points)}'
"
curl -sf "$BASE/api/analysis/frames" | python3 -c "
import json, sys
frames = json.load(sys.stdin)['frames']
assert len(frames) == 25, f'frames={len(frames)}'
"

echo "OK: single healthy stack"
