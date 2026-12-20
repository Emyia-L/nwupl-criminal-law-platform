#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -e server.env ]; then
    (umask 077; set -C; printf 'CLASSROOM_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)" > server.env)
fi
docker compose --env-file server.env -f compose.yaml up --build -d --wait
docker compose --env-file server.env -f compose.yaml ps
