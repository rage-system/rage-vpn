# Каталог восстановленной БД remnawave

Точные количества включают строки дочерних секций. Таблицы и представления могут описывать одни и те же сущности. Строковые константы в определениях скрыты. Воспроизведение — audit/catalog.sql.

### public._prisma_migrations

Строк: 131

Поля (обязательные отмечены знаком !): id character varying(36)!, checksum character varying(64)!, finished_at timestamp with time zone, migration_name character varying(255)!, logs text, rolled_back_at timestamp with time zone, started_at timestamp with time zone!, applied_steps_count integer!

Ограничения: PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX _prisma_migrations_pkey ON public._prisma_migrations USING btree (id)

### public.admin

Строк: 1

Поля (обязательные отмечены знаком !): uuid uuid!, username text!, password_hash text!, role text!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX admin_pkey ON public.admin USING btree (uuid) · CREATE UNIQUE INDEX admin_username_key ON public.admin USING btree (username)

### public.api_tokens

Строк: 34

Поля (обязательные отмечены знаком !): uuid uuid!, name text!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, scopes text[], expire_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX api_tokens_pkey ON public.api_tokens USING btree (uuid)

### public.config_profile_inbounds

Строк: 6

Поля (обязательные отмечены знаком !): uuid uuid!, profile_uuid uuid!, tag text!, type text!, network text, security text, port integer, raw_inbound jsonb

Ограничения: PRIMARY KEY (uuid) · FOREIGN KEY (profile_uuid) REFERENCES public.config_profiles(uuid) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX config_profile_inbounds_pkey ON public.config_profile_inbounds USING btree (uuid) · CREATE INDEX config_profile_inbounds_profile_uuid_uuid_idx ON public.config_profile_inbounds USING btree (profile_uuid, uuid) · CREATE UNIQUE INDEX config_profile_inbounds_tag_key ON public.config_profile_inbounds USING btree (tag)

### public.config_profile_inbounds_to_nodes

Строк: 14

Поля (обязательные отмечены знаком !): config_profile_inbound_uuid uuid!, node_uuid uuid!

