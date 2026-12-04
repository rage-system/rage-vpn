-- Только восстановленная audit_rage. Суммы в минимальных единицах.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT provider,status,currency,count(*),sum(amount_minor) FROM orders GROUP BY 1,2,3 ORDER BY 1,2;
SELECT provider,status,currency,count(*),sum(amount_minor) FROM business_source.order_history GROUP BY 1,2,3 ORDER BY 1,2;
SELECT provider,provider_status,currency,count(*),sum(amount_minor) FROM business_source.payment_evidence GROUP BY 1,2,3;
SELECT kind,count(*),sum(amount_minor) FROM referral_ledger GROUP BY 1 ORDER BY 1;
SELECT count(*) FILTER(WHERE amount>0) AS positive_users, count(*) FILTER(WHERE amount<0) AS negative_users,
       sum(amount) AS available_minor FROM (SELECT user_id,sum(amount_minor) amount FROM referral_ledger GROUP BY 1) b;
SELECT status,count(*),sum(amount_minor) FROM referral_withdrawals GROUP BY 1;
SELECT count(*) AS cash_receipts_without_user_order FROM payment_events e
 LEFT JOIN orders o ON o.id=e.order_id WHERE o.id IS NULL;
SELECT count(*) AS same_provider_event FROM payment_events e JOIN business_source.payment_evidence v
 ON v.provider=e.provider AND v.provider_order_id=e.event_id;
SELECT count(*) AS same_order_uuid FROM orders o JOIN business_source.order_history h ON h.source_order_id=o.id;
SELECT count(*) AS pending_without_attempt FROM orders o WHERE o.provider='freekassa' AND o.status='pending'
 AND NOT EXISTS(SELECT 1 FROM checkout_attempts a WHERE a.order_id=o.id);
SELECT state,count(*) FROM checkout_attempts GROUP BY 1 ORDER BY 1;
SELECT count(*) AS multi_attempt_orders, max(n) AS max_attempts FROM
 (SELECT count(*) n FROM checkout_attempts GROUP BY order_id HAVING count(*)>1) a;
SELECT count(*) AS verified_reward_rows FROM referral_ledger l JOIN orders o ON o.id=l.order_id
 JOIN referral_registrations r ON r.user_id=o.user_id AND r.inviter_id=l.user_id WHERE l.kind='reward';
SELECT count(*) AS verified_compensation_rows FROM referral_compensations c JOIN referral_ledger l
 ON l.compensation_key=c.event_key AND l.amount_minor=c.amount_minor AND l.user_id=c.user_id;
SELECT count(*) AS missing_link FROM business_source.order_history h LEFT JOIN business_source.identity_links l
 USING(source_user_id) WHERE l.current_user_id IS NULL;
SELECT count(*) AS historical_trials_outside_current_redemptions FROM
 (SELECT DISTINCT source_user_id FROM business_source.order_history WHERE provider='trial-3d' AND status='paid') h
 JOIN business_source.identity_links l USING(source_user_id) LEFT JOIN trial_redemptions t ON t.user_id=l.current_user_id
 WHERE t.user_id IS NULL;
COMMIT;
