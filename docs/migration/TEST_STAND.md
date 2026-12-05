# Локальный тестовый стенд Rage VPN

Стенд запускается на машине пользователя `user` как отдельный Docker Compose-проект `rage-bedolaga-test`. В него входят бот, PostgreSQL и Redis. Тестовая панель Remnawave работает отдельно. Команды ниже управляют только локальным проектом.

## Запуск

Выполните из терминала пользователя `user`. Обёртка `ctl` сама вызывает `sudo docker compose`, выбирает приватный файл `~/.local/state/rage-bedolaga-test/compose.yaml` и читает `.env` из рабочего репозитория.

```bash
ctl="$HOME/.local/state/rage-bedolaga-test/ctl"
sudo -v
"$ctl" config --quiet
"$ctl" up -d --pull never --wait --wait-timeout 120
"$ctl" ps --format '{{.Service}} {{.Status}}'
curl -fsS --max-time 5 -o /dev/null -w 'bot /health %{http_code}\n' http://127.0.0.1:18080/health
```

Успешный запуск даёт статус `healthy` у `bot`, `postgres` и `redis`, а локальный `/health` возвращает HTTP 200. База `bedolaga_test` и Redis доступны внутри сети проекта. При повторном запуске подключаются прежние именованные тома, включая пользователей, подписки и историю пробных периодов. После изменения `.env` повторите команду `up`, чтобы Compose применил новые значения.

## Конфигурация выдачи

| Что нужно для запуска | Где настроено |
|---|---|
| Токен тестового Telegram-бота, API-токен тестовой панели и секрет шлюза | `BOT_TOKEN`, `REMNAWAVE_API_KEY`, `REMNAWAVE_API_STAGE_KEY` в `/home/user/Documents/rage/remnawave-bedolaga-telegram-bot/.env`. Для доступа к админке укажите `ADMIN_IDS`. Проверка `config --quiet` валидирует файл без вывода секретов. |
| Панель для ручной выдачи | В приватном Compose закреплены `REMNAWAVE_API_URL=https://panel-stage.vpnrage.ru` и `REMNAWAVE_READ_ONLY=false`. Автосинхронизация и webhook панели выключены. |
| Публичные ссылки | `RAGE_SUBSCRIPTION_ORIGIN=https://sub-stage.vpnrage.ru`. Для новых подписок бот выдаёт `https://sub-stage.vpnrage.ru/api/sub/<код>`. Секрет шлюза применяется к серверным запросам бота. |
| Пробный тариф | В сохранённой БД настроены 3 дня бесплатно, 2 устройства и группа тестовой панели. На главном экране нового пользователя доступна кнопка «🎁 Пробный доступ на 3 дн. бесплатно». Её нажатие активирует триал. |

### Проверка панели без активации триала

После запуска выполните запрос метаданных из контейнера. Он использует тот же клиент и учётные данные, что и бот. Для проверки достаточно права `system:metadata`.

```bash
"$ctl" exec -T bot python - <<'PY'
import asyncio
from app.services.remnawave_service import RemnaWaveService

async def check():
    async with RemnaWaveService().get_api_client() as api:
        metadata = await api.get_system_metadata()
        print("Remnawave", metadata["version"])

asyncio.run(check())
PY
```

При последней проверке панель вернула версию 3.4.4. Для проверки прохождения VPN-трафика потребуется подключённая тестовая нода и настроенный хост. [Проверки выдачи](TEST_PLAN.md#выдача-на-тестовой-панели)

### Сборка образа с изменениями

Compose использует локальный тег `rage-bedolaga-test-bot:stage-trial`. После изменений в рабочей ветке пересоберите тег из нужного зафиксированного коммита. Сборка требует доступа к источникам зависимостей.

```bash
cd /home/user/Documents/rage/remnawave-bedolaga-telegram-bot
git archive HEAD | sudo docker build --build-arg VCS_REF="$(git rev-parse HEAD)" -t rage-bedolaga-test-bot:stage-trial -
```

После сборки выполните команды запуска выше. Приватный каталог стенда и рабочий `.env` хранятся на этой машине вне Git. При переносе потребуется отдельно перенести конфигурацию и данные томов.

### Проверка кнопок прямой оплаты

В приватном Compose у `bot` задан явный список переменных окружения. На момент остановки параметры FreeKassa в нём отсутствовали. Рендер с двумя доступными методами можно посмотреть без шлюза в [галерее](BRAND_PREVIEW.html). Для живого сценария нужен отдельный тестовый магазин. Передайте его настройки из приватной конфигурации в сервис бота, включая `FREEKASSA_ENABLED`, `FREEKASSA_SBP_ENABLED`, `FREEKASSA_CARD_ENABLED`, параметры тестового магазина и его webhook. Проверьте, что соответствующие методы включены в настройках оплаты Bedolaga и сумма заказа попадает в их лимиты.

## Остановка с сохранением данных

```bash
ctl="$HOME/.local/state/rage-bedolaga-test/ctl"
"$ctl" stop
"$ctl" ps -a --format '{{.Service}} {{.Status}}'
```

Ожидаемый результат — три сервиса в состоянии `Exited`. После остановки порт `127.0.0.1:18080` освобождается. Контейнеры и именованные тома сохраняются для следующего запуска.