Ограничения: FOREIGN KEY (config_profile_inbound_uuid) REFERENCES public.config_profile_inbounds(uuid) ON UPDATE CASCADE ON DELETE CASCADE · FOREIGN KEY (node_uuid) REFERENCES public.nodes(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (config_profile_inbound_uuid, node_uuid)

Индексы: CREATE UNIQUE INDEX config_profile_inbounds_to_nodes_pkey ON public.config_profile_inbounds_to_nodes USING btree (config_profile_inbound_uuid, node_uuid)

### public.config_profile_snippets

Строк: 0

Поля (обязательные отмечены знаком !): name character varying(255)!, snippet jsonb!, created_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (name)

Индексы: CREATE UNIQUE INDEX config_profile_snippets_pkey ON public.config_profile_snippets USING btree (name)

### public.config_profiles

Строк: 3

Поля (обязательные отмечены знаком !): uuid uuid!, name text!, config jsonb!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, view_position integer!, tags text[]

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX config_profiles_name_key ON public.config_profiles USING btree (name) · CREATE UNIQUE INDEX config_profiles_pkey ON public.config_profiles USING btree (uuid)

### public.external_squads

Строк: 1

Поля (обязательные отмечены знаком !): uuid uuid!, name character varying(30)!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, subscription_settings jsonb, host_overrides jsonb, hwid_settings jsonb, view_position integer!, custom_remarks jsonb, subpage_config_uuid uuid, response_headers_add jsonb!, response_headers_remove text[], tags text[]

Ограничения: PRIMARY KEY (uuid) · FOREIGN KEY (subpage_config_uuid) REFERENCES public.subscription_page_config(uuid) ON UPDATE CASCADE ON DELETE SET NULL

Индексы: CREATE UNIQUE INDEX external_squads_name_key ON public.external_squads USING btree (name) · CREATE UNIQUE INDEX external_squads_pkey ON public.external_squads USING btree (uuid)

### public.external_squads_templates

Строк: 2

Поля (обязательные отмечены знаком !): external_squad_uuid uuid!, template_uuid uuid!, template_type text!

Ограничения: FOREIGN KEY (external_squad_uuid) REFERENCES public.external_squads(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (external_squad_uuid, template_type) · FOREIGN KEY (template_uuid) REFERENCES public.subscription_templates(uuid) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX external_squads_templates_pkey ON public.external_squads_templates USING btree (external_squad_uuid, template_type)

### public.hosts

Строк: 20

Поля (обязательные отмечены знаком !): uuid uuid!, view_position integer!, remark character varying(100)!, address text!, port integer!, path text, sni text, host text, alpn text, fingerprint text, is_disabled boolean!, security_layer text!, xhttp_extra_params jsonb, config_profile_inbound_uuid uuid, config_profile_uuid uuid, server_description character varying(30), mux_params jsonb, sockopt_params jsonb, is_hidden boolean!, override_sni_from_address boolean!, vless_route_id integer, mihomo_x25519 boolean!, shuffle_host boolean!, xray_json_template_uuid uuid, keep_sni_blank boolean!, exclude_from_subscription_types text[], final_mask jsonb, pinned_peer_cert_sha256 text, verify_peer_cert_by_name text, mihomo_ip_version text, tags text[], mapper jsonb!, internal_squads_mode text!

Ограничения: FOREIGN KEY (config_profile_inbound_uuid) REFERENCES public.config_profile_inbounds(uuid) ON UPDATE CASCADE ON DELETE SET NULL · FOREIGN KEY (config_profile_uuid) REFERENCES public.config_profiles(uuid) ON UPDATE CASCADE ON DELETE SET NULL · PRIMARY KEY (uuid) · FOREIGN KEY (xray_json_template_uuid) REFERENCES public.subscription_templates(uuid) ON UPDATE CASCADE ON DELETE SET NULL

Индексы: CREATE UNIQUE INDEX hosts_pkey ON public.hosts USING btree (uuid)

### public.hosts_to_nodes

Строк: 0

Поля (обязательные отмечены знаком !): host_uuid uuid!, node_uuid uuid!

Ограничения: FOREIGN KEY (host_uuid) REFERENCES public.hosts(uuid) ON UPDATE CASCADE ON DELETE CASCADE · FOREIGN KEY (node_uuid) REFERENCES public.nodes(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (host_uuid, node_uuid)

Индексы: CREATE UNIQUE INDEX hosts_to_nodes_pkey ON public.hosts_to_nodes USING btree (host_uuid, node_uuid)

### public.hwid_user_devices

Строк: 11028

Поля (обязательные отмечены знаком !): hwid character varying(64)!, platform text, os_version text, device_model text, user_agent text, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, user_id bigint!, request_ip text

Ограничения: PRIMARY KEY (hwid, user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX hwid_user_devices_pkey ON public.hwid_user_devices USING btree (hwid, user_id) · CREATE INDEX hwid_user_devices_user_id_idx ON public.hwid_user_devices USING btree (user_id)

### public.infra_billing_history

Строк: 0

Поля (обязательные отмечены знаком !): uuid uuid!, provider_uuid uuid!, amount double precision!, billed_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (uuid) · FOREIGN KEY (provider_uuid) REFERENCES public.infra_providers(uuid) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX infra_billing_history_pkey ON public.infra_billing_history USING btree (uuid)

### public.infra_billing_nodes

Строк: 0

Поля (обязательные отмечены знаком !): uuid uuid!, node_uuid uuid, provider_uuid uuid!, next_billing_at timestamp(3) without time zone!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, name text

Ограничения: FOREIGN KEY (node_uuid) REFERENCES public.nodes(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (uuid) · FOREIGN KEY (provider_uuid) REFERENCES public.infra_providers(uuid) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE INDEX infra_billing_nodes_next_billing_at_idx ON public.infra_billing_nodes USING btree (next_billing_at) · CREATE UNIQUE INDEX infra_billing_nodes_node_uuid_provider_uuid_key ON public.infra_billing_nodes USING btree (node_uuid, provider_uuid) · CREATE UNIQUE INDEX infra_billing_nodes_pkey ON public.infra_billing_nodes USING btree (uuid)

### public.infra_providers

Строк: 0

Поля (обязательные отмечены знаком !): uuid uuid!, name text!, favicon_link text, login_url text, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX infra_providers_name_key ON public.infra_providers USING btree (name) · CREATE UNIQUE INDEX infra_providers_pkey ON public.infra_providers USING btree (uuid)

### public.integrations

Строк: 0

Поля (обязательные отмечены знаком !): uuid uuid!, name character varying(30)!, description character varying(255), config jsonb!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX integrations_name_key ON public.integrations USING btree (name) · CREATE UNIQUE INDEX integrations_pkey ON public.integrations USING btree (uuid)

### public.internal_squad_host_links

Строк: 0

Поля (обязательные отмечены знаком !): host_uuid uuid!, squad_uuid uuid!

Ограничения: FOREIGN KEY (host_uuid) REFERENCES public.hosts(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (host_uuid, squad_uuid) · FOREIGN KEY (squad_uuid) REFERENCES public.internal_squads(uuid) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX internal_squad_host_links_pkey ON public.internal_squad_host_links USING btree (host_uuid, squad_uuid)

### public.internal_squad_inbounds

Строк: 6

Поля (обязательные отмечены знаком !): internal_squad_uuid uuid!, inbound_uuid uuid!

Ограничения: FOREIGN KEY (inbound_uuid) REFERENCES public.config_profile_inbounds(uuid) ON UPDATE CASCADE ON DELETE CASCADE · FOREIGN KEY (internal_squad_uuid) REFERENCES public.internal_squads(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (internal_squad_uuid, inbound_uuid)

Индексы: CREATE UNIQUE INDEX internal_squad_inbounds_pkey ON public.internal_squad_inbounds USING btree (internal_squad_uuid, inbound_uuid)

### public.internal_squad_members

Строк: 15653

Поля (обязательные отмечены знаком !): internal_squad_uuid uuid!, user_id bigint!

Ограничения: FOREIGN KEY (internal_squad_uuid) REFERENCES public.internal_squads(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (internal_squad_uuid, user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE INDEX internal_squad_members_internal_squad_uuid_idx ON public.internal_squad_members USING btree (internal_squad_uuid) · CREATE UNIQUE INDEX internal_squad_members_pkey ON public.internal_squad_members USING btree (internal_squad_uuid, user_id) · CREATE INDEX internal_squad_members_user_id_idx ON public.internal_squad_members USING btree (user_id)

### public.internal_squads

Строк: 1

Поля (обязательные отмечены знаком !): uuid uuid!, name text!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, view_position integer!, tags text[]

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX internal_squads_name_key ON public.internal_squads USING btree (name) · CREATE UNIQUE INDEX internal_squads_pkey ON public.internal_squads USING btree (uuid)

### public.keygen

Строк: 1

Поля (обязательные отмечены знаком !): uuid uuid!, priv_key text!, pub_key text!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, ca_cert text, ca_key text, client_cert text, client_key text

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX keygen_pkey ON public.keygen USING btree (uuid)

### public.node_meta

Строк: 0

Поля (обязательные отмечены знаком !): node_id bigint!, metadata jsonb!

Ограничения: FOREIGN KEY (node_id) REFERENCES public.nodes(id) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (node_id)

Индексы: CREATE UNIQUE INDEX node_meta_pkey ON public.node_meta USING btree (node_id)

### public.node_plugin

Строк: 0

Поля (обязательные отмечены знаком !): uuid uuid!, view_position integer!, name character varying(255)!, plugin_config jsonb!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, tags text[]

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX node_plugin_pkey ON public.node_plugin USING btree (uuid)

### public.nodes

Строк: 12

Поля (обязательные отмечены знаком !): uuid uuid!, name text!, address text!, port integer, is_connected boolean!, is_connecting boolean!, is_disabled boolean!, last_status_change timestamp(3) without time zone, last_status_message text, is_traffic_tracking_active boolean!, traffic_reset_day integer, traffic_limit_bytes bigint, traffic_used_bytes bigint, notify_percent integer, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, view_position integer!, country_code text!, consumption_multiplier bigint!, active_config_profile_uuid uuid, provider_uuid uuid, id bigint!, tags text[], active_plugin_uuid uuid, note character varying(255), proxy_url text, node_consumption_multiplier bigint!, ips jsonb!, integration_uuids uuid[]

Ограничения: FOREIGN KEY (active_config_profile_uuid) REFERENCES public.config_profiles(uuid) ON UPDATE CASCADE ON DELETE SET NULL · FOREIGN KEY (active_plugin_uuid) REFERENCES public.node_plugin(uuid) ON UPDATE CASCADE ON DELETE SET NULL · PRIMARY KEY (uuid) · FOREIGN KEY (provider_uuid) REFERENCES public.infra_providers(uuid) ON UPDATE CASCADE ON DELETE SET NULL

Индексы: CREATE UNIQUE INDEX nodes_address_key ON public.nodes USING btree (address) · CREATE INDEX nodes_id_idx ON public.nodes USING btree (id) · CREATE UNIQUE INDEX nodes_id_key ON public.nodes USING btree (id) · CREATE UNIQUE INDEX nodes_name_key ON public.nodes USING btree (name) · CREATE UNIQUE INDEX nodes_pkey ON public.nodes USING btree (uuid)

### public.nodes_usage_history

Строк: 4847

Поля (обязательные отмечены знаком !): node_uuid uuid!, download_bytes bigint!, upload_bytes bigint!, total_bytes bigint!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!

Ограничения: FOREIGN KEY (node_uuid) REFERENCES public.nodes(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (node_uuid, created_at)

Индексы: CREATE INDEX nodes_usage_history_node_uuid_created_at_idx ON public.nodes_usage_history USING btree (node_uuid, created_at DESC) · CREATE UNIQUE INDEX nodes_usage_history_pkey ON public.nodes_usage_history USING btree (node_uuid, created_at)

### public.nodes_user_usage_history

Строк: 154056

Поля (обязательные отмечены знаком !): node_id bigint!, user_id bigint!, total_bytes bigint!, created_at date!, updated_at timestamp(3) without time zone!

Ограничения: FOREIGN KEY (node_id) REFERENCES public.nodes(id) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (node_id, created_at, user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX nodes_user_usage_history_pkey ON public.nodes_user_usage_history USING btree (node_id, created_at, user_id) · CREATE INDEX nodes_user_usage_history_user_id_created_at_idx ON public.nodes_user_usage_history USING btree (user_id, created_at)

### public.passkeys

Строк: 0

Поля (обязательные отмечены знаком !): id text!, admin_uuid uuid!, public_key bytea!, counter bigint!, device_type text!, backed_up boolean!, transports text, passkey_provider text, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!

Ограничения: FOREIGN KEY (admin_uuid) REFERENCES public.admin(uuid) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (id)

Индексы: CREATE INDEX passkeys_admin_uuid_idx ON public.passkeys USING btree (admin_uuid) · CREATE INDEX passkeys_id_idx ON public.passkeys USING btree (id) · CREATE UNIQUE INDEX passkeys_pkey ON public.passkeys USING btree (id)

### public.rage_device_bonus_receipts_20261117

Строк: 12960

Поля (обязательные отмечены знаком !): business_user_id uuid!, native_user_id integer!, before_state jsonb!, after_state jsonb!, applied_at timestamp with time zone!, rolled_back_at timestamp with time zone

Ограничения: UNIQUE (native_user_id) · PRIMARY KEY (business_user_id)

Индексы: CREATE UNIQUE INDEX rage_device_bonus_receipts_20261117_native_user_id_key ON public.rage_device_bonus_receipts_20261117 USING btree (native_user_id) · CREATE UNIQUE INDEX rage_device_bonus_receipts_20261117_pkey ON public.rage_device_bonus_receipts_20261117 USING btree (business_user_id)

### public.remnawave_settings

Строк: 1

Поля (обязательные отмечены знаком !): id integer!, passkey_settings jsonb, oauth2_settings jsonb, password_settings jsonb, branding_settings jsonb

Ограничения: PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX remnawave_settings_pkey ON public.remnawave_settings USING btree (id)

### public.shared_lists

Строк: 0

Поля (обязательные отмечены знаком !): name character varying(255)!, config jsonb!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!

Ограничения: PRIMARY KEY (name)

Индексы: CREATE UNIQUE INDEX shared_lists_pkey ON public.shared_lists USING btree (name)

### public.subscription_page_config

Строк: 1

Поля (обязательные отмечены знаком !): uuid uuid!, view_position integer!, name character varying(30)!, config jsonb!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, tags text[]

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX subscription_page_config_name_key ON public.subscription_page_config USING btree (name) · CREATE UNIQUE INDEX subscription_page_config_pkey ON public.subscription_page_config USING btree (uuid)

### public.subscription_settings

Строк: 1

Поля (обязательные отмечены знаком !): uuid uuid!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, serve_json_at_base_subscription boolean!, is_show_custom_remarks boolean!, custom_response_headers jsonb, randomize_hosts boolean!, response_rules jsonb, hwid_settings jsonb, custom_remarks jsonb!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX subscription_settings_pkey ON public.subscription_settings USING btree (uuid)

### public.subscription_templates

Строк: 20

Поля (обязательные отмечены знаком !): uuid uuid!, template_type text!, template_yaml text, template_json jsonb, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, name character varying(255)!, view_position integer!, tags text[]

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX subscription_templates_pkey ON public.subscription_templates USING btree (uuid) · CREATE UNIQUE INDEX subscription_templates_template_type_name_key ON public.subscription_templates USING btree (template_type, name)

### public.torrent_blocker_reports

Строк: 0

Поля (обязательные отмечены знаком !): id bigint!, user_id bigint!, node_id bigint!, report jsonb!, created_at timestamp(3) without time zone!

Ограничения: FOREIGN KEY (node_id) REFERENCES public.nodes(id) ON UPDATE CASCADE ON DELETE CASCADE · PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX torrent_blocker_reports_pkey ON public.torrent_blocker_reports USING btree (id)

### public.user_meta

Строк: 0

Поля (обязательные отмечены знаком !): user_id bigint!, metadata jsonb!

Ограничения: PRIMARY KEY (user_id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX user_meta_pkey ON public.user_meta USING btree (user_id)

### public.user_subscription_request_history

Строк: 97062

Поля (обязательные отмечены знаком !): id bigint!, request_ip text, user_agent text, request_at timestamp(3) without time zone!, user_id bigint!, srr_response_type text!, srr_rule_name text

Ограничения: PRIMARY KEY (id) · FOREIGN KEY (user_id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE

Индексы: CREATE UNIQUE INDEX user_subscription_request_history_pkey ON public.user_subscription_request_history USING btree (id) · CREATE INDEX user_subscription_request_history_user_id_idx ON public.user_subscription_request_history USING btree (user_id)

### public.user_traffic

Строк: 31579

Поля (обязательные отмечены знаком !): id bigint!, used_traffic_bytes bigint!, lifetime_used_traffic_bytes bigint!, online_at timestamp(3) without time zone, last_connected_node_uuid uuid, first_connected_at timestamp(3) without time zone

Ограничения: FOREIGN KEY (id) REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE · FOREIGN KEY (last_connected_node_uuid) REFERENCES public.nodes(uuid) ON UPDATE CASCADE ON DELETE SET NULL · PRIMARY KEY (id)

Индексы: CREATE UNIQUE INDEX user_traffic_pkey ON public.user_traffic USING btree (id)

### public.users

Строк: 31579

Поля (обязательные отмечены знаком !): short_uuid text!, username text!, status character varying(10)!, traffic_limit_bytes bigint!, traffic_limit_strategy text!, expire_at timestamp(3) without time zone!, sub_revoked_at timestamp(3) without time zone, last_traffic_reset_at timestamp(3) without time zone, trojan_password text!, vless_uuid uuid!, ss_password text!, created_at timestamp(3) without time zone!, updated_at timestamp(3) without time zone!, description text, email text, telegram_id bigint, hwid_device_limit integer, tag text, last_triggered_threshold integer!, id bigint!, external_squad_uuid uuid

Ограничения: FOREIGN KEY (external_squad_uuid) REFERENCES public.external_squads(uuid) ON UPDATE CASCADE ON DELETE SET NULL · PRIMARY KEY (id)

Индексы: CREATE INDEX users_active_config_idx ON public.users USING btree (id) INCLUDE (vless_uuid, trojan_password, ss_password) WHERE ((status)::text = '…'::text) · CREATE INDEX users_expire_at_idx ON public.users USING btree (expire_at) · CREATE INDEX users_external_squad_uuid_idx ON public.users USING btree (external_squad_uuid) WHERE (external_squad_uuid IS NOT NULL) · CREATE INDEX users_pending_expire_idx ON public.users USING btree (expire_at) WHERE ((status)::text = ANY (ARRAY[('…'::character varying)::text, ('…'::character varying)::text])) · CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id) · CREATE UNIQUE INDEX users_short_uuid_key ON public.users USING btree (short_uuid) · CREATE INDEX users_telegram_id_idx ON public.users USING btree (telegram_id) WHERE (telegram_id IS NOT NULL) · CREATE UNIQUE INDEX users_username_key ON public.users USING btree (username)

### rage_five_usage.cursor

Строк: 5

Поля (обязательные отмечены знаком !): uuid uuid!, at_ms bigint!, boot_ms bigint!, outs jsonb!, users_c jsonb!, written_at timestamp without time zone!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX cursor_pkey ON rage_five_usage.cursor USING btree (uuid)

### rage_five_usage.node_ledger

Строк: 2048

Поля (обязательные отмечены знаком !): uuid uuid!, bucket timestamp without time zone!, down bigint!, up bigint!

Ограничения: CHECK ((down >= 0)) · PRIMARY KEY (uuid, bucket) · CHECK ((up >= 0))

Индексы: CREATE UNIQUE INDEX node_ledger_pkey ON rage_five_usage.node_ledger USING btree (uuid, bucket)

### rage_five_usage.user_ledger

Строк: 99842

Поля (обязательные отмечены знаком !): uuid uuid!, day date!, user_id bigint!, bytes bigint!

Ограничения: CHECK ((bytes >= 0)) · PRIMARY KEY (uuid, day, user_id)

Индексы: CREATE UNIQUE INDEX user_ledger_pkey ON rage_five_usage.user_ledger USING btree (uuid, day, user_id)

### rage_metrics_fix_20261117.overlap_receipts

Строк: 5

Поля (обязательные отмечены знаком !): uuid uuid!, corrected_at timestamp with time zone!, overlap_down bigint!, overlap_up bigint!, node_before bigint!, cursor_at_ms bigint!, source_sha text!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX overlap_receipts_pkey ON rage_metrics_fix_20261117.overlap_receipts USING btree (uuid)

### rage_user_usage.batches

Строк: 273914

Поля (обязательные отмечены знаком !): uuid uuid!, at_ms bigint!, mode text!, bytes bigint!, users integer!, resets integer!, history_written boolean!

Ограничения: CHECK ((bytes >= 0)) · PRIMARY KEY (uuid, at_ms)

Индексы: CREATE INDEX batches_at_ms_idx ON rage_user_usage.batches USING btree (at_ms) · CREATE UNIQUE INDEX batches_pkey ON rage_user_usage.batches USING btree (uuid, at_ms)

### rage_user_usage.cursor

Строк: 31

Поля (обязательные отмечены знаком !): uuid uuid!, at_ms bigint!, boot_ms bigint!, endpoint text!, counters jsonb!

Ограничения: PRIMARY KEY (uuid)

Индексы: CREATE UNIQUE INDEX cursor_pkey ON rage_user_usage.cursor USING btree (uuid)
