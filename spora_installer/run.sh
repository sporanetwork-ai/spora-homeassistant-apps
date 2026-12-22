#!/usr/bin/with-contenv bashio
# shellcheck shell=sh
# (Started through with-contenv: without it the script does not get the token
#  Home Assistant gives this app, and every call below is refused.)
# Spora installer.
#
# Puts the Spora integration in place, tells the member what to do next through
# Home Assistant's own notifications, makes Spora appear as "Discovered" after
# the restart, and stops when Spora is linked. "Stopped" is this app's normal
# state: it runs only to install or update.
#
# It also starts with the machine: Home Assistant shows "Discovered" only for an
# app that is running, so without this a reboot before linking loses the card.
# Once Spora is linked, that start finds nothing to do and stops at once.
#
# Every call here stays inside this Home Assistant (the Supervisor and Home
# Assistant itself). Nothing is sent to Spora, and nothing is read from it.
SRC=/payload/spora
DEST=/homeassistant/custom_components/spora
STAGE=/homeassistant/.spora_installer
STEP_SECONDS=30
MAX_WAIT_SECONDS=86400
MAX_START_SECONDS=600

# How this app talks to Home Assistant and to the Supervisor. Both hand an app
# a local socket (the Supervisor reports an app that still uses the older way,
# over TCP with a token). The older way is kept only for a Home Assistant
# that does not offer the sockets.
core() { # <path under /api> [curl options]
  path=$1
  shift
  if [ -S "${HOMEASSISTANT_API_SOCKET:-}" ]; then
    curl -fsS -m 20 --unix-socket "$HOMEASSISTANT_API_SOCKET" -H "Content-Type: application/json" "http://localhost/api$path" "$@"
  else
    curl -fsS -m 20 -H "Authorization: Bearer ${SUPERVISOR_TOKEN:-}" -H "Content-Type: application/json" "http://supervisor/core/api$path" "$@"
  fi
}

supervisor() { # <path> [curl options]
  path=$1
  shift
  if [ -S "${SUPERVISOR_SOCKET:-}" ]; then
    curl -fsS -m 20 --unix-socket "$SUPERVISOR_SOCKET" -H "Content-Type: application/json" "http://localhost$path" "$@"
  else
    curl -fsS -m 20 -H "Authorization: Bearer ${SUPERVISOR_TOKEN:-}" -H "Content-Type: application/json" "http://supervisor$path" "$@"
  fi
}

language() {
  core /config 2>/dev/null | jq -r '.language // "en"' 2>/dev/null || echo en
}

notify() { # <title> <message>
  body=$(jq -n --arg t "$1" --arg m "$2" '{notification_id: "spora_installer", title: $t, message: $m}')
  core /services/persistent_notification/create -X POST -d "$body" >/dev/null \
    || echo "Could not create the notification."
}

# Home Assistant is up, not still starting: before that it cannot say whether it
# knows Spora or whether Spora is linked, and this app would guess wrong.
running() {
  core /config 2>/dev/null | jq -e '(.state // "RUNNING") == "RUNNING"' >/dev/null 2>&1
}

# Home Assistant started after the files were put in place: it lists Spora among
# the integrations it can set up, linked or not (it reads the folder once, at start).
known() {
  core /config/config_entries/flow_handlers 2>/dev/null | jq -e 'index("spora")' >/dev/null 2>&1
}

loaded() {
  core /config 2>/dev/null | jq -e '.components | index("spora")' >/dev/null 2>&1
}

linked() {
  core /config/config_entries/entry 2>/dev/null \
    | jq -e 'map(select(.domain == "spora")) | length > 0' >/dev/null 2>&1
}

wait_until() { # <test> [longest wait in seconds] ; false when the wait is over
  longest=${2:-$MAX_WAIT_SECONDS}
  waited=0
  until "$1"; do
    if [ "$waited" -ge "$longest" ]; then return 1; fi
    sleep "$STEP_SECONDS"
    waited=$((waited + STEP_SECONDS))
  done
}

result=$(/install_integration.sh "$SRC" "$DEST" "$STAGE") || { echo "The copy failed."; exit 1; }
echo "Spora integration: $result"
if [ -S "${HOMEASSISTANT_API_SOCKET:-}" ]; then way="its local socket"; else way="the older token way"; fi
if wait_until running "$MAX_START_SECONDS"; then
  echo "Home Assistant answers this app (through $way)."
else
  echo "Home Assistant does not answer this app yet (through $way)."
fi

case "$(language)" in
  fr*)
    INSTALLED_TITLE="Spora est installé"
    INSTALLED_TEXT="Redémarrez Home Assistant maintenant pour terminer : [Paramètres → Système](/config/system), puis le bouton d'alimentation. Après le redémarrage, Spora apparaît dans Appareils et services."
    UPDATED_TITLE="Spora a été mis à jour"
    UPDATED_TEXT="Redémarrez Home Assistant pour utiliser la nouvelle version : [Paramètres → Système](/config/system), puis le bouton d'alimentation."
    ;;
  *)
    INSTALLED_TITLE="Spora is installed"
    INSTALLED_TEXT="Restart Home Assistant now to finish: [Settings → System](/config/system), then the power button. After the restart, Spora appears under Devices & services."
    UPDATED_TITLE="Spora was updated"
    UPDATED_TEXT="Restart Home Assistant to use the new version: [Settings → System](/config/system), then the power button."
    ;;
esac

# A restart is needed whenever the files are there but Home Assistant has not
# read them – also when this app is started a second time before the restart.
if loaded || known; then
  case "$result" in
    updated*)
      notify "$UPDATED_TITLE" "$UPDATED_TEXT"
      echo "Restart Home Assistant (Settings → System) to use the new version."
      ;;
  esac
else
  notify "$INSTALLED_TITLE" "$INSTALLED_TEXT"
  echo "Now restart Home Assistant (Settings → System). This app waits for it."
fi

# Announce Spora now, before the restart. The Supervisor keeps the announcement
# and Home Assistant reads the kept ones each time it starts – by then the files
# above are in place, so Spora shows as "Discovered". (Waiting for Home Assistant
# to load Spora first would never end: it loads Spora only once it is linked.)
if linked; then
  echo "Spora is linked. This app stops here: 'Stopped' is its normal state."
  exit 0
fi
supervisor /discovery -X POST -d '{"service": "spora", "config": {"installer": true}}' >/dev/null \
  || echo "Could not announce Spora; add it from Settings → Devices & services → Add integration."

if core /config/config_entries/entry >/dev/null 2>&1; then
  echo "Waiting for Spora to be linked (after the restart: Settings → Devices & services → Discovered)."
else
  echo "This app cannot see whether Spora is linked; it will stop by itself within a day."
fi
if wait_until linked; then
  echo "Spora is linked. This app stops here: 'Stopped' is its normal state."
else
  echo "Spora is installed but not linked yet. Add it from Settings → Devices & services."
fi
