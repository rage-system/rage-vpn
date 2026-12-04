# Целевая схема Bedolaga 5.3.0

Выборка из результата catalog.sql для ключевых сущностей новой БД. Схема создана штатным bootstrap на ревизии 0143. Числа отражают пустую базу до инициализации ботом.

### public.advertising_campaign_registrations

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, campaign_id integer!, user_id integer!, bonus_type character varying(20)!, balance_bonus_kopeks integer, subscription_duration_days integer, tariff_id integer, tariff_duration_days integer, created_at timestamp with time zone

Ограничения: FOREIGN KEY (campaign_id) REFERENCES public.advertising_campaigns(id) ON DELETE CASCADE · PRIMARY KEY (id) · FOREIGN KEY (tariff_id) REFERENCES public.tariffs(id) ON DELETE SET NULL · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE · UNIQUE (campaign_id, user_id)

Индексы: CREATE UNIQUE INDEX advertising_campaign_registrations_pkey ON public.advertising_campaign_registrations USING btree (id) · CREATE INDEX ix_advertising_campaign_registrations_id ON public.advertising_campaign_registrations USING btree (id) · CREATE INDEX ix_campaign_reg_user_created ON public.advertising_campaign_registrations USING btree (user_id, created_at) · CREATE UNIQUE INDEX uq_campaign_user ON public.advertising_campaign_registrations USING btree (campaign_id, user_id)

### public.advertising_campaigns

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, name character varying(255)!, start_parameter character varying(64)!, bonus_type character varying(20)!, balance_bonus_kopeks integer, subscription_duration_days integer, subscription_traffic_gb integer, subscription_device_limit integer, subscription_squads json, tariff_id integer, tariff_duration_days integer, is_active boolean, partner_user_id integer, created_by integer, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL · FOREIGN KEY (partner_user_id) REFERENCES public.users(id) ON DELETE SET NULL · PRIMARY KEY (id) · FOREIGN KEY (tariff_id) REFERENCES public.tariffs(id) ON DELETE SET NULL

Индексы: CREATE UNIQUE INDEX advertising_campaigns_pkey ON public.advertising_campaigns USING btree (id) · CREATE INDEX ix_advertising_campaigns_id ON public.advertising_campaigns USING btree (id) · CREATE INDEX ix_advertising_campaigns_partner_user_id ON public.advertising_campaigns USING btree (partner_user_id) · CREATE UNIQUE INDEX ix_advertising_campaigns_start_parameter ON public.advertising_campaigns USING btree (start_parameter)

### public.discount_offers

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, subscription_id integer, notification_type character varying(50)!, discount_percent integer!, bonus_amount_kopeks integer!, expires_at timestamp with time zone!, claimed_at timestamp with time zone, is_active boolean!, effect_type character varying(50)!, extra_data json, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (subscription_id) REFERENCES public.subscriptions(id) ON DELETE SET NULL · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX discount_offers_pkey ON public.discount_offers USING btree (id) · CREATE INDEX ix_discount_offers_id ON public.discount_offers USING btree (id) · CREATE INDEX ix_discount_offers_user_type ON public.discount_offers USING btree (user_id, notification_type)

