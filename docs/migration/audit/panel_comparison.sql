-- Запуск в audit_rage через psql. Временная таблица panel заполняется
-- SELECT id, telegram_id, status, expire_at, hwid_device_limit FROM public.users
-- из отдельной восстановленной audit_remnawave. В отчёт идут только счётчики.
WITH owners AS (
  SELECT a.user_id, a.limit_remna_user_id AS id, u.telegram_id
  FROM remna_accounts a JOIN users u ON u.id=a.user_id
)
SELECT 'Владельцы: все / без панели / другой Telegram ID / пустой Telegram ID',
       count(*), count(*) FILTER (WHERE p.id IS NULL),
       count(*) FILTER (WHERE p.telegram_id <> o.telegram_id),
       count(*) FILTER (WHERE p.id IS NOT NULL AND p.telegram_id IS NULL)
FROM owners o LEFT JOIN panel p USING(id);

SELECT 'Дубли ключа владельца: групп / строк',count(*),coalesce(sum(n),0)
FROM (SELECT count(*) n FROM remna_accounts WHERE limit_remna_user_id IS NOT NULL GROUP BY limit_remna_user_id HAVING count(*)>1) d;

SELECT 'Панель: всего / без Telegram / Telegram отсутствует в Rage / дубли непустого Telegram',
       count(*),count(*) FILTER(WHERE p.telegram_id IS NULL),
       count(*) FILTER(WHERE p.telegram_id IS NOT NULL AND u.id IS NULL),
       count(p.telegram_id)-count(DISTINCT p.telegram_id)
FROM panel p LEFT JOIN users u ON u.telegram_id=p.telegram_id;

SELECT 'Снимок native: всего / без панели / статус / срок при UTC / лимит',
 count(*),count(*) FILTER(WHERE p.id IS NULL),
 count(*) FILTER(WHERE p.id IS NOT NULL AND p.status IS DISTINCT FROM s.status),
 count(*) FILTER(WHERE p.id IS NOT NULL AND (p.expire_at AT TIME ZONE 'UTC') IS DISTINCT FROM s.expires_at),
 count(*) FILTER(WHERE p.id IS NOT NULL AND p.hwid_device_limit IS DISTINCT FROM s.device_limit)
FROM native_account_snapshots s LEFT JOIN panel p ON s.remna_user_id=p.id;

SELECT 'Право Rage и владелец панели: пар / срок различен / различен признак действующего доступа',
 count(*),count(*) FILTER(WHERE e.expires_at IS DISTINCT FROM (p.expire_at AT TIME ZONE 'UTC')),
 count(*) FILTER(WHERE (e.status='active' AND e.expires_at>:'asof'::timestamptz)
 IS DISTINCT FROM (p.status='ACTIVE' AND p.expire_at> (:'asof'::timestamptz AT TIME ZONE 'UTC')))
FROM effective_entitlements e JOIN remna_accounts a USING(user_id) JOIN panel p ON p.id=a.limit_remna_user_id;

WITH links AS (
 SELECT 'профиль' kind, d.user_id, l.remna_user_id id FROM remna_profile_links l JOIN devices d ON d.id=l.device_id
 UNION ALL SELECT 'восстановление', d.user_id, l.remna_user_id FROM remna_recovery_links l JOIN devices d ON d.id=l.device_id
)
SELECT kind, count(*),count(DISTINCT l.user_id),count(*) FILTER(WHERE p.id IS NULL),
 count(*) FILTER(WHERE p.telegram_id<>u.telegram_id), count(*) FILTER(WHERE p.id IS NOT NULL AND p.telegram_id IS NULL)
FROM links l JOIN users u ON u.id=l.user_id LEFT JOIN panel p ON p.id=l.id GROUP BY kind ORDER BY kind;

WITH claims AS (
 SELECT user_id,limit_remna_user_id AS id FROM remna_accounts
 UNION SELECT d.user_id,l.remna_user_id FROM remna_profile_links l JOIN devices d ON d.id=l.device_id
 UNION SELECT d.user_id,l.remna_user_id FROM remna_recovery_links l JOIN devices d ON d.id=l.device_id
)
SELECT 'Ключи панели: всего / несколько владельцев / без учтённой связи',
 count(*),count(*) FILTER(WHERE n>1),count(*) FILTER(WHERE n=0)
FROM (SELECT p.id,count(c.user_id) n FROM panel p LEFT JOIN claims c USING(id) GROUP BY p.id) t;

WITH access AS (
 SELECT (e.status='active' AND e.expires_at>:'asof'::timestamptz) AS in_rage,
        (p.status='ACTIVE' AND p.expire_at>(:'asof'::timestamptz AT TIME ZONE 'UTC')) AS in_panel
 FROM effective_entitlements e JOIN remna_accounts a USING(user_id) JOIN panel p ON p.id=a.limit_remna_user_id
)
SELECT 'Действующий по сроку и статусу: только Rage / только панель',
 count(*) FILTER(WHERE in_rage AND NOT in_panel),count(*) FILTER(WHERE in_panel AND NOT in_rage)
FROM access;

WITH claims AS (
 SELECT user_id,limit_remna_user_id id FROM remna_accounts WHERE limit_remna_user_id IS NOT NULL
 UNION SELECT d.user_id,l.remna_user_id FROM remna_profile_links l JOIN devices d ON d.id=l.device_id
 UNION SELECT d.user_id,l.remna_user_id FROM remna_recovery_links l JOIN devices d ON d.id=l.device_id
), verified AS (
 SELECT source_user_id user_id,unnest(verified_panel_user_ids) id FROM business_source.identities
)
SELECT 'Исторические связи: всего / нет такого владельца и профиля / нет в панели',
 count(*),count(*) FILTER(WHERE c.id IS NULL),count(*) FILTER(WHERE p.id IS NULL)
FROM verified v LEFT JOIN claims c USING(user_id,id) LEFT JOIN panel p ON p.id=v.id;
