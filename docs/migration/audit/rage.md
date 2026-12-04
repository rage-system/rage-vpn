# Каталог восстановленной БД rage

Точные количества включают строки дочерних секций. Таблицы и представления могут описывать одни и те же сущности. Строковые константы в определениях скрыты. Воспроизведение — audit/catalog.sql.

### business_runtime.recovery_poller_contacts

Строк: 3722

Поля (обязательные отмечены знаком !): telegram_id bigint!, identity jsonb!, last_seen_at timestamp with time zone!

Ограничения: PRIMARY KEY (telegram_id)

Индексы: CREATE UNIQUE INDEX recovery_poller_contacts_pkey ON business_runtime.recovery_poller_contacts USING btree (telegram_id)

### business_runtime.recovery_poller_cursors

Строк: 1

Поля (обязательные отмечены знаком !): bot_id bigint!, next_update_id bigint!

Ограничения: PRIMARY KEY (bot_id)

Индексы: CREATE UNIQUE INDEX recovery_poller_cursors_pkey ON business_runtime.recovery_poller_cursors USING btree (bot_id)

### business_runtime.recovery_poller_incoming_updates

Строк: 28438

Поля (обязательные отмечены знаком !): bot_id bigint!, update_id bigint!, payload jsonb!, received_at timestamp with time zone!

Ограничения: PRIMARY KEY (bot_id, update_id)

Индексы: CREATE UNIQUE INDEX recovery_poller_incoming_updates_pkey ON business_runtime.recovery_poller_incoming_updates USING btree (bot_id, update_id)

### business_runtime.recovery_poller_receipts

Строк: 28543

Поля (обязательные отмечены знаком !): bot_id bigint!, update_id bigint!, completed_at timestamp with time zone!

Ограничения: PRIMARY KEY (bot_id, update_id)

Индексы: CREATE UNIQUE INDEX recovery_poller_receipts_pkey ON business_runtime.recovery_poller_receipts USING btree (bot_id, update_id)

### business_source.admin_promos

Строк: 14

Поля (обязательные отмечены знаком !): source_campaign_id uuid!, label text!, code_hash text!, kind text!, days integer, discount_percent integer, active boolean!, first_payment_only boolean!, max_uses integer!, per_user_limit integer!, expires_at timestamp with time zone, target_user_id uuid, marketing_monthly boolean!, allowed_days integer[], source_digest text!, imported_at timestamp with time zone!

Ограничения: CHECK ((kind = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · PRIMARY KEY (source_campaign_id) · CHECK ((source_digest ~ '…'::text))

Индексы: CREATE UNIQUE INDEX admin_promos_pkey ON business_source.admin_promos USING btree (source_campaign_id)

### business_source.chat_facts

Строк: 21922

Поля (обязательные отмечены знаком !): source_fact_key text!, source_user_id uuid!, field text!, value jsonb!, sent_at timestamp with time zone!, conflicting_versions boolean!, source_digest text!, imported_at timestamp with time zone!

Ограничения: CHECK ((field = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text]))) · PRIMARY KEY (source_fact_key) · CHECK ((source_digest ~ '…'::text)) · FOREIGN KEY (source_user_id) REFERENCES business_source.identities(source_user_id)

Индексы: CREATE INDEX business_source_chat_facts_user_idx ON business_source.chat_facts USING btree (source_user_id, field, sent_at DESC) · CREATE UNIQUE INDEX chat_facts_pkey ON business_source.chat_facts USING btree (source_fact_key)

### business_source.identities

Строк: 24330

Поля (обязательные отмечены знаком !): source_user_id uuid!, telegram_id bigint!, chat_actor_confirmed boolean!, verified_panel_user_ids integer[]!, source_digest text!, imported_at timestamp with time zone!

Ограничения: PRIMARY KEY (source_user_id) · CHECK ((source_digest ~ '…'::text)) · CHECK ((telegram_id > 0))

Индексы: CREATE INDEX business_source_identities_telegram_idx ON business_source.identities USING btree (telegram_id) · CREATE UNIQUE INDEX identities_pkey ON business_source.identities USING btree (source_user_id)

### business_source.identity_links

Строк: 15625

Поля (обязательные отмечены знаком !): source_user_id uuid!, current_user_id uuid!, linked_by text!, linked_at timestamp with time zone!, source_digest text!

Ограничения: FOREIGN KEY (current_user_id) REFERENCES public.users(id) · UNIQUE (current_user_id) · CHECK ((linked_by = ANY (ARRAY['…'::text, '…'::text]))) · PRIMARY KEY (source_user_id) · CHECK ((source_digest ~ '…'::text)) · FOREIGN KEY (source_user_id) REFERENCES business_source.identities(source_user_id)

Индексы: CREATE UNIQUE INDEX identity_links_current_user_id_key ON business_source.identity_links USING btree (current_user_id) · CREATE UNIQUE INDEX identity_links_pkey ON business_source.identity_links USING btree (source_user_id)

### business_source.order_history

Строк: 2468

Поля (обязательные отмечены знаком !): source_order_id uuid!, source_user_id uuid!, provider text!, amount_minor bigint!, currency text!, status text!, created_at timestamp with time zone!, paid_at timestamp with time zone, kind text, days integer, base_amount_minor bigint, promo_percent integer, promo_code text, source_digest text!, imported_at timestamp with time zone!

Ограничения: PRIMARY KEY (source_order_id) · CHECK ((source_digest ~ '…'::text)) · FOREIGN KEY (source_user_id) REFERENCES business_source.identities(source_user_id)

Индексы: CREATE UNIQUE INDEX order_history_pkey ON business_source.order_history USING btree (source_order_id) · CREATE INDEX rage_history_source_provider_status_idx ON business_source.order_history USING btree (source_user_id, provider, status)

### business_source.payment_evidence

Строк: 165

Поля (обязательные отмечены знаком !): source_system text!, provider_order_id text!, source_user_id uuid!, provider text!, amount_minor bigint!, currency text!, provider_status integer!, paid_at_raw text!, source_digest text!, imported_at timestamp with time zone!

Ограничения: CHECK ((amount_minor > 0)) · CHECK ((currency = '…'::text)) · CHECK (((length(paid_at_raw) >= 1) AND (length(paid_at_raw) <= 64))) · PRIMARY KEY (source_system, provider_order_id) · CHECK ((provider = '…'::text)) · CHECK (((length(provider_order_id) >= 1) AND (length(provider_order_id) <= 100))) · CHECK ((provider_status = 1)) · CHECK ((source_digest ~ '…'::text)) · CHECK ((source_system = '…'::text)) · FOREIGN KEY (source_user_id) REFERENCES business_source.identities(source_user_id)

Индексы: CREATE UNIQUE INDEX payment_evidence_pkey ON business_source.payment_evidence USING btree (source_system, provider_order_id) · CREATE INDEX payment_evidence_source_user ON business_source.payment_evidence USING btree (source_user_id)

### business_source.promo_uses

Строк: 8721

Поля (обязательные отмечены знаком !): source_fact_key text!, source_user_id uuid!, source_campaign_id uuid, source_campaign_key text, use_kind text!, observed_at timestamp with time zone!, source_digest text!, imported_at timestamp with time zone!