### public.freekassa_payments

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer, order_id character varying(64)!, freekassa_order_id character varying(64), amount_kopeks integer!, currency character varying(10)!, description text, status character varying(32)!, is_paid boolean, payment_url text, payment_system_id integer, metadata_json json, callback_payload json, paid_at timestamp with time zone, expires_at timestamp with time zone, created_at timestamp with time zone, updated_at timestamp with time zone, transaction_id integer

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (transaction_id) REFERENCES public.transactions(id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX freekassa_payments_pkey ON public.freekassa_payments USING btree (id) · CREATE UNIQUE INDEX ix_freekassa_payments_freekassa_order_id ON public.freekassa_payments USING btree (freekassa_order_id) · CREATE INDEX ix_freekassa_payments_id ON public.freekassa_payments USING btree (id) · CREATE UNIQUE INDEX ix_freekassa_payments_order_id ON public.freekassa_payments USING btree (order_id)

### public.promo_groups

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, name character varying(255)!, priority integer!, server_discount_percent integer!, traffic_discount_percent integer!, device_discount_percent integer!, period_discounts json, auto_assign_total_spent_kopeks integer, apply_discounts_to_addons boolean!, is_default boolean!, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: UNIQUE (name) · PRIMARY KEY (id)

Индексы: CREATE INDEX ix_promo_groups_id ON public.promo_groups USING btree (id) · CREATE INDEX ix_promo_groups_priority ON public.promo_groups USING btree (priority) · CREATE UNIQUE INDEX promo_groups_name_key ON public.promo_groups USING btree (name) · CREATE UNIQUE INDEX promo_groups_pkey ON public.promo_groups USING btree (id)

### public.promo_offer_logs

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer, offer_id integer, action character varying(50)!, source character varying(100), percent integer, effect_type character varying(50), details json, created_at timestamp with time zone

Ограничения: FOREIGN KEY (offer_id) REFERENCES public.discount_offers(id) ON DELETE SET NULL · PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE SET NULL

Индексы: CREATE INDEX ix_promo_offer_logs_id ON public.promo_offer_logs USING btree (id) · CREATE INDEX ix_promo_offer_logs_offer_id ON public.promo_offer_logs USING btree (offer_id) · CREATE INDEX ix_promo_offer_logs_user_id ON public.promo_offer_logs USING btree (user_id) · CREATE UNIQUE INDEX promo_offer_logs_pkey ON public.promo_offer_logs USING btree (id)

### public.promocode_uses

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, promocode_id integer!, user_id integer!, used_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (promocode_id) REFERENCES public.promocodes(id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE · UNIQUE (user_id, promocode_id)

Индексы: CREATE INDEX ix_promocode_uses_id ON public.promocode_uses USING btree (id) · CREATE UNIQUE INDEX promocode_uses_pkey ON public.promocode_uses USING btree (id) · CREATE UNIQUE INDEX uq_promocode_uses_user_promo ON public.promocode_uses USING btree (user_id, promocode_id)

### public.promocodes

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, code character varying(50)!, type character varying(50)!, balance_bonus_kopeks integer, subscription_days integer, traffic_gb integer!, max_uses integer, current_uses integer, valid_from timestamp with time zone, valid_until timestamp with time zone, is_active boolean, first_purchase_only boolean, tariff_id integer, created_by integer, promo_group_id integer, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL · PRIMARY KEY (id) · FOREIGN KEY (promo_group_id) REFERENCES public.promo_groups(id) ON DELETE SET NULL · FOREIGN KEY (tariff_id) REFERENCES public.tariffs(id) ON DELETE SET NULL

Индексы: CREATE UNIQUE INDEX ix_promocodes_code ON public.promocodes USING btree (code) · CREATE INDEX ix_promocodes_id ON public.promocodes USING btree (id) · CREATE INDEX ix_promocodes_promo_group_id ON public.promocodes USING btree (promo_group_id) · CREATE INDEX ix_promocodes_tariff_id ON public.promocodes USING btree (tariff_id) · CREATE UNIQUE INDEX promocodes_pkey ON public.promocodes USING btree (id)

### public.referral_earnings

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, referral_id integer!, amount_kopeks integer!, reason character varying(100)!, reward_type character varying(10)!, level integer!, days_granted integer!, tariff_id integer, referral_transaction_id integer, campaign_id integer, created_at timestamp with time zone

Ограничения: FOREIGN KEY (campaign_id) REFERENCES public.advertising_campaigns(id) ON DELETE SET NULL · PRIMARY KEY (id) · FOREIGN KEY (referral_id) REFERENCES public.users(id) ON DELETE CASCADE · FOREIGN KEY (referral_transaction_id) REFERENCES public.transactions(id) · FOREIGN KEY (tariff_id) REFERENCES public.tariffs(id) ON DELETE SET NULL · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE INDEX ix_referral_earnings_campaign_id ON public.referral_earnings USING btree (campaign_id) · CREATE INDEX ix_referral_earnings_id ON public.referral_earnings USING btree (id) · CREATE INDEX ix_referral_earnings_referral_id ON public.referral_earnings USING btree (referral_id) · CREATE INDEX ix_referral_earnings_user_id ON public.referral_earnings USING btree (user_id) · CREATE UNIQUE INDEX referral_earnings_pkey ON public.referral_earnings USING btree (id)

### public.server_squads

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, squad_uuid character varying(255)!, display_name character varying(255)!, original_name character varying(255), country_code character varying(5), is_available boolean, is_trial_eligible boolean!, price_kopeks integer, description text, sort_order integer, max_users integer, current_users integer, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: PRIMARY KEY (id)

Индексы: CREATE INDEX ix_server_squads_id ON public.server_squads USING btree (id) · CREATE UNIQUE INDEX ix_server_squads_squad_uuid ON public.server_squads USING btree (squad_uuid) · CREATE UNIQUE INDEX server_squads_pkey ON public.server_squads USING btree (id)

### public.subscription_conversions

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, converted_at timestamp with time zone, trial_duration_days integer, payment_method character varying(50), first_payment_amount_kopeks integer, first_paid_period_days integer, created_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE INDEX ix_sub_conversions_converted_at ON public.subscription_conversions USING btree (converted_at) · CREATE INDEX ix_sub_conversions_user_id ON public.subscription_conversions USING btree (user_id) · CREATE INDEX ix_subscription_conversions_id ON public.subscription_conversions USING btree (id) · CREATE UNIQUE INDEX subscription_conversions_pkey ON public.subscription_conversions USING btree (id)

### public.subscription_renewal_operations

Строк: 0

Поля (обязательные отмечены знаком !): user_id integer!, operation_id character varying(36)!, subscription_id integer!, period_days integer!, expected_end_date timestamp with time zone!, response json!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (user_id, operation_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX subscription_renewal_operations_pkey ON public.subscription_renewal_operations USING btree (user_id, operation_id)

### public.subscription_servers

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, subscription_id integer!, server_squad_id integer!, connected_at timestamp with time zone, paid_price_kopeks integer

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (server_squad_id) REFERENCES public.server_squads(id) · FOREIGN KEY (subscription_id) REFERENCES public.subscriptions(id) ON DELETE CASCADE

Индексы: CREATE INDEX ix_subscription_servers_id ON public.subscription_servers USING btree (id) · CREATE INDEX ix_subscription_servers_subscription_id ON public.subscription_servers USING btree (subscription_id) · CREATE UNIQUE INDEX subscription_servers_pkey ON public.subscription_servers USING btree (id)

### public.subscriptions

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, status character varying(20), is_trial boolean, start_date timestamp with time zone, end_date timestamp with time zone!, pending_panel_expire_at timestamp with time zone, traffic_accounting_mode character varying(16)!, traffic_limit_gb integer, traffic_used_gb double precision, purchased_traffic_gb integer, traffic_reset_at timestamp with time zone, subscription_url character varying, subscription_crypto_link character varying, device_limit integer, modem_enabled boolean, connected_squads json, autopay_enabled boolean, autopay_days_before integer, autopay_period_days integer, created_at timestamp with time zone, updated_at timestamp with time zone, last_webhook_update_at timestamp with time zone, last_revoke_at timestamp with time zone, grace_candidate_reason character varying(16), grace_candidate_at timestamp with time zone, grace_suppressed_until timestamp with time zone, grace_tail_expire_at timestamp with time zone, grace_session_open boolean!, grace_overlay_expire_at timestamp with time zone, remnawave_short_uuid character varying(255), remnawave_id bigint, remnawave_uuid character varying(255), remnawave_short_id character varying(16)!, tariff_id integer, daily_devices_billing_version integer!, is_daily_paused boolean!, last_daily_charge_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · UNIQUE (remnawave_short_id) · FOREIGN KEY (tariff_id) REFERENCES public.tariffs(id) ON DELETE RESTRICT · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE INDEX ix_subscriptions_grace_candidate ON public.subscriptions USING btree (grace_candidate_at, grace_candidate_reason) · CREATE INDEX ix_subscriptions_grace_expiry_scan ON public.subscriptions USING btree (status, is_trial, end_date) · CREATE INDEX ix_subscriptions_id ON public.subscriptions USING btree (id) · CREATE INDEX ix_subscriptions_pending_expiry ON public.subscriptions USING btree (id) WHERE (pending_panel_expire_at IS NOT NULL) · CREATE INDEX ix_subscriptions_remnawave_short_uuid ON public.subscriptions USING btree (remnawave_short_uuid) · CREATE INDEX ix_subscriptions_status_trial ON public.subscriptions USING btree (status, is_trial) · CREATE INDEX ix_subscriptions_tariff_id ON public.subscriptions USING btree (tariff_id) · CREATE INDEX ix_subscriptions_trial_created ON public.subscriptions USING btree (is_trial, created_at) · CREATE INDEX ix_subscriptions_user_id ON public.subscriptions USING btree (user_id) · CREATE INDEX ix_subscriptions_user_status ON public.subscriptions USING btree (user_id, status) · CREATE INDEX ix_subscriptions_user_tariff_status ON public.subscriptions USING btree (user_id, tariff_id, status) · CREATE UNIQUE INDEX subscriptions_pkey ON public.subscriptions USING btree (id) · CREATE UNIQUE INDEX subscriptions_remnawave_short_id_key ON public.subscriptions USING btree (remnawave_short_id) · CREATE UNIQUE INDEX uq_subscriptions_remnawave_id ON public.subscriptions USING btree (remnawave_id) WHERE (remnawave_id IS NOT NULL) · CREATE UNIQUE INDEX uq_subscriptions_user_tariff_active ON public.subscriptions USING btree (user_id, tariff_id) WHERE ((tariff_id IS NOT NULL) AND ((status)::text = ANY ((ARRAY['…'::character varying, '…'::character varying, '…'::character varying])::text[])))

### public.tariff_purchase_intents

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, checkout_id character varying(36)!, fingerprint character varying(64)!, parameters json!, subscription_id integer, transaction_id integer, charged_kopeks integer!, created_at timestamp with time zone!

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (subscription_id) REFERENCES public.subscriptions(id) ON DELETE SET NULL · FOREIGN KEY (transaction_id) REFERENCES public.transactions(id) ON DELETE SET NULL · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE · UNIQUE (user_id, checkout_id)

Индексы: CREATE UNIQUE INDEX tariff_purchase_intents_pkey ON public.tariff_purchase_intents USING btree (id) · CREATE UNIQUE INDEX uq_tariff_purchase_checkout ON public.tariff_purchase_intents USING btree (user_id, checkout_id)

### public.tariffs

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, name character varying(255)!, description text, display_order integer!, is_active boolean!, traffic_limit_gb integer!, device_limit integer!, device_price_kopeks integer, max_device_limit integer, allowed_squads json, server_traffic_limits json, period_prices json!, tier_level integer!, highlight_period_days integer, is_highlighted boolean!, is_trial_available boolean!, allow_traffic_topup boolean!, traffic_topup_enabled boolean!, traffic_topup_packages json, max_topup_traffic_gb integer!, is_daily boolean!, daily_price_kopeks integer!, lava_product_id character varying(255), custom_days_enabled boolean!, price_per_day_kopeks integer!, min_days integer!, max_days integer!, custom_traffic_enabled boolean!, traffic_price_per_gb_kopeks integer!, min_traffic_gb integer!, max_traffic_gb integer!, show_in_gift boolean!, traffic_reset_mode character varying(20), external_squad_uuid character varying(255), panel_tag character varying(16), trial_duration_days integer, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: PRIMARY KEY (id)

Индексы: CREATE INDEX ix_tariffs_id ON public.tariffs USING btree (id) · CREATE UNIQUE INDEX tariffs_pkey ON public.tariffs USING btree (id)

### public.transactions

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, type character varying(50)!, amount_kopeks integer!, description text, payment_method character varying(50), external_id character varying(255), is_completed boolean, receipt_uuid character varying(255), receipt_created_at timestamp with time zone, created_at timestamp with time zone, completed_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE · UNIQUE (external_id, payment_method)

Индексы: CREATE INDEX ix_transactions_id ON public.transactions USING btree (id) · CREATE INDEX ix_transactions_receipt_uuid ON public.transactions USING btree (receipt_uuid) · CREATE INDEX ix_transactions_type_created_completed ON public.transactions USING btree (type, created_at, is_completed) · CREATE INDEX ix_transactions_type_method_created ON public.transactions USING btree (type, payment_method, created_at) · CREATE INDEX ix_transactions_user_created ON public.transactions USING btree (user_id, created_at) · CREATE INDEX ix_transactions_user_type_completed_amount ON public.transactions USING btree (user_id, type, is_completed, amount_kopeks) · CREATE UNIQUE INDEX transactions_pkey ON public.transactions USING btree (id) · CREATE UNIQUE INDEX uq_transaction_external_id_method ON public.transactions USING btree (external_id, payment_method)

### public.user_device_aliases

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, hwid character varying(255)!, alias character varying(64)!, created_at timestamp with time zone!, updated_at timestamp with time zone!

Ограничения: UNIQUE (user_id, hwid) · PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE INDEX ix_user_device_aliases_user_id ON public.user_device_aliases USING btree (user_id) · CREATE UNIQUE INDEX uq_user_device_aliases_user_hwid ON public.user_device_aliases USING btree (user_id, hwid) · CREATE UNIQUE INDEX user_device_aliases_pkey ON public.user_device_aliases USING btree (id)

### public.users

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, telegram_id bigint, auth_type character varying(20)!, username character varying(255), first_name character varying(255), last_name character varying(255), status character varying(20), language character varying(5), balance_kopeks integer, used_promocodes integer, has_had_paid_subscription boolean!, trial_reset_at timestamp with time zone, referred_by_id integer, referral_code character varying(20), created_at timestamp with time zone, updated_at timestamp with time zone, last_activity timestamp with time zone, remnawave_id bigint, remnawave_uuid character varying(255), email character varying(255), email_verified boolean!, email_verified_at timestamp with time zone, email_verification_source character varying(32), password_hash character varying(255), email_verification_token character varying(255), email_verification_expires timestamp with time zone, password_reset_token character varying(255), password_reset_expires timestamp with time zone, cabinet_last_login timestamp with time zone, pending_campaign_slug character varying(64), email_change_new character varying(255), email_change_code character varying(6), email_change_expires timestamp with time zone, google_id character varying(255), yandex_id character varying(255), discord_id character varying(255), vk_id bigint, lifetime_used_traffic_bytes bigint, auto_promo_group_assigned boolean!, auto_promo_group_threshold_kopeks bigint!, referral_commission_percent integer, referral_days_subscription_id integer, referral_reward_preference character varying(10), promo_offer_discount_percent integer!, promo_offer_discount_source character varying(100), promo_offer_discount_expires_at timestamp with time zone, last_remnawave_sync timestamp with time zone, trojan_password character varying(255), vless_uuid character varying(255), ss_password character varying(255), has_made_first_topup boolean!, promo_group_id integer, notification_settings jsonb, last_pinned_message_id integer, restriction_topup boolean!, restriction_subscription boolean!, restriction_reason character varying(500), partner_status character varying(20)!

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (promo_group_id) REFERENCES public.promo_groups(id) ON DELETE RESTRICT · UNIQUE (referral_code) · FOREIGN KEY (referred_by_id) REFERENCES public.users(id) ON DELETE SET NULL · UNIQUE (remnawave_uuid)

Индексы: CREATE UNIQUE INDEX ix_users_discord_id ON public.users USING btree (discord_id) · CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email) · CREATE UNIQUE INDEX ix_users_google_id ON public.users USING btree (google_id) · CREATE INDEX ix_users_id ON public.users USING btree (id) · CREATE INDEX ix_users_partner_status ON public.users USING btree (partner_status) · CREATE INDEX ix_users_promo_group_id ON public.users USING btree (promo_group_id) · CREATE INDEX ix_users_referred_by_id ON public.users USING btree (referred_by_id) · CREATE UNIQUE INDEX ix_users_remnawave_id ON public.users USING btree (remnawave_id) · CREATE UNIQUE INDEX ix_users_telegram_id ON public.users USING btree (telegram_id) · CREATE UNIQUE INDEX ix_users_vk_id ON public.users USING btree (vk_id) · CREATE UNIQUE INDEX ix_users_yandex_id ON public.users USING btree (yandex_id) · CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id) · CREATE UNIQUE INDEX users_referral_code_key ON public.users USING btree (referral_code) · CREATE UNIQUE INDEX users_remnawave_uuid_key ON public.users USING btree (remnawave_uuid)

### public.withdrawal_requests

Строк: 0

Поля (обязательные отмечены знаком !): id integer!, user_id integer!, amount_kopeks integer!, status character varying(50)!, payment_details text, risk_score integer, risk_analysis text, processed_by integer, processed_at timestamp with time zone, admin_comment text, last_reminder_at timestamp with time zone, created_at timestamp with time zone, updated_at timestamp with time zone

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (processed_by) REFERENCES public.users(id) ON DELETE SET NULL · FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE

Индексы: CREATE INDEX ix_withdrawal_requests_id ON public.withdrawal_requests USING btree (id) · CREATE INDEX ix_withdrawal_requests_status ON public.withdrawal_requests USING btree (status) · CREATE INDEX ix_withdrawal_requests_user_id ON public.withdrawal_requests USING btree (user_id) · CREATE UNIQUE INDEX withdrawal_requests_pkey ON public.withdrawal_requests USING btree (id)
