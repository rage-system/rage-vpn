# Проверки и критерии приёмки

### Что выполнено на этапе 1

| Проверка | Как воспроизвести | Результат |
|---|---|---|
| Происхождение | git status --short --branch в обоих деревьях, git rev-parse HEAD, git merge-base --is-ancestor для Bedolaga, git diff --stat BASE..HEAD, file, sha256sum и pg_restore -l | Версии и контрольные суммы в [SOURCE_VERSIONS](SOURCE_VERSIONS.md). |
| Архивы и DDL | initdb в отдельном каталоге, createdb из template0; pg_restore --no-owner --no-acl --no-tablespaces --exit-on-error для обеих копий | Оба процесса завершились с кодом 0. В pg_constraint нет convalidated=false, в pg_index нет indisvalid=false. SQL-метаданные и SELECT count(*) по каждому логическому отношению — [Rage](audit/rage.md) и [Remnawave](audit/remnawave.md). |
| Цель | uv sync --frozen, Python 3.14.10; app.database.migrations.run_alembic_upgrade на пустой PostgreSQL 18.7 | Получены 0143, 140 таблиц public, триггер защиты открытого grace, 0 users. Первый запуск из временной директории без относительного пути migrations/alembic остановился при stamp; проверка повторена на **новой пустой БД** с доступным путём и завершилась успешно. |
| Деньги / связи / время | [finance.sql](audit/finance.sql), [rights.sql](audit/rights.sql), [panel_comparison.sql](audit/panel_comparison.sql) и групповые запросы по копиям. В панельном сравнении передаются только id, telegram_id, статус, дата, лимит через закрытый канал | Результаты по сущностям — в [DATABASE_MAPPING](DATABASE_MAPPING.md). 0 дублей непустого owner id; 9 548 проверенных исторических связей нашли и того же владельца, и запись панели. |
| Python UI Rage | В приватной копии git archive 649fea4, из bot/python: `uv run --frozen --with pytest --with pytest-asyncio python -m pytest -q -p no:cacheprovider tests/test_panel_menu.py tests/test_native_subscription.py tests/test_v2rayn.py tests/test_renewal_dates.py` | 21 passed. Матрица включает synthetic native/legacy URL, приоритет панели, завершение гида, даты и бессрочность. Предупреждение pytest-asyncio о будущем scope. |
| Расчёт / провайдер / формат Rage | Из копии e2e: `node --test test/referral-rewards.test.mjs test/payment-reconciliation.test.mjs test/subscription-format.test.mjs`, Node 22 | 8 passed, 0 skipped. Системный Node 18.19.1 сначала не разобрал JSON import attribute в subscription-format.mjs. Повтор на Node 22 прошёл. Внешний шлюз не участвовал. |
| Целевые контракты | `python -m pytest -q -p no:cacheprovider tests/contracts/test_remnawave_client_paths_match_spec.py tests/services/test_tariff_purchase_devices.py` в зависимостях uv.lock | 27 passed, предупреждение SQLAlchemy о declarative_base. Тест маршрутов проверяет встроенную спецификацию 3.4.3; сеть и реальная панель не участвовали. |

### Что должен доказать следующий этап

