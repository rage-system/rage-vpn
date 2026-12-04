# Исходные материалы этапа 1

| Материал | Проверенное состояние |
|---|---|
| Bedolaga | `rage-vpn/5.3.0`, HEAD до аудита `71469650876bfd3d5f779bc3a1538b3f4bbbd251`. База `64beb370e6d69b23d3b651f91033f3b72e9e1f56`, версия 5.3.0 в [pyproject.toml](../../pyproject.toml). `git merge-base --is-ancestor` вернул 0. Между базой и исходным HEAD добавлен только AGENTS.md. |
| Rage VPN | `../rage-vpn`, detached HEAD `649fea41048a80cbdb7ab08b068b5eaf78ecd629`. Обе рабочие копии чистые при входе. Пути вида `Rage: e2e/…` во всех документах относятся к этому коммиту. |
| Инструкции | [AGENTS.md](../../AGENTS.md), [CONTRIBUTING.md](../../CONTRIBUTING.md), [структура проекта](../project_structure_reference.md), [.env.example](../../.env.example), [Compose](../../docker-compose.yml), [конфигурация](../../app/config.py), [штатный bootstrap](../../app/database/migrations.py). До аудита docs/migration отсутствовал. |

| Имя архива | Байт | SHA-256 | БД / время в заголовке pg_restore¹ / записей TOC |
|---|---:|---|---|
| backup_rage.dump | 718522159 | `8f65b043bd49c355c9ebb7e0585bee2be5d7b1b34a51ff2b69a4dd1edb1b62fa` | rage / 2026-12-04 09:50:45 / 1085 |
| backup_remnawave.dump | 17182915 | `9955beff92f00f4affb2d720338d8b633402f34c453411955c4c7beb6f2befed` | remnawave / 2026-12-04 09:57:50 / 288 |

¹ Времена заголовков разнесены на 7 минут 5 секунд. Проверка с TZ=UTC и Europe/Minsk показала одинаковое время на часах и разные подписи зоны. Сам заголовок не доказывает абсолютное время снимка. Для воспроизводимых сравнений выбран явный срез 2026-12-04 09:50:45 UTC. Последний снимок native в Rage помечен 09:49:52.827716 UTC. Это два самостоятельных бэкапа без общей транзакции.

Оба архива PostgreSQL custom 1.16-0, gzip, int 4 / offset 8, сервер и pg_dump 18.4 (Debian 18.4-1.pgdg13+1). `file`, `sha256sum`, `pg_restore -l` выполнены до загрузки. Установленного системного PostgreSQL не было, Docker socket недоступен. Клиент/сервер 18.7 для Ubuntu Noble извлечены из пакетов PGDG в приватное временное дерево с проверкой SHA-256 пакетов по индексу. Кластер initdb UTF8 / C.UTF-8, Unix peer, права каталога и сокета 0700, listen_addresses пуст, лог ошибок закрыт. В обоих каталогах расширений установлено только штатное plpgsql 1.0. В Rage есть функции обслуживания разделов traffic_storage. Восстановление с `--no-owner --no-acl --no-tablespaces --exit-on-error` прошло для обеих БД. Владельцы и привилегии production этим испытанием не покрыты.

### Воспроизведение

1. Сверить хеши и имена архивов, версии и TOC. Создать новый приватный каталог и отдельный кластер PostgreSQL 18 с Unix-сокетом в нём. Все последующие клиенты направлять явно на этот сокет. Начать с пустых `audit_rage`, `audit_remnawave`, `audit_target`, созданных из template0.
2. Выполнить `pg_restore -h "$socket" -p 5432 --no-owner --no-acl --no-tablespaces --exit-on-error -d audit_rage ../backup_rage.dump` и аналогично для audit_remnawave. [SQL каталога](audit/catalog.sql) запускается через `psql -XAtq -v ON_ERROR_STOP=1`; [финансовые сверки](audit/finance.sql) и [сверки прав](audit/rights.sql) — на audit_rage. Для rights.sql передать тот же параметр asof, что ниже.
3. Для межбазовой сверки выполнить следующий конвейер из корня репозитория в bash. PGHOST должен указывать на приватный Unix-сокет этого нового кластера. В конвейере первичные ключи не попадают в вывод терминала. Получаются только счётчики.

```bash
set -eo pipefail
test -S "$PGHOST/.s.PGSQL.5432"
case "$PGHOST" in /*) ;; *) exit 1 ;; esac
export PGPORT=5432
{
  echo 'BEGIN; CREATE TEMP TABLE panel(id bigint primary key,telegram_id bigint,status text,expire_at timestamp,hwid_device_limit int); COPY panel FROM STDIN;'
  psql -XAtq -v ON_ERROR_STOP=1 -d audit_remnawave -c 'COPY (SELECT id,telegram_id,status,expire_at,hwid_device_limit FROM public.users) TO STDOUT'
  echo '\.'
  cat docs/migration/audit/panel_comparison.sql
  echo 'ROLLBACK;'
} | psql -XAtq -v ON_ERROR_STOP=1 -d audit_rage -v asof=2026-12-04T09:50:45Z
```

4. Для чистой цели использовать Python 3.14 и `uv sync --frozen --no-dev`. В окружении без production .env задать фиктивный BOT_TOKEN и `DATABASE_URL=postgresql+asyncpg:///audit_target?host=<private-socket>`. В рабочем каталоге должен разрешаться путь migrations/alembic. Вызвать `python -c 'import asyncio; from app.database.migrations import run_alembic_upgrade; asyncio.run(run_alembic_upgrade())'`. Запуск main.py не требуется. Проверены alembic_version=0143, 140 таблиц public, один триггер trg_guard_open_grace_subscription_delete, 0 пользователей.
5. Сохранить только обезличенные результаты. Остановить тестовый pg_ctl и удалить приватные восстановленные копии после проверки.

### Лицензии и происхождение

[LICENSE](../../LICENSE) содержит MIT, copyright 2025 Fr1ngg, и Commons Clause v1.0 с ограничением Sell, в том числе для платных услуг, существенная ценность которых происходит от функционала ПО. README и метаданные называют MIT. При поставке сохранить оба текста и атрибуцию. Владелец подтвердил разрешение использовать Bedolaga в условиях этого проекта. В дереве Rage нет общей LICENSE. Владелец подтвердил, что айдентика Rage принадлежит ему. Отдельные `e2e/gaming-catalog-LICENSE.txt` и `e2e/mihomo-geosite-LICENSE.txt` дают MIT с copyright V2Ray 2018–2019 на соответствующие каталоги. Лицензии этих каталогов не определяют права на остальной репозиторий. Сторонние приложения в инструкциях представлены ссылками; их бинарные файлы в проект не переносятся.

### Целевая панель

Владелец выбрал Remnawave 3.4.4 для переноса панели. Опубликованный тег — `3.4.4`, образ — `ghcr.io/remnawave/backend:3.4.4`. На репетиции записать фактический digest образа и версию из system/metadata. Исходная версия работающего сервера из дампа не установлена. [Релиз и образы](https://github.com/remnawave/backend/releases/tag/3.4.4)
