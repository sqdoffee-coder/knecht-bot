#!/usr/bin/env bash
# Сборка на VM и раскатка в k3s. Запуск из Git Bash: bash deploy/deploy.sh
# Ключи берутся из .env в корне проекта и уходят только в Secret на VM.
set -euo pipefail
cd "$(dirname "$0")/.."
VM=$(sed -n 's/^DEPLOY_HOST=//p' .env | tr -d '\r')  # user@адрес
SSH="ssh -i $HOME/.ssh/homelab_key -o BatchMode=yes $VM"
K="sudo k3s kubectl"

grep -Eq '^BOT_TOKEN=.+' .env && grep -Eq '^ALLOWED_USER_ID=[0-9]+' .env || { echo ".env: нужны BOT_TOKEN и ALLOWED_USER_ID"; exit 1; }
[ -n "$VM" ] || { echo ".env: нужен DEPLOY_HOST"; exit 1; }

tar cz --exclude=__pycache__ --exclude='*.egg-info' pyproject.toml src deploy |
  $SSH 'rm -rf ~/bahn-bot-build && mkdir ~/bahn-bot-build && tar xz -C ~/bahn-bot-build'
$SSH 'cd ~/bahn-bot-build && docker build -q -t pendler:latest -f deploy/Dockerfile . && docker save pendler:latest | sudo k3s ctr images import -'
$SSH "$K create namespace bahn-bot --dry-run=client -o yaml | $K apply -f -"
tr -d '\r' < .env | $SSH "$K -n bahn-bot create secret generic bahn-bot-secrets --from-env-file=/dev/stdin --dry-run=client -o yaml | $K apply -f - >/dev/null"
$SSH "$K apply -f ~/bahn-bot-build/deploy/k8s.yaml && $K -n bahn-bot rollout restart deploy/bahn-bot && $K -n bahn-bot rollout status deploy/bahn-bot --timeout=120s"
