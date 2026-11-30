#!/usr/bin/env bash
# 初始化本机开发 Keycloak：业务 realm 接入 Mailpit 并注册绑定操作，为两个 realm 分别创建应用 client。
# 可重复执行；已存在的 client 会更新回调地址。用法：local_setup.sh [业务端 URL] [管理端 URL]
set -euo pipefail

APP_URL="${1:-http://localhost:3000}"
APP_URL="${APP_URL%/}"
ADMIN_APP_URL="${2:-http://localhost:3001}"
ADMIN_APP_URL="${ADMIN_APP_URL%/}"
REALM="dewell-local"
ADMIN_REALM="dewell-admin-local"
ADMIN_CLIENT_SECRET="freshai-admin-local-dev-secret"
CLIENT_SECRET="freshai-local-dev-secret"
KC_PORT=18280
COMPOSE=(docker compose -f local/docker-compose.testing.yml)
kc() { "${COMPOSE[@]}" exec -T keycloak /opt/keycloak/bin/kcadm.sh "$@"; }

echo "Waiting for Keycloak on 127.0.0.1:${KC_PORT} ..."
curl -sf -o /dev/null --retry 90 --retry-delay 2 --retry-all-errors --max-time 5 \
  "http://127.0.0.1:${KC_PORT}/realms/${REALM}/.well-known/openid-configuration"

kc config credentials --server http://127.0.0.1:8080 --realm master --user admin --password admin >/dev/null
echo '{"smtpServer":{"host":"mailpit","port":"1025","from":"noreply@example.com","fromDisplayName":"Local Keycloak","auth":"false","ssl":"false","starttls":"false"}}' \
  | kc update "realms/${REALM}" -f -
kc update users/profile -r "${REALM}" -f /opt/keycloak/data/user-profile.json
for action in shared-bind-email shared-bind-phone; do
  if ! kc get "authentication/required-actions/${action}" -r "${REALM}" >/dev/null 2>&1; then
    kc create authentication/register-required-action -r "${REALM}" -s providerId="${action}" -s name="${action}"
  fi
done

configure_client() {
  local realm="$1" portal="$2" app_url="$3" client_secret="$4"
  local client_json client_name client_id
  client_json=$(python3 - "$portal" "$app_url" "$client_secret" <<'CLIENT'
import json
import sys
from pathlib import Path

portal, app_url, client_secret = sys.argv[1:]
template_name = "platform-admin" if portal == "admin" else "freshai-user"
template_path = Path("deploy/keycloak/realm/clients") / f"{template_name}.json"
client = json.loads(template_path.read_text(encoding="utf-8"))
client.update(baseUrl=app_url + "/", redirectUris=[f"{app_url}/api/auth/{portal}/oidc/callback"], secret=client_secret)
if portal == "admin":
    client.update(clientId="freshai-admin", name="FreshAI admin portal")
    client["attributes"]["post.logout.redirect.uris"] = app_url + "/sign-in"
print(json.dumps(client))
CLIENT
  )
  client_name=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["clientId"])' <<<"$client_json")
  client_id=$(kc get clients -r "$realm" -q clientId="$client_name" --fields id,clientId \
    | python3 -c 'import json,sys; print(next((client["id"] for client in json.load(sys.stdin) if client["clientId"] == sys.argv[1]), ""))' "$client_name")
  if [ -n "$client_id" ]; then
    kc update "clients/${client_id}" -r "$realm" -f - <<<"$client_json"
  else
    kc create clients -r "$realm" -f - <<<"$client_json" >/dev/null
  fi
}

configure_client "$REALM" user "$APP_URL" "$CLIENT_SECRET"
configure_client "$ADMIN_REALM" admin "$ADMIN_APP_URL" "$ADMIN_CLIENT_SECRET"

cat <<INFO
Local Keycloak is ready.
  Admin console : http://127.0.0.1:${KC_PORT}/admin/  (admin / admin)
  Mail inbox    : http://127.0.0.1:8025/
  FreshAI .env  :
    USER_OIDC_ENABLED=true
    USER_OIDC_ISSUER=http://127.0.0.1:${KC_PORT}/realms/${REALM}
    USER_OIDC_CLIENT_ID=freshai
    USER_OIDC_CLIENT_SECRET=${CLIENT_SECRET}
    USER_OIDC_CALLBACK_URI=${APP_URL}/api/auth/user/oidc/callback
    ADMIN_OIDC_ENABLED=true
    ADMIN_OIDC_ISSUER=http://127.0.0.1:${KC_PORT}/realms/${ADMIN_REALM}
    ADMIN_OIDC_CLIENT_ID=freshai-admin
    ADMIN_OIDC_CLIENT_SECRET=${ADMIN_CLIENT_SECRET}
    ADMIN_OIDC_CALLBACK_URI=${ADMIN_APP_URL}/api/auth/admin/oidc/callback
INFO
