#!/usr/bin/with-contenv bashio
# shellcheck shell=bash
set -e

args=(
    --device "$(bashio::config 'device')"
)
if [ "$(bashio::config 'log_level')" = "debug" ]; then
    args+=(--verbose)
fi

MQTT_PASSWORD="$(bashio::services mqtt 'password')"
export MQTT_PASSWORD

exec zbt2-thread-led "${args[@]}" serve \
    --listen "127.0.0.1:$(bashio::config 'listen_port')" \
    --state-file /data/state.json \
    --node-id "$(bashio::config 'node_id')" \
    --mqtt-host "$(bashio::services mqtt 'host')" \
    --mqtt-port "$(bashio::services mqtt 'port')" \
    --mqtt-username "$(bashio::services mqtt 'username')"
