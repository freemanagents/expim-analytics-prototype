#!/usr/bin/env bash
# Выкладка на сервер. Образ собирается здесь и передаётся на сервер целиком:
# на сервере ничего не собирается и не скачивается.
#
#   DEPLOY_HOST=user@server ./scripts/deploy.sh
#
# На сервере должны быть Docker с Compose и обратный прокси на 127.0.0.1:3040.
set -euo pipefail

HOST="${DEPLOY_HOST:?Укажите сервер: DEPLOY_HOST=user@server}"
REMOTE_DIR="${DEPLOY_DIR:-/opt/expim-analytics}"
IMAGE="expim-analytics:prod"

cd "$(dirname "$0")/.."

echo "→ Сборка образа под linux/amd64"
docker buildx build --platform linux/amd64 -t "$IMAGE" --load .

echo "→ Передача образа на сервер"
OLD_ID="$(ssh "$HOST" "docker image inspect -f '{{.Id}}' $IMAGE 2>/dev/null || true")"
docker save "$IMAGE" | gzip | ssh "$HOST" "gunzip | docker load"

echo "→ Перезапуск контейнера"
ssh "$HOST" "mkdir -p '$REMOTE_DIR'"
scp -q docker-compose.prod.yml "$HOST:$REMOTE_DIR/docker-compose.yml"
ssh "$HOST" "cd '$REMOTE_DIR' && docker compose up -d"

# Убираем только свой прежний образ; общую очистку Docker на сервере не запускаем.
NEW_ID="$(ssh "$HOST" "docker image inspect -f '{{.Id}}' $IMAGE")"
if [ -n "$OLD_ID" ] && [ "$OLD_ID" != "$NEW_ID" ]; then
  ssh "$HOST" "docker image rm '$OLD_ID' >/dev/null 2>&1 || true"
fi

echo "→ Проверка"
for attempt in $(seq 1 20); do
  if ssh "$HOST" "curl -fsS http://127.0.0.1:3040/api/health" 2>/dev/null; then
    echo
    echo "Готово."
    exit 0
  fi
  sleep 2
done
echo "Приложение не ответило за 40 секунд: ssh $HOST 'cd $REMOTE_DIR && docker compose logs --tail 50'" >&2
exit 1