| Область | Набор входов / отказ | Критерий |
|---|---|---|
| Ограждение окружения | Переставленные архивы, неверный SHA-256, удалённый DSN, исходная БД вместо цели, лишние таблицы, повторный запуск с другими хешами | Отказ до первой записи. Внешние клиенты закрыты заглушками, нет сетевых вызовов бота, кассы, панели, почты и фоновых задач. |
| Dry-run и повтор | Полная пара снимков; пустая цель; повтор; остановка между финансовой строкой и маппингом; два параллельных запуска | Dry-run оставляет БД без изменений. Apply атомарен для группы записей. Второй запуск даёт 0 новых строк/сумм/побочных эффектов, конкурирующий запуск не применяет ту же группу. |
| Пользователи и доступ | Все UUID и Telegram ID, NULL username, заблокированный, удалённый, историческая запись без подтверждения, циклы/конфликты на искусственном примере | Двусторонний anti-join пуст для принятых строк, нет смены владельца или статуса. Для каждого исключения известна причина и точная затронутая связь. |
| Идентичность панели | Owner, main/recovery, несколько записей, отзыв, NULL и коллизия владельцев | На 3.4.4 действующий клиент сохраняет исходный short_uuid и тот же канонический URL. При неоднозначности не генерируется замена. Иной домен, /sub/<token> и зеркала не дают доступ. |
| Срок доступа | Действует только панель, только Rage, оба с разными датами, бессрочный, оба истекли; повтор на том же T | Для подтверждённого действующего права в боте сохранён точный позднейший действующий срок, отличия от панели перечислены для разбора, без суммирования или повторного продления. Сверить UTC, точность, блокировки и отозванные ключи. |
| Срок выданного места | 1 секунда, ровно сутки, сутки + 1 секунда, истёкший и бессрочный слот | От фиксированного T первые три результата — 1, 1, 2 суток; истёкший не активируется, бессрочный сохраняется, импорт не списывает деньги. Новые устройства и трафик рассчитывает штатный сервис. |
| Тариф и скидка | Первичная покупка, продление и докупка по новым тарифам; подтверждённый код по хешу, неверный ввод, истечение, исчерпанный лимит | Цена соответствует целевой конфигурации, срок и списание совпадают с котировкой, повтор не даёт второй награды. |
| Завершённые оплаты | Все provider_status=1 из business_source.payment_evidence, включая provider=freekassa; одинаковая сумма при разных внешних ID, повторный импорт | В срезе 165 уникальных ключей (source_system, provider_order_id), 4 286 600 коп. RUB. Для каждого совпадают владелец, сумма, валюта и дата. Из orders, исторических заказов FreeKassa и payment_events импортировано 0 платежей. |
| Кошелёк / вывод | 6 reward и 6 compensation, пустая история выводов сейчас; синтетически pending/paid/cancelled, отмена после резерва, изменённые реквизиты, повторное подтверждение | По каждой записи совпали баланс и право на вывод. Для данных среза сумма 410 868 коп. у 7 владельцев. Минимум СБП и возможность потратить на доступ соблюдены, резерв/возврат применяются ровно один раз. |
| Остановка и граница истории | Финальные дампы после остановки бота. Старые pending, uncertain и незаконченная доставка. Отдельно — синтетический новый webhook и его дубликат | Старые незавершённые операции не исполняются и не добавляются в историю. Новый платёж обрабатывается штатным обработчиком один раз. |
| History / trial / deep links | 586 текущих погашений и 648 иных исторических получателей; referral alias 24 символа; /start ref_, ad_, промо, старый bp:/mk:/gift:; существующий клиент и новый | Без второго триала, переназначения реферала, тихой потери скидки и ложной регистрации. Серия нажатий из цитированного сообщения проверяет владельца и давность. |
| HTTP Remnawave 3.4.4 | Восстановление панели и миграции, metadata, id, short_uuid, squads, HWID, GET/HEAD, новое продление, проверка клиента | До/после у действующего пользователя та же строка `https://sub.vpnrage.ru/api/sub/<личный код пользователя>` и те же учётные данные. Старый /sub/<token> не обслуживается как ключ. Обновление не меняет short_uuid. |
| Экран, медиа и уведомления | Все строки SCREEN_MAPPING, экономный клиент без видео, отказ custom emoji/file_id, слишком длинный caption, устаревшие сообщения, двойное нажатие, возврат | Сравнить текст с подстановками, ряды кнопок, callback/URL, срок действия FSM, тип медиа и конкретный результат. Чеки/рассылки отправляются только синтетическому получателю. |
| Telegram и администрирование | Полный путь в чате с выключенным Mini App; администратор, просмотр, поддержка, вывод | Подключение, покупка и управление работают без web_app и меню запуска Mini App. Оператор использует штатную Telegram-админку Bedolaga. Старый веб-интерфейс отсутствует, обязательные API/webhook доступны. |

