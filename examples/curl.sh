#!/bin/sh
# The read-only quickstart with curl and jq: log in, list applications, print readiness score and latest decision.
#   sh examples/curl.sh
# Environment: DRI_URL (default http://127.0.0.1:8000), DRI_USER / DRI_PASSWORD (default viewer / viewer123).
set -eu

BASE="${DRI_URL:-http://127.0.0.1:8000}"
DRI_USER="${DRI_USER:-viewer}"
DRI_PASSWORD="${DRI_PASSWORD:-viewer123}"

# 1. Log in. The response is {"token": "...", "user": {"username": ..., "role": ...}}.
#    jq -n --arg builds the JSON body so quotes in the password are escaped correctly.
TOKEN=$(jq -n --arg u "$DRI_USER" --arg p "$DRI_PASSWORD" '{username: $u, password: $p}' |
    curl -fsS -X POST "$BASE/api/auth/login" -H 'Content-Type: application/json' --data-binary @- |
    jq -r '.token')
AUTH="Authorization: Bearer $TOKEN"
echo "Logged in to $BASE as $DRI_USER"

# 2. List applications: [{"id", "name", "primary", "recovery", "active_site", "readiness": {...} | null, ...}]
curl -fsS "$BASE/api/applications" -H "$AUTH" |
    jq -r '.[] | "\(.id)\t\(.name)"' |
    while IFS="$(printf '\t')" read -r id name; do
        # 3. Latest validation run for the application (null if it was never validated).
        #    .final_decision is RECOVERY_APPROVABLE, RECOVERY_BLOCKED or NO_FEASIBLE_STRATEGY.
        curl -fsS "$BASE/api/applications/$id/readiness" -H "$AUTH" |
            jq -r --arg id "$id" --arg name "$name" '
                if . == null then "[\($id)] \($name): no validation run yet"
                else "[\($id)] \($name): readiness \(.readiness.score) (\(.readiness.status)), decision \(.final_decision)"
                end'
    done

# 4. Log out (revokes the token).
curl -fsS -o /dev/null -X POST "$BASE/api/auth/logout" -H "$AUTH"
