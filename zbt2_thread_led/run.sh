#!/usr/bin/with-contenv bashio
# shellcheck shell=bash
set -e

args=(
    --device "$(bashio::config 'device')"
)
if [ "$(bashio::config 'log_level')" = "debug" ]; then
    args+=(--verbose)
fi

# An external broker in the options wins over the Supervisor's MQTT service
if bashio::config.has_value 'mqtt_host'; then
    mqtt_host=$(bashio::config 'mqtt_host')
    mqtt_port=$(bashio::config 'mqtt_port' 1883)
    mqtt_username=$(bashio::config 'mqtt_username' '')
    MQTT_PASSWORD=$(bashio::config 'mqtt_password' '')
elif bashio::services.available mqtt; then
    mqtt_host=$(bashio::services mqtt 'host')
    mqtt_port=$(bashio::services mqtt 'port')
    mqtt_username=$(bashio::services mqtt 'username')
    MQTT_PASSWORD=$(bashio::services mqtt 'password')
else
    bashio::exit.nok "No MQTT broker: set mqtt_host, or install the Mosquitto app"
fi
export MQTT_PASSWORD

serve_args=(
    --listen "127.0.0.1:$(bashio::config 'listen_port')"
    --state-file /data/state.json
    --node-id "$(bashio::config 'node_id')"
    --mqtt-host "${mqtt_host}"
    --mqtt-port "${mqtt_port}"
)
if [ -n "${mqtt_username}" ]; then
    serve_args+=(--mqtt-username "${mqtt_username}")
fi

exec zbt2-thread-led "${args[@]}" serve "${serve_args[@]}"