На этапе 1 полный набор тестов приложений, мигратор dry-run/apply, интеграция с HTTP установленной версии панели, живые Telegram file_id, платёжный callback и контроль производительности **импорта** не проверялись. На этапе 1 самого импортера нет. Для допуска к переключению требуется отдельная репетиция на свежих копиях, нулевые необъяснённые расхождения и сверка по [утверждённым правилам](OPEN_QUESTIONS.md).

## Испытания этапа 2

Данные для unit/integration тестов синтетические. Для фикстуры postgres требуется **отдельная пустая тестовая БД**: фикстура пересоздаёт объекты. В примере stage_tests должна находиться на сокете приватного стенда. Для проверки предоставленных архивов использовать отдельную БД stage_bedolaga по [регламенту](MIGRATION_RUNBOOK.md).

```bash
createdb -h "$stage/socket" -T template0 stage_tests
export TEST_DATABASE_URL="postgresql+asyncpg:///stage_tests?host=$stage/socket"
export DATABASE_URL="$TEST_DATABASE_URL" REQUIRE_POSTGRES_TESTS=1 DEBUG=false
export BOT_TOKEN=123456789:isolated_test_token
.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/database/test_rage_import_postgres.py \
  tests/database/test_user_balance_lock_postgres.py \
  tests/database/test_telegram_tariff_renewal_atomic_postgres.py \
  tests/database/test_payment_callback_concurrency_postgres.py \
  tests/database/test_tariff_purchase_devices_postgres.py \
  tests/database/test_cabinet_renewal_operation_postgres.py \
  tests/database/test_addon_cart_purchase_postgres.py \
  tests/services/test_registration_{access,invite}_service.py \
  tests/services/test_tariff_purchase_quote.py tests/services/test_promocode_service.py \
  tests/services/test_payment_service_webhooks.py tests/services/test_backup_covers_all_payments.py \
  tests/services/panel_sync/test_{projection,writer,record_identity_user_level}.py \
  tests/handlers/test_withdrawal_group_card.py tests/handlers/test_admin_users_localization.py \
  tests/middlewares/test_invite_only_admin_recovery.py tests/cabinet/test_broadcast_audience.py \
  tests/contracts/test_remnawave_client_paths_match_spec.py tests/contracts/test_rage_panel_read_only_http.py \
  tests/test_pricing_engine.py tests/services/test_subscription_auto_purchase_service.py \
  tests/test_structure_reference_is_current.py
```

- Проверены уже зарегистрированный и новый пользователь, реферальный алиас, прежнее погашение trial, право на использование хеша промокода и разрешённые периоды скидки, штатное открытие подписки по дням, отдельное истечение мест и защита последующей покупки.
- Два сеанса PostgreSQL обработали повторный тестовый webhook. Подтверждены одно зачисление, одна транзакция, отказ для неизвестного старого заказа и некорректной суммы. Испытаны конкурентный доступ к кошельку, атомарные продления, покупка устройств, права на компенсацию, согласование резерва, отмена пользователем и отказ администратором, порог вывода.
- Проверены запреты замены панельной идентичности и изменения панели, выбор ссылки и ограничения доставки. Штатные права доступа протестированы на пользователе без привилегий и администраторе. Тесты URL сравнивают методы локального клиента с замороженными списками путей OpenAPI 3.4.3 и 3.4.4.
- На предоставленных данных отдельно проведены dry-run, apply, повтор, несовпадение отпечатка, конфликт конкурентного запуска, обрыв во время INSERT, отказ при изменённой строке и схеме и два полных заполнения чистой цели. Проверки через штатные сервисы на загруженной БД выполнены в read-only транзакции. [Результаты](MIGRATION_VALIDATION.md)

В итоговых прогонах прошли **462 теста**. Основной набор, включая PostgreSQL, локальную HTTP-заглушку и проверку справочника структуры, дал 399 passed / 59 warnings. Расчёт цены и автопокупка после пополнения дали 63 passed / 35 warnings. В числе предупреждений есть сообщения SQLAlchemy и предупреждения об AsyncMock в штатных тестах. Для старого оффера с ограничением по сроку отдельно проверено, что автопокупка погашает его только на разрешённый период. Полный набор всех тестов репозитория не запускался.