Ограничения: PRIMARY KEY (source_fact_key) · FOREIGN KEY (source_campaign_id) REFERENCES business_source.admin_promos(source_campaign_id) · CHECK ((source_digest ~ '…'::text)) · FOREIGN KEY (source_user_id) REFERENCES business_source.identities(source_user_id) · CHECK ((use_kind = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX promo_uses_pkey ON business_source.promo_uses USING btree (source_fact_key)

### public.account_sessions

Строк: 4

Поля (обязательные отмечены знаком !): token_hash text!, user_id uuid!, csrf_token text!, expires_at timestamp with time zone!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (token_hash) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE INDEX account_session_expiry ON public.account_sessions USING btree (expires_at) · CREATE UNIQUE INDEX account_sessions_pkey ON public.account_sessions USING btree (token_hash)

### public.account_tickets

Строк: 2

Поля (обязательные отмечены знаком !): token_hash text!, user_id uuid!, expires_at timestamp with time zone!, used_at timestamp with time zone, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (token_hash) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE INDEX account_ticket_expiry ON public.account_tickets USING btree (expires_at) · CREATE UNIQUE INDEX account_tickets_pkey ON public.account_tickets USING btree (token_hash)

### public.admin_actions

Строк: 17

Поля (обязательные отмечены знаком !): request_id uuid!, user_id uuid!, actor text!, action text!, reason text!, payload jsonb!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (request_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX admin_actions_pkey ON public.admin_actions USING btree (request_id) · CREATE INDEX admin_actions_user_time ON public.admin_actions USING btree (user_id, created_at)

### public.admin_device_seats

Строк: 2

Поля (обязательные отмечены знаком !): user_id uuid!, slot integer!, expires_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id, slot) · CHECK (((slot >= 3) AND (slot <= 10))) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX admin_device_seats_pkey ON public.admin_device_seats USING btree (user_id, slot)

### public.admin_promo_actions

Строк: 14

Поля (обязательные отмечены знаком !): request_id uuid!, promo_id uuid!, payload jsonb!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (request_id) · FOREIGN KEY (promo_id) REFERENCES public.admin_promos(id)

Индексы: CREATE UNIQUE INDEX admin_promo_actions_pkey ON public.admin_promo_actions USING btree (request_id)

### public.admin_promos

Строк: 31

Поля (обязательные отмечены знаком !): id uuid!, code_hash text!, label text!, days integer, max_uses integer!, expires_at timestamp with time zone, active boolean!, created_at timestamp with time zone!, kind text!, discount_percent integer, per_user_limit integer!, target_user_id uuid, first_payment_only boolean!, allowed_days integer[], marketing_cycle text, marketing_monthly boolean!

Ограничения: CHECK ((((kind = '…'::text) AND ((days >= 1) AND (days <= 365)) AND (days IS NOT NULL) AND (discount_percent IS NULL) AND (per_user_limit = 1)) OR ((kind = '…'::text) AND (days IS NULL) AND ((discount_percent >= 1) AND (discount_percent <= 99)) AND (discount_percent IS NOT NULL)) OR ((kind = '…'::text) AND (days IS NULL) AND (discount_percent IS NULL) AND (per_user_limit = 1) AND (NOT first_payment_only)))) · CHECK ((code_hash ~ '…'::text)) · UNIQUE (code_hash) · CHECK (((length(label) >= 2) AND (length(label) <= 64))) · CHECK (((max_uses >= 0) AND (max_uses <= 1000000))) · CHECK (((per_user_limit >= 0) AND (per_user_limit <= 1000000))) · PRIMARY KEY (id) · FOREIGN KEY (target_user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX admin_promos_code_hash_key ON public.admin_promos USING btree (code_hash) · CREATE UNIQUE INDEX admin_promos_pkey ON public.admin_promos USING btree (id) · CREATE INDEX marketing_promo_cycle ON public.admin_promos USING btree (target_user_id, marketing_cycle)

### public.admin_sessions

Строк: 22

Поля (обязательные отмечены знаком !): token_hash text!, is_public boolean!, csrf text!, expires_at timestamp with time zone!, idle_until timestamp with time zone!, remembered boolean!, auth_version text!

Ограничения: PRIMARY KEY (token_hash) · CHECK ((length(token_hash) = 64))

Индексы: CREATE INDEX admin_sessions_expiry ON public.admin_sessions USING btree (expires_at) · CREATE UNIQUE INDEX admin_sessions_pkey ON public.admin_sessions USING btree (token_hash)

### public.admin_user_analytics

Строк: 26311

Поля (обязательные отмечены знаком !): user_id uuid!, tags text[]!, reasons jsonb!, observed_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX admin_user_analytics_pkey ON public.admin_user_analytics USING btree (user_id)

### public.admin_user_settings

Строк: 2925

Поля (обязательные отмечены знаком !): user_id uuid!, user_type text!, referral_percent integer, updated_at timestamp with time zone!, tags text[]!, profile_admission_cap integer

Ограничения: PRIMARY KEY (user_id) · CHECK (((profile_admission_cap >= 1) AND (profile_admission_cap <= 2147483647))) · CHECK (((referral_percent >= 0) AND (referral_percent <= 100))) · CHECK (((cardinality(tags) <= 20) AND (array_position(tags, NULL::text) IS NULL))) · FOREIGN KEY (user_id) REFERENCES public.users(id) · CHECK ((user_type = ANY (ARRAY['…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX admin_user_settings_pkey ON public.admin_user_settings USING btree (user_id)

### public.alerts

Строк: 0

Поля (обязательные отмечены знаком !): dedup_key text!, user_id uuid, kind text!, action text!, created_at timestamp with time zone!, acknowledged_at timestamp with time zone

Ограничения: CHECK ((action = '…'::text)) · PRIMARY KEY (dedup_key) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX alerts_pkey ON public.alerts USING btree (dedup_key)

### public.assignments

Строк: 0

Поля (обязательные отмечены знаком !): user_id uuid!, region character(2)!, node_id uuid!, revision bigint!

Ограничения: FOREIGN KEY (node_id) REFERENCES public.nodes(id) · PRIMARY KEY (user_id, region) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX assignments_pkey ON public.assignments USING btree (user_id, region)

### public.audit_log

Строк: 6206

Поля (обязательные отмечены знаком !): id bigint!, actor_id text!, action text!, subject_id text!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX audit_log_pkey ON public.audit_log USING btree (id)

### public.billing_accounts

Строк: 117

Поля (обязательные отмечены знаком !): user_id uuid!, next_seat_sync_at timestamp with time zone

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX billing_accounts_pkey ON public.billing_accounts USING btree (user_id)

### public.billing_migrations

Строк: 5

Поля (обязательные отмечены знаком !): version integer!

Ограничения: PRIMARY KEY (version)

Индексы: CREATE UNIQUE INDEX billing_migrations_pkey ON public.billing_migrations USING btree (version)

### public.billing_orders

Строк: 485

Поля (обязательные отмечены знаком !): order_id uuid!, request_id uuid!, user_id uuid!, kind text!, days integer!, devices integer!, extra_slot integer, extra_expires_at timestamp with time zone, paid_at timestamp with time zone, payment_system integer, promo_id uuid, promo_percent integer, promo_code_hash text, base_amount_minor bigint

Ограничения: CHECK ((days > 0)) · CHECK (((devices >= 2) AND (devices <= 10))) · CHECK (((extra_slot >= 3) AND (extra_slot <= 10))) · CHECK ((kind = ANY (ARRAY['…'::text, '…'::text]))) · FOREIGN KEY (order_id) REFERENCES public.orders(id) · CHECK ((payment_system = ANY (ARRAY[36, 44]))) · PRIMARY KEY (order_id) · FOREIGN KEY (promo_id) REFERENCES public.admin_promos(id) · FOREIGN KEY (user_id) REFERENCES public.users(id) · UNIQUE (user_id, request_id)

Индексы: CREATE UNIQUE INDEX billing_orders_pkey ON public.billing_orders USING btree (order_id) · CREATE UNIQUE INDEX billing_orders_user_id_request_id_key ON public.billing_orders USING btree (user_id, request_id)

### public.bot_conversation

Строк: 99

Поля (обязательные отмечены знаком !): telegram_id bigint!, awaiting_promo_until timestamp with time zone!

Ограничения: PRIMARY KEY (telegram_id) · FOREIGN KEY (telegram_id) REFERENCES public.users(telegram_id)

Индексы: CREATE UNIQUE INDEX bot_conversation_pkey ON public.bot_conversation USING btree (telegram_id)

### public.bot_inbox

Строк: 8379

Поля (обязательные отмечены знаком !): bot_id bigint!, update_id bigint!, conversation bigint!, payload jsonb!, snapshot jsonb, status text!, attempts integer!, available_at timestamp with time zone!, lease_until timestamp with time zone, created_at timestamp with time zone!, completed_at timestamp with time zone, error_code text

Ограничения: PRIMARY KEY (bot_id, update_id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE INDEX bot_inbox_analytics_time ON public.bot_inbox USING btree (created_at, conversation) · CREATE INDEX bot_inbox_conversation ON public.bot_inbox USING btree (bot_id, conversation, update_id) WHERE (status = ANY (ARRAY['…'::text, '…'::text])) · CREATE INDEX bot_inbox_order ON public.bot_inbox USING btree (bot_id, update_id) WHERE (status = '…'::text) · CREATE UNIQUE INDEX bot_inbox_pkey ON public.bot_inbox USING btree (bot_id, update_id) · CREATE INDEX bot_inbox_ready ON public.bot_inbox USING btree (bot_id, available_at, update_id) WHERE (status = ANY (ARRAY['…'::text, '…'::text]))

### public.bot_messages

Строк: 40252

Поля (обязательные отмечены знаком !): telegram_id bigint!, message_id bigint!, direction text!, kind text!, body text!, sent_at timestamp with time zone!, recorded_at timestamp with time zone!

Ограничения: CHECK ((direction = ANY (ARRAY['…'::text, '…'::text]))) · PRIMARY KEY (telegram_id, message_id, direction) · FOREIGN KEY (telegram_id) REFERENCES public.users(telegram_id)

Индексы: CREATE INDEX bot_messages_analytics_time ON public.bot_messages USING btree (sent_at, telegram_id) WHERE (direction = '…'::text) · CREATE UNIQUE INDEX bot_messages_pkey ON public.bot_messages USING btree (telegram_id, message_id, direction) · CREATE INDEX bot_messages_user_time ON public.bot_messages USING btree (telegram_id, sent_at)

### public.bot_onboarding

Строк: 2078

Поля (обязательные отмечены знаком !): telegram_id bigint!, platform text, client text, started_at timestamp with time zone, watch_until timestamp with time zone, message_id bigint, next_check_at timestamp with time zone!, completed_at timestamp with time zone, completion_source text

Ограничения: CHECK ((client = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text]))) · CHECK ((completion_source = ANY (ARRAY['…'::text, '…'::text]))) · PRIMARY KEY (telegram_id) · CHECK ((platform = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (telegram_id) REFERENCES public.users(telegram_id)

Индексы: CREATE UNIQUE INDEX bot_onboarding_pkey ON public.bot_onboarding USING btree (telegram_id)

### public.bot_outbox

Строк: 123181

Поля (обязательные отмечены знаком !): bot_id bigint!, effect_key text!, chat_id bigint!, method text!, payload jsonb!, media_path text, priority integer!, status text!, attempts integer!, available_at timestamp with time zone!, lease_until timestamp with time zone, result jsonb, error_code integer, created_at timestamp with time zone!, completed_at timestamp with time zone

Ограничения: PRIMARY KEY (bot_id, effect_key) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE INDEX bot_outbox_pending_order ON public.bot_outbox USING btree (bot_id, priority, created_at) INCLUDE (available_at, chat_id, method) WHERE (status = '…'::text) · CREATE UNIQUE INDEX bot_outbox_pkey ON public.bot_outbox USING btree (bot_id, effect_key) · CREATE INDEX bot_outbox_ready ON public.bot_outbox USING btree (bot_id, priority, available_at) WHERE (status = '…'::text)

### public.bot_referral_conversation

Строк: 1

Поля (обязательные отмечены знаком !): telegram_id bigint!, state jsonb!, expires_at timestamp with time zone!

Ограничения: PRIMARY KEY (telegram_id)

Индексы: CREATE UNIQUE INDEX bot_referral_conversation_pkey ON public.bot_referral_conversation USING btree (telegram_id)

### public.bot_renewal

Строк: 2411

Поля (обязательные отмечены знаком !): telegram_id bigint!, state jsonb!, expires_at timestamp with time zone!

Ограничения: PRIMARY KEY (telegram_id) · FOREIGN KEY (telegram_id) REFERENCES public.users(telegram_id)

Индексы: CREATE UNIQUE INDEX bot_renewal_pkey ON public.bot_renewal USING btree (telegram_id)

### public.bot_send_clock

Строк: 23881

Поля (обязательные отмечены знаком !): bot_id bigint!, chat_id bigint!, next_at timestamp with time zone!

Ограничения: PRIMARY KEY (bot_id, chat_id)

Индексы: CREATE UNIQUE INDEX bot_send_clock_pkey ON public.bot_send_clock USING btree (bot_id, chat_id)

### public.broadcasts

Строк: 30

Поля (обязательные отмечены знаком !): id bigint!, created_at timestamp with time zone!, text text!, filters jsonb!, status text!, link_preview boolean!, recipient_count integer!, test_count integer!, test_sent_at timestamp with time zone, started_at timestamp with time zone, finished_at timestamp with time zone, cancelled_at timestamp with time zone, media text, button jsonb

Ограничения: PRIMARY KEY (id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX broadcasts_pkey ON public.broadcasts USING btree (id) · CREATE INDEX broadcasts_recent ON public.broadcasts USING btree (created_at DESC)

### public.business_promo_evidence

Строк: 8695

Поля (обязательные отмечены знаком !): current_user_id uuid!, source_fact_key text!, source_campaign_id uuid, kind text!, days integer, confirmation_status text!, observed_at timestamp with time zone!, source_digest text!, imported_at timestamp with time zone!

Ограничения: CHECK ((confirmation_status = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (current_user_id) REFERENCES public.users(id) · CHECK ((kind = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · PRIMARY KEY (current_user_id, source_fact_key) · CHECK ((source_digest ~ '…'::text)) · FOREIGN KEY (source_fact_key) REFERENCES business_source.promo_uses(source_fact_key)

Индексы: CREATE INDEX business_promo_evidence_group_idx ON public.business_promo_evidence USING btree (current_user_id, kind, days, confirmation_status) · CREATE UNIQUE INDEX business_promo_evidence_pkey ON public.business_promo_evidence USING btree (current_user_id, source_fact_key)

### public.checkout_attempts

Строк: 346

Поля (обязательные отмечены знаком !): id uuid!, order_id uuid!, merchant_id text!, payment_system integer!, state text!, provider_order_id text, checkout_url text, created_at timestamp with time zone!, checked_at timestamp with time zone

Ограничения: CHECK (((state <> '…'::text) OR ((provider_order_id IS NOT NULL) AND (checkout_url IS NOT NULL)))) · UNIQUE (merchant_id, provider_order_id) · FOREIGN KEY (order_id) REFERENCES public.orders(id) · CHECK ((payment_system = ANY (ARRAY[36, 44]))) · PRIMARY KEY (id) · CHECK ((state = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX checkout_attempts_merchant_id_provider_order_id_key ON public.checkout_attempts USING btree (merchant_id, provider_order_id) · CREATE INDEX checkout_attempts_order ON public.checkout_attempts USING btree (order_id, created_at DESC) · CREATE UNIQUE INDEX checkout_attempts_pkey ON public.checkout_attempts USING btree (id)

### public.checkout_visits

Строк: 268

Поля (обязательные отмечены знаком !): order_id uuid!, payment_system integer!, last_check_at timestamp with time zone, last_create_at timestamp with time zone, verified_at timestamp with time zone, visits bigint!

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · CHECK ((payment_system = ANY (ARRAY[36, 44]))) · PRIMARY KEY (order_id, payment_system) · CHECK ((visits >= 0))

Индексы: CREATE UNIQUE INDEX checkout_visits_pkey ON public.checkout_visits USING btree (order_id, payment_system)

### public.device_bonus_cohort

Строк: 24636

Поля (обязательные отмечены знаком !): user_id uuid!, campaign text!, granted_at timestamp with time zone!

Ограничения: CHECK ((campaign = '…'::text)) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX device_bonus_cohort_pkey ON public.device_bonus_cohort USING btree (user_id)

### public.device_hwids

Строк: 0

Поля (обязательные отмечены знаком !): user_id uuid!, hwid text!, device_id uuid, user_agent text, first_seen timestamp with time zone!, last_seen timestamp with time zone!

Ограничения: FOREIGN KEY (device_id) REFERENCES public.devices(id) · CHECK (((length(hwid) >= 1) AND (length(hwid) <= 128))) · PRIMARY KEY (user_id, hwid) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX device_hwids_pkey ON public.device_hwids USING btree (user_id, hwid) · CREATE INDEX device_hwids_seen ON public.device_hwids USING btree (user_id, last_seen DESC) · CREATE INDEX device_hwids_user ON public.device_hwids USING btree (user_id)

### public.devices

Строк: 11160

Поля (обязательные отмечены знаком !): id uuid!, user_id uuid!, label text!, token_hash text!, revoked_at timestamp with time zone, created_at timestamp with time zone!, last_subscription_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · UNIQUE (token_hash) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX devices_pkey ON public.devices USING btree (id) · CREATE UNIQUE INDEX devices_token_hash_key ON public.devices USING btree (token_hash) · CREATE INDEX rage_devices_user_lookup_idx ON public.devices USING btree (user_id)

### public.effective_entitlements

Строк: 1661

Поля (обязательные отмечены знаком !): user_id uuid, plan_id uuid, status text, expires_at timestamp with time zone, lifetime_tester boolean

Ограничения: —

Индексы: —

### public.entitlements

Строк: 1661

Поля (обязательные отмечены знаком !): user_id uuid!, plan_id uuid!, status text!, expires_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (plan_id) REFERENCES public.plans(id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX entitlements_pkey ON public.entitlements USING btree (user_id)

### public.freekassa_invoices

Строк: 0

Поля (обязательные отмечены знаком !): order_id uuid!, merchant_id text!, payment_system integer!, state text!, provider_order_id text, checkout_url text, created_at timestamp with time zone!

Ограничения: CHECK (((state <> '…'::text) OR ((provider_order_id IS NOT NULL) AND (checkout_url IS NOT NULL)))) · UNIQUE (merchant_id, provider_order_id) · FOREIGN KEY (order_id) REFERENCES public.orders(id) · CHECK ((payment_system = ANY (ARRAY[36, 44]))) · PRIMARY KEY (order_id) · CHECK ((state = ANY (ARRAY['…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX freekassa_invoices_merchant_id_provider_order_id_key ON public.freekassa_invoices USING btree (merchant_id, provider_order_id) · CREATE UNIQUE INDEX freekassa_invoices_pkey ON public.freekassa_invoices USING btree (order_id)

### public.freekassa_nonces

Строк: 1

Поля (обязательные отмечены знаком !): merchant_id text!, last_nonce bigint!

Ограничения: CHECK ((last_nonce > 0)) · PRIMARY KEY (merchant_id)

Индексы: CREATE UNIQUE INDEX freekassa_nonces_pkey ON public.freekassa_nonces USING btree (merchant_id)

### public.load_collection_runs

Строк: 27121

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, observed_at timestamp with time zone!, source_rows integer!, mapped_rows integer!, measured_nodes integer, expected_nodes integer

Ограничения: PRIMARY KEY (bucket)

Индексы: CREATE UNIQUE INDEX load_collection_runs_pkey ON public.load_collection_runs USING btree (bucket)

### public.load_counter_state

Строк: 334901

Поля (обязательные отмечены знаком !): device_id uuid!, node_uuid uuid!, source_day date!, total_bytes bigint!, observed_at timestamp with time zone!

Ограничения: FOREIGN KEY (device_id) REFERENCES public.devices(id) · PRIMARY KEY (device_id, node_uuid, source_day) · CHECK ((total_bytes >= 0))

Индексы: CREATE UNIQUE INDEX load_counter_state_pkey ON public.load_counter_state USING btree (device_id, node_uuid, source_day)

### public.load_intervals

Строк: 12608700

Поля (обязательные отмечены знаком !): device_id uuid!, user_id uuid!, node_uuid uuid!, source_day date!, started_at timestamp with time zone, ended_at timestamp with time zone!, bytes_delta bigint, quality text!

Ограничения: CHECK ((bytes_delta >= 0)) · CHECK ((quality = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (device_id) REFERENCES public.devices(id) · PRIMARY KEY (device_id, node_uuid, source_day, ended_at) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX load_intervals_retained_20261122_pkey ON ONLY public.load_intervals USING btree (device_id, node_uuid, source_day, ended_at) · CREATE INDEX traffic_retained_ended ON ONLY public.load_intervals USING btree (ended_at, user_id) INCLUDE (quality, bytes_delta) · CREATE INDEX traffic_retained_positive ON ONLY public.load_intervals USING btree (user_id, ended_at) WHERE ((quality = '…'::text) AND (bytes_delta > 0)) · CREATE INDEX traffic_retained_user_time ON ONLY public.load_intervals USING btree (user_id, ended_at)

### public.marketing_config

Строк: 1

Поля (обязательные отмечены знаком !): id boolean!, enabled boolean!, settings jsonb!, updated_at timestamp with time zone!

Ограничения: CHECK (id) · PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX marketing_config_pkey ON public.marketing_config USING btree (id)

### public.marketing_deliveries

Строк: 20858

Поля (обязательные отмечены знаком !): id bigint!, user_id uuid!, chain integer!, step text!, cycle text!, due_at timestamp with time zone!, created_at timestamp with time zone!, status text!, text text, buttons jsonb, sent_at timestamp with time zone, message_id bigint, attempted_at timestamp with time zone, next_attempt_at timestamp with time zone!, attempts integer!, promo_code text

Ограничения: CHECK (((chain >= 1) AND (chain <= 8))) · PRIMARY KEY (id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text]))) · UNIQUE (user_id, chain, step, cycle) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX marketing_deliveries_pkey ON public.marketing_deliveries USING btree (id) · CREATE UNIQUE INDEX marketing_deliveries_user_id_chain_step_cycle_key ON public.marketing_deliveries USING btree (user_id, chain, step, cycle) · CREATE INDEX marketing_delivery_user_time ON public.marketing_deliveries USING btree (user_id, created_at DESC)

### public.marketing_events

Строк: 36513

Поля (обязательные отмечены знаком !): id bigint!, user_id uuid!, delivery_id bigint, kind text!, value text, created_at timestamp with time zone!, dedup_key text

Ограничения: UNIQUE (dedup_key) · FOREIGN KEY (delivery_id) REFERENCES public.marketing_deliveries(id) · PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX marketing_events_dedup_key_key ON public.marketing_events USING btree (dedup_key) · CREATE UNIQUE INDEX marketing_events_pkey ON public.marketing_events USING btree (id) · CREATE INDEX marketing_events_user_time ON public.marketing_events USING btree (user_id, created_at DESC)

### public.marketing_offer_grants

Строк: 2103

Поля (обязательные отмечены знаком !): promo_id uuid!, user_id uuid!, cycle text!, offer_step text!, expires_at timestamp with time zone!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (promo_id, user_id) · FOREIGN KEY (promo_id) REFERENCES public.admin_promos(id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX marketing_offer_grants_pkey ON public.marketing_offer_grants USING btree (promo_id, user_id)

### public.marketing_subscription_cycles

Строк: 338

Поля (обязательные отмечены знаком !): user_id uuid!, expires_at timestamp with time zone!, observed_at timestamp with time zone!, renewed_at timestamp with time zone, order_id uuid, superseded_at timestamp with time zone

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (user_id, expires_at) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX marketing_subscription_cycles_pkey ON public.marketing_subscription_cycles USING btree (user_id, expires_at)

### public.marketing_users

Строк: 26282

Поля (обязательные отмечены знаком !): user_id uuid!, enrolled_at timestamp with time zone!, started_at timestamp with time zone, first_name text, promo_opt_out boolean!, bot_blocked boolean!, first_traffic_at timestamp with time zone, last_traffic_at timestamp with time zone, traffic_checked_at timestamp with time zone, last_discount_used_at timestamp with time zone, return_stopped_at timestamp with time zone, extra_trial_at timestamp with time zone, extra_trial_ends_at timestamp with time zone, support_trial_at timestamp with time zone, last_payment_at timestamp with time zone, next_scan_at timestamp with time zone!, active_chain integer, next_step text, next_due_at timestamp with time zone, trial_base_end timestamp with time zone

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX marketing_users_pkey ON public.marketing_users USING btree (user_id)

### public.native_account_snapshot_runs

Строк: 27613

Поля (обязательные отмечены знаком !): observed_at timestamp with time zone!, mapped_accounts integer!, confirmed_accounts integer!, rejected_accounts integer!

Ограничения: PRIMARY KEY (observed_at)

Индексы: CREATE UNIQUE INDEX native_account_snapshot_runs_pkey ON public.native_account_snapshot_runs USING btree (observed_at)

### public.native_account_snapshot_state

Строк: 1

Поля (обязательные отмечены знаком !): singleton boolean!, observed_at timestamp with time zone!, mapped_accounts integer!, confirmed_accounts integer!, rejected_accounts integer!

Ограничения: PRIMARY KEY (singleton) · CHECK (singleton)

Индексы: CREATE UNIQUE INDEX native_account_snapshot_state_pkey ON public.native_account_snapshot_state USING btree (singleton)

### public.native_account_snapshot_values

Строк: 14169

Поля (обязательные отмечены знаком !): user_id uuid!, remna_user_id integer!, status text!, expires_at timestamp with time zone!, device_limit integer!

Ограничения: CHECK ((device_limit >= 0)) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX native_account_snapshot_values_pkey ON public.native_account_snapshot_values USING btree (user_id)

### public.native_account_snapshots

Строк: 14169

Поля (обязательные отмечены знаком !): user_id uuid, remna_user_id integer, status text, expires_at timestamp with time zone, device_limit integer, observed_at timestamp with time zone

Ограничения: —

Индексы: —

### public.native_user_observations

Строк: 7144

Поля (обязательные отмечены знаком !): user_id uuid!, hardware_count integer!, platform text, client text, country_code text, request_at timestamp with time zone, observed_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX native_user_observations_pkey ON public.native_user_observations USING btree (user_id)

### public.new_customer_admissions

Строк: 2397

Поля (обязательные отмечены знаком !): telegram_id bigint!, admitted_at timestamp with time zone!

Ограничения: PRIMARY KEY (telegram_id) · CHECK ((telegram_id > 0))

Индексы: CREATE UNIQUE INDEX new_customer_admissions_pkey ON public.new_customer_admissions USING btree (telegram_id)

### public.nodes

Строк: 0

Поля (обязательные отмечены знаком !): id uuid!, region character(2)!, failure_domain text!, secret_reference text!, state text!, measured_capacity_mbps integer

Ограничения: CHECK ((measured_capacity_mbps > 0)) · PRIMARY KEY (id) · CHECK ((state = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX nodes_pkey ON public.nodes USING btree (id)

### public.orders

Строк: 3369

Поля (обязательные отмечены знаком !): id uuid!, user_id uuid!, plan_id uuid!, provider text!, amount_minor bigint!, currency character(3)!, duration_days integer!, status text!, created_at timestamp with time zone!

Ограничения: CHECK ((amount_minor >= 0)) · CHECK ((duration_days > 0)) · PRIMARY KEY (id) · FOREIGN KEY (plan_id) REFERENCES public.plans(id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX mock_e2e_one_order ON public.orders USING btree (user_id) WHERE (provider = '…'::text) · CREATE UNIQUE INDEX orders_pkey ON public.orders USING btree (id) · CREATE INDEX rage_orders_user_provider_status_created_idx ON public.orders USING btree (user_id, provider, status, created_at) · CREATE UNIQUE INDEX trial_one_order ON public.orders USING btree (user_id) WHERE (provider = '…'::text)

### public.outbox

Строк: 8712

Поля (обязательные отмечены знаком !): id bigint!, kind text!, payload jsonb!, created_at timestamp with time zone!, delivered_at timestamp with time zone, attempts integer!, next_attempt_at timestamp with time zone, last_error_code text

Ограничения: PRIMARY KEY (id)

Индексы: CREATE INDEX outbox_native_control_ready ON public.outbox USING btree (next_attempt_at, attempts, id) WHERE ((kind = '…'::text) AND (delivered_at IS NULL)) · CREATE UNIQUE INDEX outbox_pkey ON public.outbox USING btree (id)

### public.paid_device_seats

Строк: 74

Поля (обязательные отмечены знаком !): user_id uuid!, slot integer!, expires_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id, slot) · CHECK (((slot >= 3) AND (slot <= 10))) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX paid_device_seats_pkey ON public.paid_device_seats USING btree (user_id, slot)

### public.payment_events

Строк: 110

Поля (обязательные отмечены знаком !): provider text!, event_id text!, order_id uuid!, processed_at timestamp with time zone!

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (provider, event_id)

Индексы: CREATE UNIQUE INDEX payment_events_pkey ON public.payment_events USING btree (provider, event_id)

### public.payment_receipts

Строк: 110

Поля (обязательные отмечены знаком !): order_id uuid!, created_at timestamp with time zone!, next_attempt_at timestamp with time zone!, delivered_at timestamp with time zone, stopped_at timestamp with time zone, message_id bigint

Ограничения: CHECK ((message_id > 0)) · FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (order_id)

Индексы: CREATE UNIQUE INDEX payment_receipts_pkey ON public.payment_receipts USING btree (order_id) · CREATE INDEX pending_payment_receipts ON public.payment_receipts USING btree (next_attempt_at) WHERE ((delivered_at IS NULL) AND (stopped_at IS NULL))

### public.payment_reviews

Строк: 0

Поля (обязательные отмечены знаком !): provider text!, event_id text!, order_id uuid!, reason text!, created_at timestamp with time zone!, resolved_at timestamp with time zone

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (provider, event_id) · FOREIGN KEY (provider, event_id) REFERENCES public.payment_events(provider, event_id) · CHECK ((reason = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX payment_reviews_pkey ON public.payment_reviews USING btree (provider, event_id)

### public.payment_settings

Строк: 1

Поля (обязательные отмечены знаком !): id boolean!, commission_percent numeric(5,2)!, updated_at timestamp with time zone!

Ограничения: CHECK (((commission_percent >= (0)::numeric) AND (commission_percent <= (100)::numeric))) · CHECK (id) · PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX payment_settings_pkey ON public.payment_settings USING btree (id)

### public.plans

Строк: 8

Поля (обязательные отмечены знаком !): id uuid!, name text!, amount_minor bigint!, currency character(3)!, duration_days integer!, lte_quota_bytes bigint, device_limit integer!

Ограничения: CHECK ((amount_minor >= 0)) · CHECK (((device_limit >= 0) AND (device_limit <= 100))) · CHECK ((duration_days > 0)) · CHECK ((lte_quota_bytes >= 0)) · PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX plans_pkey ON public.plans USING btree (id)

### public.pool_assignments

Строк: 0

Поля (обязательные отмечены знаком !): identity text!, country character(2)!, node_id text!, changed_at timestamp with time zone!

Ограничения: FOREIGN KEY (identity) REFERENCES public.runtime_devices(remna_username) · PRIMARY KEY (identity, country)

Индексы: CREATE INDEX pool_assignments_node ON public.pool_assignments USING btree (node_id) · CREATE UNIQUE INDEX pool_assignments_pkey ON public.pool_assignments USING btree (identity, country)

### public.pool_capacity_requests

Строк: 0

Поля (обязательные отмечены знаком !): node_id text!, country character(2)!, reason text!, active boolean!, opened_at timestamp with time zone!, updated_at timestamp with time zone!

Ограничения: PRIMARY KEY (node_id)

Индексы: CREATE UNIQUE INDEX pool_capacity_requests_pkey ON public.pool_capacity_requests USING btree (node_id)

### public.pool_events

Строк: 0

Поля (обязательные отмечены знаком !): id bigint!, kind text!, node_id text!, country character(2)!, detail jsonb!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX pool_events_pkey ON public.pool_events USING btree (id)

### public.pool_node_state

Строк: 0

Поля (обязательные отмечены знаком !): node_id text!, state text!, failures integer!, successes integer!, hot integer!, observed_at timestamp with time zone!, metrics_at timestamp with time zone, pressure double precision, last_move_at timestamp with time zone, hot_since timestamp with time zone

Ограничения: PRIMARY KEY (node_id) · CHECK ((state = ANY (ARRAY['…'::text, '…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX pool_node_state_pkey ON public.pool_node_state USING btree (node_id)

### public.promo_attempts

Строк: 1181

Поля (обязательные отмечены знаком !): user_id uuid!, window_start timestamp with time zone!, attempts integer!

Ограничения: CHECK ((attempts >= 0)) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX promo_attempts_pkey ON public.promo_attempts USING btree (user_id)

### public.promo_exclusive_claims

Строк: 584

Поля (обязательные отмечены знаком !): user_id uuid!, exclusive_group text!, campaign_id uuid!, order_id uuid!, claimed_at timestamp with time zone!

Ограничения: FOREIGN KEY (campaign_id) REFERENCES public.admin_promos(id) · CHECK ((exclusive_group = '…'::text)) · FOREIGN KEY (order_id) REFERENCES public.orders(id) · UNIQUE (order_id) · PRIMARY KEY (user_id, exclusive_group) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX promo_exclusive_claims_order_id_key ON public.promo_exclusive_claims USING btree (order_id) · CREATE UNIQUE INDEX promo_exclusive_claims_pkey ON public.promo_exclusive_claims USING btree (user_id, exclusive_group)

### public.promo_order_requests

Строк: 27

Поля (обязательные отмечены знаком !): user_id uuid!, request_id uuid!, order_id uuid!

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (user_id, request_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX promo_order_requests_pkey ON public.promo_order_requests USING btree (user_id, request_id)

### public.promo_order_uses

Строк: 54

Поля (обязательные отмечены знаком !): order_id uuid!, promo_id uuid!, user_id uuid!, used_at timestamp with time zone, created_at timestamp with time zone!

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (order_id) · FOREIGN KEY (promo_id) REFERENCES public.admin_promos(id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE INDEX promo_order_use_count ON public.promo_order_uses USING btree (promo_id, user_id) · CREATE UNIQUE INDEX promo_order_uses_pkey ON public.promo_order_uses USING btree (order_id)

### public.promo_redemptions

Строк: 2298

Поля (обязательные отмечены знаком !): campaign text!, user_id uuid!, order_id uuid!, created_at timestamp with time zone!

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · UNIQUE (order_id) · PRIMARY KEY (campaign, user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX promo_redemptions_order_id_key ON public.promo_redemptions USING btree (order_id) · CREATE UNIQUE INDEX promo_redemptions_pkey ON public.promo_redemptions USING btree (campaign, user_id)

### public.recovery_gift_campaign_runs

Строк: 1

Поля (обязательные отмечены знаком !): campaign text!, started_at timestamp with time zone!, recipients integer!

Ограничения: PRIMARY KEY (campaign)

Индексы: CREATE UNIQUE INDEX recovery_gift_campaign_runs_pkey ON public.recovery_gift_campaign_runs USING btree (campaign)

### public.referral_accounts

Строк: 4218

Поля (обязательные отмечены знаком !): user_id uuid!, invite_code text!

Ограничения: CHECK ((invite_code ~ '…'::text)) · UNIQUE (invite_code) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX referral_accounts_invite_code_key ON public.referral_accounts USING btree (invite_code) · CREATE UNIQUE INDEX referral_accounts_pkey ON public.referral_accounts USING btree (user_id)

### public.referral_compensations

Строк: 6

Поля (обязательные отмечены знаком !): event_key text!, user_id uuid!, amount_minor bigint!, source_observed_at timestamp with time zone!, evidence_sha256 text!, approval_ref text!, created_at timestamp with time zone!

Ограничения: CHECK ((amount_minor > 0)) · UNIQUE (event_key, user_id, amount_minor) · CHECK ((evidence_sha256 ~ '…'::text)) · PRIMARY KEY (event_key) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX referral_compensations_event_key_user_id_amount_minor_key ON public.referral_compensations USING btree (event_key, user_id, amount_minor) · CREATE UNIQUE INDEX referral_compensations_pkey ON public.referral_compensations USING btree (event_key)

### public.referral_invite_aliases

Строк: 468

Поля (обязательные отмечены знаком !): invite_code text!, user_id uuid!, source_verified_at timestamp with time zone!, imported_at timestamp with time zone!

Ограничения: CHECK ((invite_code ~ '…'::text)) · PRIMARY KEY (invite_code) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX referral_invite_aliases_pkey ON public.referral_invite_aliases USING btree (invite_code) · CREATE INDEX referral_invite_aliases_user_id ON public.referral_invite_aliases USING btree (user_id)

### public.referral_ledger

Строк: 12

Поля (обязательные отмечены знаком !): id bigint!, user_id uuid!, amount_minor bigint!, kind text!, order_id uuid, withdrawal_id uuid, created_at timestamp with time zone!, reward_percent integer, commission_percent numeric(5,2), referral_base_minor bigint, compensation_key text

Ограничения: CHECK ((amount_minor <> 0)) · CHECK ((((kind = ANY (ARRAY['…'::text, '…'::text, '…'::text])) AND (amount_minor > 0)) OR ((kind = ANY (ARRAY['…'::text, '…'::text, '…'::text])) AND (amount_minor < 0)))) · CHECK ((((kind = ANY (ARRAY['…'::text, '…'::text, '…'::text])) AND (order_id IS NOT NULL) AND (withdrawal_id IS NULL) AND (compensation_key IS NULL)) OR ((kind = ANY (ARRAY['…'::text, '…'::text])) AND (withdrawal_id IS NOT NULL) AND (order_id IS NULL) AND (compensation_key IS NULL)) OR ((kind = '…'::text) AND (compensation_key IS NOT NULL) AND (order_id IS NULL) AND (withdrawal_id IS NULL)))) · CHECK (((commission_percent >= (0)::numeric) AND (commission_percent <= (100)::numeric))) · FOREIGN KEY (compensation_key, user_id, amount_minor) REFERENCES public.referral_compensations(event_key, user_id, amount_minor) · CHECK ((kind = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (order_id) REFERENCES public.orders(id) · PRIMARY KEY (id) · CHECK ((referral_base_minor >= 0)) · CHECK (((reward_percent >= 0) AND (reward_percent <= 100))) · FOREIGN KEY (user_id) REFERENCES public.users(id) · FOREIGN KEY (withdrawal_id) REFERENCES public.referral_withdrawals(id)

Индексы: CREATE UNIQUE INDEX one_order_ledger_entry ON public.referral_ledger USING btree (kind, order_id) WHERE (order_id IS NOT NULL) · CREATE UNIQUE INDEX one_referral_compensation ON public.referral_ledger USING btree (compensation_key) WHERE (compensation_key IS NOT NULL) · CREATE UNIQUE INDEX one_withdrawal_ledger_entry ON public.referral_ledger USING btree (kind, withdrawal_id) WHERE (withdrawal_id IS NOT NULL) · CREATE UNIQUE INDEX referral_ledger_pkey ON public.referral_ledger USING btree (id) · CREATE INDEX referral_ledger_user ON public.referral_ledger USING btree (user_id, id)

### public.referral_payout_details

Строк: 0

Поля (обязательные отмечены знаком !): user_id uuid!, method text!, phone text!, bank text!, revision uuid!, updated_at timestamp with time zone!

Ограничения: CHECK (((length(bank) >= 2) AND (length(bank) <= 80))) · CHECK ((method = '…'::text)) · CHECK ((phone ~ '…'::text)) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX referral_payout_details_pkey ON public.referral_payout_details USING btree (user_id)

### public.referral_registrations

Строк: 10516

Поля (обязательные отмечены знаком !): user_id uuid!, inviter_id uuid, created_at timestamp with time zone!

Ограничения: CHECK ((user_id <> inviter_id)) · FOREIGN KEY (inviter_id) REFERENCES public.users(id) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX referral_registrations_pkey ON public.referral_registrations USING btree (user_id)

### public.referral_withdrawals

Строк: 0

Поля (обязательные отмечены знаком !): id uuid!, user_id uuid!, request_id uuid!, amount_minor bigint!, status text!, created_at timestamp with time zone!, resolved_at timestamp with time zone, payout_phone text, payout_bank text, payout_revision uuid

Ограничения: CHECK ((amount_minor >= 200000)) · PRIMARY KEY (id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (user_id) REFERENCES public.users(id) · UNIQUE (user_id, request_id)

Индексы: CREATE UNIQUE INDEX one_pending_referral_withdrawal ON public.referral_withdrawals USING btree (user_id) WHERE (status = '…'::text) · CREATE UNIQUE INDEX referral_withdrawals_pkey ON public.referral_withdrawals USING btree (id) · CREATE UNIQUE INDEX referral_withdrawals_user_id_request_id_key ON public.referral_withdrawals USING btree (user_id, request_id)

### public.remna_access_commands

Строк: 6496

Поля (обязательные отмечены знаком !): id uuid!, event_key text!, user_id uuid!, remna_user_id integer!, intent jsonb!, state text!, before_state jsonb, target_patch jsonb, created_at timestamp with time zone!, completed_at timestamp with time zone, sequence bigint!

Ограничения: CHECK (((before_state IS NULL) = (target_patch IS NULL))) · CHECK (((state = '…'::text) OR (target_patch IS NOT NULL))) · CHECK (((state = '…'::text) = (completed_at IS NOT NULL))) · CHECK (((length(event_key) >= 1) AND (length(event_key) <= 200))) · UNIQUE (event_key) · CHECK ((jsonb_typeof(intent) = '…'::text)) · PRIMARY KEY (id) · CHECK ((remna_user_id > 0)) · CHECK ((state = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (user_id) REFERENCES public.remna_accounts(user_id)

Индексы: CREATE UNIQUE INDEX remna_access_commands_event_key_key ON public.remna_access_commands USING btree (event_key) · CREATE INDEX remna_access_commands_pending ON public.remna_access_commands USING btree (sequence) WHERE (state = ANY (ARRAY['…'::text, '…'::text])) · CREATE UNIQUE INDEX remna_access_commands_pkey ON public.remna_access_commands USING btree (id) · CREATE UNIQUE INDEX remna_access_commands_sequence ON public.remna_access_commands USING btree (sequence)

### public.remna_access_events

Строк: 3038

Поля (обязательные отмечены знаком !): id uuid!, sequence bigint!, event_key text!, user_id uuid!, payload jsonb!, state text!, created_at timestamp with time zone!, completed_at timestamp with time zone, delivery_context jsonb

Ограничения: CHECK (((state = '…'::text) = (completed_at IS NOT NULL))) · CHECK (((delivery_context IS NULL) OR (jsonb_typeof(delivery_context) = '…'::text))) · CHECK (((length(event_key) >= 1) AND (length(event_key) <= 150))) · UNIQUE (event_key) · CHECK ((jsonb_typeof(payload) = '…'::text)) · PRIMARY KEY (id) · UNIQUE (sequence) · CHECK ((state = ANY (ARRAY['…'::text, '…'::text, '…'::text, '…'::text]))) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX remna_access_events_event_key_key ON public.remna_access_events USING btree (event_key) · CREATE INDEX remna_access_events_pending ON public.remna_access_events USING btree (sequence) WHERE (state = ANY (ARRAY['…'::text, '…'::text])) · CREATE UNIQUE INDEX remna_access_events_pkey ON public.remna_access_events USING btree (id) · CREATE UNIQUE INDEX remna_access_events_sequence_key ON public.remna_access_events USING btree (sequence)

### public.remna_accounts

Строк: 14175

Поля (обязательные отмечены знаком !): user_id uuid!, limit_remna_user_id integer, writer text!, activated_at timestamp with time zone, control_kind text!

Ограничения: CHECK (((writer = '…'::text) = (activated_at IS NOT NULL))) · CHECK ((control_kind = ANY (ARRAY['…'::text, '…'::text]))) · CHECK ((limit_remna_user_id > 0)) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) · CHECK ((writer = ANY (ARRAY['…'::text, '…'::text])))

Индексы: CREATE UNIQUE INDEX remna_accounts_control_identity ON public.remna_accounts USING btree (limit_remna_user_id) WHERE (limit_remna_user_id IS NOT NULL) · CREATE UNIQUE INDEX remna_accounts_pkey ON public.remna_accounts USING btree (user_id)

### public.remna_capacity_delivery

Строк: 2451

Поля (обязательные отмечены знаком !): user_id uuid!, confirmed_limit integer!, managed_slots integer[]!, last_event_id uuid, updated_at timestamp with time zone!

Ограничения: CHECK ((confirmed_limit >= 0)) · FOREIGN KEY (last_event_id) REFERENCES public.remna_access_events(id) · CHECK ((managed_slots <@ ARRAY[3, 4, 5, 6, 7, 8, 9, 10])) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.remna_accounts(user_id)

Индексы: CREATE UNIQUE INDEX remna_capacity_delivery_pkey ON public.remna_capacity_delivery USING btree (user_id)

### public.remna_control_delivery

Строк: 14170

Поля (обязательные отмечены знаком !): user_id uuid!, control_state jsonb!, updated_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.remna_accounts(user_id)

Индексы: CREATE UNIQUE INDEX remna_control_delivery_pkey ON public.remna_control_delivery USING btree (user_id)

### public.remna_event_commands

Строк: 6492

Поля (обязательные отмечены знаком !): event_id uuid!, command_id uuid!

Ограничения: FOREIGN KEY (command_id) REFERENCES public.remna_access_commands(id) · UNIQUE (command_id) · FOREIGN KEY (event_id) REFERENCES public.remna_access_events(id) · PRIMARY KEY (event_id, command_id)

Индексы: CREATE UNIQUE INDEX remna_event_commands_command_id_key ON public.remna_event_commands USING btree (command_id) · CREATE UNIQUE INDEX remna_event_commands_pkey ON public.remna_event_commands USING btree (event_id, command_id)

### public.remna_profile_delivery

Строк: 11313

Поля (обязательные отмечены знаком !): remna_user_id integer!, user_id uuid!, profile_state jsonb!, held_state jsonb, prepared jsonb, updated_at timestamp with time zone!

Ограничения: PRIMARY KEY (remna_user_id) · FOREIGN KEY (user_id) REFERENCES public.remna_accounts(user_id)

Индексы: CREATE UNIQUE INDEX remna_profile_delivery_pkey ON public.remna_profile_delivery USING btree (remna_user_id)

### public.remna_profile_links

Строк: 11160

Поля (обязательные отмечены знаком !): device_id uuid!, remna_user_id integer!

Ограничения: FOREIGN KEY (device_id) REFERENCES public.devices(id) · PRIMARY KEY (device_id) · CHECK ((remna_user_id > 0)) · UNIQUE (remna_user_id)

Индексы: CREATE UNIQUE INDEX remna_profile_links_pkey ON public.remna_profile_links USING btree (device_id) · CREATE UNIQUE INDEX remna_profile_links_remna_user_id_key ON public.remna_profile_links USING btree (remna_user_id)

### public.remna_recovery_links

Строк: 1484

Поля (обязательные отмечены знаком !): device_id uuid!, remna_user_id integer!

Ограничения: FOREIGN KEY (device_id) REFERENCES public.devices(id) · PRIMARY KEY (device_id) · CHECK ((remna_user_id > 0)) · UNIQUE (remna_user_id)

Индексы: CREATE UNIQUE INDEX remna_recovery_links_pkey ON public.remna_recovery_links USING btree (device_id) · CREATE UNIQUE INDEX remna_recovery_links_remna_user_id_key ON public.remna_recovery_links USING btree (remna_user_id)

### public.restored_customer_admissions

Строк: 8512

Поля (обязательные отмечены знаком !): telegram_id bigint!, user_id uuid!, panel_user_ids integer[]!, profile_limit_baseline jsonb!, source_checked_at timestamp with time zone!, ready boolean!, synchronization_enabled boolean!, delivery_enabled boolean!, staged_at timestamp with time zone!

Ограничения: CHECK (((NOT synchronization_enabled) OR ready)) · CHECK (((NOT delivery_enabled) OR (ready AND synchronization_enabled))) · CHECK ((cardinality(panel_user_ids) > 0)) · PRIMARY KEY (telegram_id) · CHECK (((jsonb_typeof(profile_limit_baseline) = '…'::text) AND (profile_limit_baseline <> '…'::jsonb))) · CHECK ((telegram_id > 0)) · UNIQUE (user_id) · FOREIGN KEY (user_id, telegram_id) REFERENCES public.users(id, telegram_id)

Индексы: CREATE UNIQUE INDEX restored_customer_admissions_pkey ON public.restored_customer_admissions USING btree (telegram_id) · CREATE INDEX restored_customer_admissions_ready_idx ON public.restored_customer_admissions USING btree (telegram_id) WHERE ready · CREATE UNIQUE INDEX restored_customer_admissions_user_id_key ON public.restored_customer_admissions USING btree (user_id)

### public.runtime_devices

Строк: 11160

Поля (обязательные отмечены знаком !): device_id uuid!, remna_username text!, provisioned_at timestamp with time zone

Ограничения: FOREIGN KEY (device_id) REFERENCES public.devices(id) · PRIMARY KEY (device_id) · UNIQUE (remna_username)

Индексы: CREATE UNIQUE INDEX runtime_devices_pkey ON public.runtime_devices USING btree (device_id) · CREATE UNIQUE INDEX runtime_devices_remna_username_key ON public.runtime_devices USING btree (remna_username)

### public.saved_promos

Строк: 1113

Поля (обязательные отмечены знаком !): user_id uuid!, promo_id uuid, code text!, code_hash text!, kind text!, discount_percent integer, days integer, expires_at timestamp with time zone, origin text!, saved_at timestamp with time zone!, used_at timestamp with time zone

Ограничения: CHECK ((((kind = '…'::text) AND ((days >= 1) AND (days <= 365)) AND (discount_percent IS NULL)) OR ((kind = '…'::text) AND ((discount_percent >= 1) AND (discount_percent <= 99)) AND (days IS NULL)))) · CHECK ((kind = ANY (ARRAY['…'::text, '…'::text]))) · CHECK ((origin = ANY (ARRAY['…'::text, '…'::text]))) · PRIMARY KEY (user_id) · FOREIGN KEY (promo_id) REFERENCES public.admin_promos(id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX saved_promos_pkey ON public.saved_promos USING btree (user_id)

### public.telegram_media_cache

Строк: 40

Поля (обязательные отмечены знаком !): bot_id bigint!, content_hash text!, file_id text!

Ограничения: PRIMARY KEY (bot_id, content_hash)

Индексы: CREATE UNIQUE INDEX telegram_media_cache_pkey ON public.telegram_media_cache USING btree (bot_id, content_hash)

### public.telegram_poll_state

Строк: 0

Поля (обязательные отмечены знаком !): bot_id bigint!, next_update_id bigint!

Ограничения: CHECK ((next_update_id >= 0)) · PRIMARY KEY (bot_id)

Индексы: CREATE UNIQUE INDEX telegram_poll_state_pkey ON public.telegram_poll_state USING btree (bot_id)

### public.telegram_update_receipts

Строк: 0

Поля (обязательные отмечены знаком !): bot_id bigint!, update_id bigint!, completed_at timestamp with time zone!

Ограничения: PRIMARY KEY (bot_id, update_id)

Индексы: CREATE UNIQUE INDEX telegram_update_receipts_pkey ON public.telegram_update_receipts USING btree (bot_id, update_id)

### public.test_access

Строк: 0

Поля (обязательные отмечены знаком !): telegram_id bigint!

Ограничения: PRIMARY KEY (telegram_id)

Индексы: CREATE UNIQUE INDEX test_access_pkey ON public.test_access USING btree (telegram_id)

### public.tester_lifetime_grants

Строк: 1

Поля (обязательные отмечены знаком !): user_id uuid!, promo_id uuid!, granted_at timestamp with time zone!, revoked_at timestamp with time zone

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (promo_id) REFERENCES public.admin_promos(id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX tester_lifetime_grants_pkey ON public.tester_lifetime_grants USING btree (user_id) · CREATE INDEX tester_lifetime_promo ON public.tester_lifetime_grants USING btree (promo_id)

### public.traffic_first_observations

Строк: 3308

Поля (обязательные отмечены знаком !): user_id uuid, first_traffic_at timestamp with time zone

Ограничения: —

Индексы: —

### public.traffic_observations

Строк: 23358682

Поля (обязательные отмечены знаком !): device_id uuid, user_id uuid, node_uuid uuid, started_at timestamp with time zone, ended_at timestamp with time zone, bytes_ok bigint, bytes_gap bigint, observed_seconds double precision, sample_count bigint, ok_samples bigint, resets bigint, baselines bigint, gaps bigint, first_positive_at timestamp with time zone, last_positive_at timestamp with time zone

Ограничения: —

Индексы: —

### public.traffic_recent_observations

Строк: 12608700

Поля (обязательные отмечены знаком !): device_id uuid, user_id uuid, node_uuid uuid, started_at timestamp with time zone, ended_at timestamp with time zone, bytes_ok bigint, bytes_gap bigint, observed_seconds double precision, sample_count bigint, ok_samples bigint, resets bigint, baselines bigint, gaps bigint, first_positive_at timestamp with time zone, last_positive_at timestamp with time zone

Ограничения: —

Индексы: —

### public.traffic_samples

Строк: 0

Поля (обязательные отмечены знаком !): source text!, sample_id text!, user_id uuid!, traffic_class text!, bytes_delta bigint!, observed_at timestamp with time zone!

Ограничения: CHECK ((bytes_delta >= 0)) · PRIMARY KEY (source, sample_id) · CHECK ((traffic_class = ANY (ARRAY['…'::text, '…'::text]))) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE INDEX traffic_by_user_time ON public.traffic_samples USING btree (user_id, observed_at) · CREATE UNIQUE INDEX traffic_samples_pkey ON public.traffic_samples USING btree (source, sample_id)

### public.traffic_sources

Строк: 0

Поля (обязательные отмечены знаком !): code text!, title text!, active boolean!, created_at timestamp with time zone!

Ограничения: CHECK ((code ~ '…'::text)) · PRIMARY KEY (code) · CHECK (((length(title) >= 1) AND (length(title) <= 120)))

Индексы: CREATE UNIQUE INDEX traffic_sources_pkey ON public.traffic_sources USING btree (code)

### public.traffic_visits

Строк: 0

Поля (обязательные отмечены знаком !): bot_id bigint!, update_id bigint!, source_code text!, user_id uuid!, is_new boolean!, visited_at timestamp with time zone!

Ограничения: PRIMARY KEY (bot_id, update_id) · FOREIGN KEY (source_code) REFERENCES public.traffic_sources(code) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX traffic_visits_pkey ON public.traffic_visits USING btree (bot_id, update_id) · CREATE INDEX traffic_visits_source ON public.traffic_visits USING btree (source_code, user_id, visited_at)

### public.trial_redemptions

Строк: 586

Поля (обязательные отмечены знаком !): user_id uuid!, telegram_id bigint!, order_id uuid!, created_at timestamp with time zone!

Ограничения: FOREIGN KEY (order_id) REFERENCES public.orders(id) · UNIQUE (order_id) · PRIMARY KEY (user_id) · FOREIGN KEY (telegram_id) REFERENCES public.users(telegram_id) · UNIQUE (telegram_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX trial_redemptions_order_id_key ON public.trial_redemptions USING btree (order_id) · CREATE UNIQUE INDEX trial_redemptions_pkey ON public.trial_redemptions USING btree (user_id) · CREATE UNIQUE INDEX trial_redemptions_telegram_id_key ON public.trial_redemptions USING btree (telegram_id)

### public.user_geography

Строк: 4919

Поля (обязательные отмечены знаком !): user_id uuid!, country_code text!, source text!, observed_at timestamp with time zone!

Ограничения: CHECK (((country_code ~ '…'::text) AND (country_code <> ALL (ARRAY['…'::text, '…'::text])))) · PRIMARY KEY (user_id) · CHECK ((source = '…'::text)) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX user_geography_pkey ON public.user_geography USING btree (user_id)

### public.user_geography_signals

Строк: 4919

Поля (обязательные отмечены знаком !): user_id uuid!, network_kind text!, observed_at timestamp with time zone!, external_country_code text, external_observed_at timestamp with time zone, own_vpn_country_code text, own_vpn_observed_at timestamp with time zone

Ограничения: CHECK (((external_country_code IS NULL) = (external_observed_at IS NULL))) · CHECK (((external_country_code ~ '…'::text) AND (external_country_code <> ALL (ARRAY['…'::text, '…'::text])))) · CHECK ((network_kind = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · CHECK (((own_vpn_country_code ~ '…'::text) AND (own_vpn_country_code <> ALL (ARRAY['…'::text, '…'::text])))) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX user_geography_signals_pkey ON public.user_geography_signals USING btree (user_id)

### public.user_language_policy

Строк: 2397

Поля (обязательные отмечены знаком !): user_id uuid!, language_code text, observed_at timestamp with time zone!, blocked_at timestamp with time zone

Ограничения: CHECK (((language_code ~ '…'::text) AND (length(language_code) <= 35))) · PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE UNIQUE INDEX user_language_policy_pkey ON public.user_language_policy USING btree (user_id)

### public.user_traffic_sources

Строк: 0

Поля (обязательные отмечены знаком !): user_id uuid!, source_code text!, is_new boolean!, first_seen_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (source_code) REFERENCES public.traffic_sources(code) · FOREIGN KEY (user_id) REFERENCES public.users(id)

Индексы: CREATE INDEX user_traffic_sources_code ON public.user_traffic_sources USING btree (source_code) · CREATE UNIQUE INDEX user_traffic_sources_pkey ON public.user_traffic_sources USING btree (user_id)

### public.users

Строк: 26311

Поля (обязательные отмечены знаком !): id uuid!, telegram_id bigint!, status text!, created_at timestamp with time zone!, telegram_username text, phone_number text, phone_shared_at timestamp with time zone, privacy_notice_at timestamp with time zone, ad_source text

Ограничения: PRIMARY KEY (id) · CHECK ((status = ANY (ARRAY['…'::text, '…'::text, '…'::text]))) · UNIQUE (telegram_id)

Индексы: CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id) · CREATE UNIQUE INDEX users_restored_identity ON public.users USING btree (id, telegram_id) · CREATE UNIQUE INDEX users_telegram_id_key ON public.users USING btree (telegram_id)

### traffic_rollup_stage.device_node_checks

Строк: 0

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, source_rows bigint!, summary_rows bigint!, verified_at timestamp with time zone!

Ограничения: PRIMARY KEY (bucket)

Индексы: CREATE UNIQUE INDEX device_node_checks_pkey ON traffic_rollup_stage.device_node_checks USING btree (bucket)

### traffic_rollup_stage.device_node_hour

Строк: 0

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, user_id uuid!, device_id uuid!, node_uuid uuid!, bytes_ok bigint, bytes_gap bigint, observed_seconds double precision!, sample_count bigint!, ok_samples bigint!, resets bigint!, baselines bigint!, gaps bigint!, first_positive_at timestamp with time zone, last_positive_at timestamp with time zone

Ограничения: PRIMARY KEY (bucket, user_id, device_id, node_uuid)

Индексы: CREATE UNIQUE INDEX device_node_hour_pkey ON traffic_rollup_stage.device_node_hour USING btree (bucket, user_id, device_id, node_uuid)

### traffic_rollup_stage.first_traffic

Строк: 0

Поля (обязательные отмечены знаком !): user_id uuid, first_traffic_at timestamp with time zone

Ограничения: —

Индексы: —

### traffic_rollup_stage.hour_checks

Строк: 0

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, source_rows bigint!, summary_rows bigint!, verified_at timestamp with time zone!

Ограничения: PRIMARY KEY (bucket)

Индексы: CREATE UNIQUE INDEX hour_checks_pkey ON traffic_rollup_stage.hour_checks USING btree (bucket)

### traffic_rollup_stage.user_hour

Строк: 0

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, user_id uuid!, bytes_ok bigint, bytes_gap bigint, observed_seconds double precision!, sample_count bigint!, ok_samples bigint!, resets bigint!, baselines bigint!, gaps bigint!, first_positive_at timestamp with time zone, last_positive_at timestamp with time zone

Ограничения: PRIMARY KEY (bucket, user_id)

Индексы: CREATE UNIQUE INDEX user_hour_pkey ON traffic_rollup_stage.user_hour USING btree (bucket, user_id)

### traffic_storage.copy_checks

Строк: 25

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, source_rows bigint!, copied_at timestamp with time zone!

Ограничения: PRIMARY KEY (bucket)

Индексы: CREATE UNIQUE INDEX copy_checks_pkey ON traffic_storage.copy_checks USING btree (bucket)

### traffic_storage.device_hour

Строк: 10922408

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, user_id uuid!, device_id uuid!, node_uuid uuid!, crosses_hour boolean!, boundary_started_at timestamp with time zone, bytes_ok bigint, bytes_gap bigint, observed_seconds double precision!, sample_count bigint!, ok_samples bigint!, resets bigint!, baselines bigint!, gaps bigint!, first_positive_at timestamp with time zone, last_positive_at timestamp with time zone

Ограничения: PRIMARY KEY (bucket, user_id, device_id, node_uuid, crosses_hour)

Индексы: CREATE UNIQUE INDEX device_hour_pkey ON traffic_storage.device_hour USING btree (bucket, user_id, device_id, node_uuid, crosses_hour) · CREATE INDEX traffic_device_hour_device ON traffic_storage.device_hour USING btree (device_id, bucket) · CREATE INDEX traffic_device_hour_user ON traffic_storage.device_hour USING btree (user_id, bucket)

### traffic_storage.hour_checks

Строк: 450

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, source_rows bigint!, summary_rows bigint!, verified_at timestamp with time zone!

Ограничения: PRIMARY KEY (bucket)

Индексы: CREATE UNIQUE INDEX hour_checks_pkey ON traffic_storage.hour_checks USING btree (bucket)

### traffic_storage.partitions

Строк: 27

Поля (обязательные отмечены знаком !): bucket timestamp with time zone!, until_at timestamp with time zone!, child regclass!

Ограничения: UNIQUE (child) · PRIMARY KEY (bucket)

Индексы: CREATE UNIQUE INDEX partitions_child_key ON traffic_storage.partitions USING btree (child) · CREATE UNIQUE INDEX partitions_pkey ON traffic_storage.partitions USING btree (bucket)

### traffic_storage.state

Строк: 1

Поля (обязательные отмечены знаком !): singleton boolean!, activated boolean!, rollup_before timestamp with time zone!, partitioned_parent regclass, updated_at timestamp with time zone!

Ограничения: PRIMARY KEY (singleton) · CHECK (singleton)

Индексы: CREATE UNIQUE INDEX state_pkey ON traffic_storage.state USING btree (singleton)
