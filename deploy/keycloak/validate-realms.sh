#!/usr/bin/env bash
set -euo pipefail

declare -A configured_realms
for variable in KC_REALM KC_ADMIN_REALM KC_TEST_REALM KC_TEST_ADMIN_REALM; do
    realm=${!variable:-}
    if [[ -z "$realm" && "$variable" == KC_TEST_* ]]; then
        continue
    fi
    if [[ ! "$realm" =~ ^[a-z0-9][a-z0-9_-]*$ || "$realm" == master ]]; then
        echo "Invalid realm name in $variable" >&2
        exit 1
    fi
    if [[ -n "${configured_realms[$realm]:-}" ]]; then
        echo "$variable must differ from ${configured_realms[$realm]}" >&2
        exit 1
    fi
    configured_realms[$realm]=$variable
done
exec /opt/keycloak/bin/kc.sh "$@"
