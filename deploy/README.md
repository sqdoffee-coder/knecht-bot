# Деплой в k3s

1. Скопировать `.env.example` в `.env` и заполнить. `DEPLOY_HOST` — машина с Docker и k3s, вход по ключу `~/.ssh/homelab_key`.
2. `bash deploy/deploy.sh` — сборка на машине, Secret из `.env`, раскатка. Повторный запуск = обновление.
3. Для Mini App один раз на машине: `sudo tailscale serve --bg --https=443 http://127.0.0.1:8097`, адрес вписать в `WEBAPP_URL`. Приложение откроется только внутри Tailscale. Кнопку меню в чате бот ставит сам.

Логи: `sudo k3s kubectl -n bahn-bot logs deploy/bahn-bot`.
Бэкап: скопировать `/data/pendler.db` из пода (`kubectl exec … -- cat /data/pendler.db`), лучше когда бот не пишет.
