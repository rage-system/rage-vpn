-- Opt-in operational data for the subscription origin. Install after the offline import.
BEGIN;
CREATE SCHEMA IF NOT EXISTS rage_delivery;
REVOKE ALL ON SCHEMA rage_delivery FROM PUBLIC;
CREATE TABLE IF NOT EXISTS rage_delivery.aliases (
    code_hash text PRIMARY KEY CHECK (code_hash ~ '^[0-9a-f]{64}$'),
    subscription_id integer NOT NULL REFERENCES public.subscriptions(id) ON DELETE CASCADE,
    panel_id bigint NOT NULL CHECK (panel_id > 0),
    enabled boolean NOT NULL
);
-- Keep retired hashes so the proxy can deny old URLs even in passthrough mode.
CREATE UNIQUE INDEX IF NOT EXISTS rage_delivery_enabled_panel ON rage_delivery.aliases(panel_id) WHERE enabled;
CREATE INDEX IF NOT EXISTS rage_delivery_alias_subscription ON rage_delivery.aliases(subscription_id);
-- Guard a previously unusable manager URL before granting its first native groups.
CREATE TABLE IF NOT EXISTS rage_delivery.guards (
    subscription_id integer PRIMARY KEY REFERENCES public.subscriptions(id) ON DELETE CASCADE,
    code_hash text UNIQUE NOT NULL CHECK (code_hash ~ '^[0-9a-f]{64}$'),
    panel_id bigint UNIQUE NOT NULL
);
-- Reservations survive an ambiguous upstream POST. A retry reconciles them against Remnawave.
CREATE TABLE IF NOT EXISTS rage_delivery.pending_devices (
    subscription_id integer NOT NULL REFERENCES public.subscriptions(id) ON DELETE CASCADE,
    hwid text NOT NULL CHECK (hwid ~ '^RG1=[0-9a-f]{60}$'),
    PRIMARY KEY (subscription_id, hwid)
);
-- Optional names reported on authorized refreshes. The panel remains the device registry.
CREATE TABLE IF NOT EXISTS rage_delivery.device_names (
    subscription_id integer NOT NULL REFERENCES public.subscriptions(id) ON DELETE CASCADE,
    hwid text NOT NULL,
    model varchar(48),
    platform varchar(48),
    client varchar(48),
    PRIMARY KEY (subscription_id, hwid)
);
CREATE TABLE IF NOT EXISTS rage_delivery.reviewed_payment (
    order_hash text PRIMARY KEY, user_id integer NOT NULL UNIQUE REFERENCES public.users(id),
    subscription_id integer NOT NULL UNIQUE REFERENCES public.subscriptions(id),
    panel_id bigint NOT NULL UNIQUE, issued_at timestamptz,
    transaction_id integer UNIQUE REFERENCES public.transactions(id),
    CHECK (transaction_id IS NULL OR issued_at IS NOT NULL)
);
COMMIT;
