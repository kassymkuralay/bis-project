-- Week 16 additive membership lifecycle schema.
-- Review and run on a schema-faithful staging copy before applying to Supabase.
-- This migration preserves existing rows and aborts on incompatible objects or
-- memberships that violate the new one-active-membership-per-member rule.

BEGIN;

DO $$
DECLARE
  required_column RECORD;
  required_key RECORD;
  required_fk RECORD;
  object_name TEXT;
BEGIN
  FOR required_column IN
    SELECT * FROM (VALUES
      ('memberships', 'membership_id', 'integer', 'NO', NULL, NULL, NULL),
      ('memberships', 'member_id', 'integer', 'NO', NULL, NULL, NULL),
      ('memberships', 'plan_id', 'integer', 'NO', NULL, NULL, NULL),
      ('memberships', 'branch_id', 'integer', 'YES', NULL, NULL, NULL),
      ('memberships', 'access_scope', 'character varying', 'NO', 20, NULL, NULL),
      ('memberships', 'start_date', 'date', 'YES', NULL, NULL, NULL),
      ('memberships', 'end_date', 'date', 'YES', NULL, NULL, NULL),
      ('memberships', 'status', 'character varying', 'NO', 20, NULL, NULL),
      ('memberships', 'payment_id', 'integer', 'YES', NULL, NULL, NULL),
      ('membership_plans', 'plan_id', 'integer', 'NO', NULL, NULL, NULL),
      ('membership_plans', 'plan_name', 'character varying', 'NO', 120, NULL, NULL),
      ('membership_plans', 'duration_months', 'integer', 'NO', NULL, NULL, NULL),
      ('membership_plans', 'access_scope', 'character varying', 'NO', 20, NULL, NULL),
      ('payments', 'payment_id', 'integer', 'NO', NULL, NULL, NULL),
      -- The existing API writes short fixed payment labels; tolerate a longer
      -- varchar limit while still requiring room for every supported value.
      ('payments', 'payment_status', 'character varying', 'NO', 12, NULL, NULL),
      ('payments', 'amount', 'numeric', 'NO', NULL, 10, 2),
      ('payments', 'payment_method', 'character varying', 'YES', 12, NULL, NULL),
      ('branches', 'branch_id', 'integer', 'NO', NULL, NULL, NULL),
      ('booking_events', 'event_id', 'integer', 'NO', NULL, NULL, NULL),
      ('membership_booking_usage', 'booking_id', 'integer', 'NO', NULL, NULL, NULL),
      ('membership_booking_usage', 'membership_id', 'integer', 'NO', NULL, NULL, NULL)
    ) AS expected(table_name, column_name, data_type, is_nullable, character_length, numeric_precision, numeric_scale)
  LOOP
    IF NOT EXISTS (
      SELECT 1 FROM information_schema.columns AS actual
      WHERE actual.table_schema = 'public'
        AND actual.table_name = required_column.table_name
        AND actual.column_name = required_column.column_name
        AND actual.data_type = required_column.data_type
        AND actual.is_nullable = required_column.is_nullable
        AND (required_column.character_length IS NULL
          OR actual.character_maximum_length >= required_column.character_length)
        AND (required_column.numeric_precision IS NULL
          OR (actual.numeric_precision >= required_column.numeric_precision
            AND actual.numeric_scale = required_column.numeric_scale))
    ) THEN
      RAISE EXCEPTION 'Week 16 stopped: public.%.% does not match the expected type, nullability, or size.',
        required_column.table_name, required_column.column_name;
    END IF;
  END LOOP;

  FOR required_key IN
    SELECT * FROM (VALUES
      ('members', 'member_id'),
      ('membership_plans', 'plan_id'),
      ('memberships', 'membership_id'),
      ('payments', 'payment_id'),
      ('branches', 'branch_id'),
      ('bookings', 'booking_id'),
      ('booking_events', 'event_id'),
      ('membership_booking_usage', 'booking_id')
    ) AS expected(table_name, column_name)
  LOOP
    IF NOT EXISTS (
      SELECT 1
      FROM pg_constraint AS constraint_row
      JOIN pg_attribute AS key_column
        ON key_column.attrelid = constraint_row.conrelid
       AND key_column.attnum = constraint_row.conkey[1]
      WHERE constraint_row.contype = 'p'
        AND constraint_row.conrelid = to_regclass('public.' || required_key.table_name)
        AND cardinality(constraint_row.conkey) = 1
        AND key_column.attname = required_key.column_name
    ) THEN
      RAISE EXCEPTION 'Week 16 stopped: public.%.% is not the expected single-column primary key.',
        required_key.table_name, required_key.column_name;
    END IF;
  END LOOP;

  FOR required_fk IN
    SELECT * FROM (VALUES
      ('memberships', 'member_id', 'members', 'member_id', 'r'),
      ('memberships', 'plan_id', 'membership_plans', 'plan_id', 'r'),
      ('memberships', 'branch_id', 'branches', 'branch_id', 'r'),
      ('memberships', 'payment_id', 'payments', 'payment_id', 'n'),
      ('membership_booking_usage', 'booking_id', 'bookings', 'booking_id', 'c'),
      ('membership_booking_usage', 'membership_id', 'memberships', 'membership_id', 'r')
    ) AS expected(source_table, source_column, target_table, target_column, delete_action)
  LOOP
    IF NOT EXISTS (
      SELECT 1
      FROM pg_constraint AS constraint_row
      JOIN pg_attribute AS source_column
        ON source_column.attrelid = constraint_row.conrelid
       AND source_column.attnum = constraint_row.conkey[1]
      JOIN pg_attribute AS target_column
        ON target_column.attrelid = constraint_row.confrelid
       AND target_column.attnum = constraint_row.confkey[1]
      WHERE constraint_row.contype = 'f'
        AND constraint_row.convalidated
        AND constraint_row.conrelid = to_regclass('public.' || required_fk.source_table)
        AND constraint_row.confrelid = to_regclass('public.' || required_fk.target_table)
        AND cardinality(constraint_row.conkey) = 1
        AND cardinality(constraint_row.confkey) = 1
        AND constraint_row.confdeltype::text = required_fk.delete_action
        AND source_column.attname = required_fk.source_column
        AND target_column.attname = required_fk.target_column
    ) THEN
      RAISE EXCEPTION 'Week 16 stopped: expected validated FK public.%.% -> public.%.% was not found.',
        required_fk.source_table, required_fk.source_column,
        required_fk.target_table, required_fk.target_column;
    END IF;
  END LOOP;

  -- These constraints are part of the existing Week 13 membership schema.
  -- Abort if the live schema does not match the ORM assumptions.
  IF EXISTS (
    SELECT 1 FROM (VALUES
      ('membership_plans', 'membership_plans_price_check'),
      ('membership_plans', 'membership_plans_duration_check'),
      ('membership_plans', 'membership_plans_scope_check'),
      ('memberships', 'memberships_status_check'),
      ('memberships', 'memberships_period_check'),
      ('memberships', 'memberships_access_scope_check'),
      ('memberships', 'memberships_scope_branch_check')
    ) AS expected(table_name, constraint_name)
    WHERE NOT EXISTS (
      SELECT 1 FROM pg_constraint AS constraint_row
      WHERE constraint_row.contype = 'c'
        AND constraint_row.convalidated
        AND constraint_row.conrelid = to_regclass('public.' || expected.table_name)
        AND constraint_row.conname = expected.constraint_name
    )
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: an expected validated membership check constraint is missing or has an unexpected name.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM (VALUES
      ('membership_plans', 'plan_name'),
      ('memberships', 'payment_id')
    ) AS expected(table_name, column_name)
    WHERE NOT EXISTS (
      SELECT 1
      FROM pg_index AS index_row
      JOIN LATERAL unnest(index_row.indkey) WITH ORDINALITY AS key_column(attnum, position)
        ON key_column.position = 1
      JOIN pg_attribute AS attribute_row
        ON attribute_row.attrelid = index_row.indrelid
       AND attribute_row.attnum = key_column.attnum
      WHERE index_row.indrelid = to_regclass('public.' || expected.table_name)
        AND index_row.indisunique
        AND index_row.indisvalid
        AND index_row.indpred IS NULL
        AND index_row.indnkeyatts = 1
        AND attribute_row.attname = expected.column_name
    )
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: an expected unique constraint on membership plan names or membership payment references is missing.';
  END IF;

  FOREACH object_name IN ARRAY ARRAY[
    'membership_cancellation_state', 'membership_plan_changes', 'membership_events',
    'membership_booking_event_links',
    'memberships_one_pending_or_active_member_idx',
    'membership_plan_changes_one_scheduled_idx', 'membership_plan_changes_effective_idx',
    'membership_booking_event_membership_idx',
    'membership_events_membership_created_idx',
    'membership_events_payment_idx', 'membership_events_expiration_notice_idx'
  ] LOOP
    IF to_regclass('public.' || object_name) IS NOT NULL THEN
      RAISE EXCEPTION 'Week 16 stopped: public.% already exists; inspect it before proceeding.', object_name;
    END IF;
  END LOOP;

  IF EXISTS (
    SELECT member_id
    FROM public.memberships
    WHERE status IN ('pending', 'active')
    GROUP BY member_id
    HAVING count(*) > 1
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: one or more members have multiple pending/active memberships. Review assignments before migration; no rows were changed.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM public.memberships AS membership
    LEFT JOIN public.members AS member ON member.member_id = membership.member_id
    LEFT JOIN public.membership_plans AS plan ON plan.plan_id = membership.plan_id
    WHERE member.member_id IS NULL OR plan.plan_id IS NULL
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: an existing membership has a missing member or plan relationship.';
  END IF;
END $$;

CREATE UNIQUE INDEX memberships_one_pending_or_active_member_idx
  ON public.memberships (member_id)
  WHERE status IN ('pending', 'active');

CREATE TABLE public.membership_cancellation_state (
  membership_id INTEGER PRIMARY KEY
    REFERENCES public.memberships(membership_id) ON DELETE RESTRICT,
  cancel_at_period_end BOOLEAN NOT NULL DEFAULT FALSE,
  updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT timezone('UTC', CURRENT_TIMESTAMP)
);

CREATE TABLE public.membership_plan_changes (
  plan_change_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  membership_id INTEGER NOT NULL
    REFERENCES public.memberships(membership_id) ON DELETE RESTRICT,
  target_plan_id INTEGER NOT NULL
    REFERENCES public.membership_plans(plan_id) ON DELETE RESTRICT,
  target_access_scope VARCHAR(20) NOT NULL,
  target_branch_id INTEGER REFERENCES public.branches(branch_id) ON DELETE RESTRICT,
  payment_id INTEGER UNIQUE
    REFERENCES public.payments(payment_id) ON DELETE RESTRICT,
  effective_on DATE NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'scheduled',
  operation_key VARCHAR(100) NOT NULL UNIQUE,
  created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT timezone('UTC', CURRENT_TIMESTAMP),
  updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT timezone('UTC', CURRENT_TIMESTAMP),
  CONSTRAINT membership_plan_changes_status_check
    CHECK (status IN ('scheduled', 'cancelled', 'applied')),
  CONSTRAINT membership_plan_changes_scope_branch_check CHECK (
    (target_access_scope = 'all_branches' AND target_branch_id IS NULL)
    OR (target_access_scope = 'single_branch' AND target_branch_id IS NOT NULL)
  )
);
CREATE UNIQUE INDEX membership_plan_changes_one_scheduled_idx
  ON public.membership_plan_changes (membership_id)
  WHERE status = 'scheduled';
CREATE INDEX membership_plan_changes_effective_idx
  ON public.membership_plan_changes (status, effective_on);

CREATE TABLE public.membership_booking_event_links (
  event_id INTEGER PRIMARY KEY
    REFERENCES public.booking_events(event_id) ON DELETE CASCADE,
  membership_id INTEGER NOT NULL
    REFERENCES public.memberships(membership_id) ON DELETE RESTRICT,
  plan_name VARCHAR(120)
);
CREATE INDEX membership_booking_event_membership_idx
  ON public.membership_booking_event_links (membership_id);

-- Associate only event rows that can be proven to come from the existing
-- membership usage record. No historical booking method is inferred.
INSERT INTO public.membership_booking_event_links (event_id, membership_id)
SELECT event.event_id, usage.membership_id
FROM public.booking_events AS event
JOIN public.membership_booking_usage AS usage ON usage.booking_id = event.booking_id
ON CONFLICT (event_id) DO NOTHING;

CREATE TABLE public.membership_events (
  event_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  membership_id INTEGER NOT NULL
    REFERENCES public.memberships(membership_id) ON DELETE RESTRICT,
  event_type VARCHAR(40) NOT NULL,
  plan_id INTEGER REFERENCES public.membership_plans(plan_id) ON DELETE RESTRICT,
  plan_name VARCHAR(120) NOT NULL,
  access_scope VARCHAR(20) NOT NULL,
  branch_id INTEGER REFERENCES public.branches(branch_id) ON DELETE RESTRICT,
  amount NUMERIC(10,2) NOT NULL DEFAULT 0,
  payment_id INTEGER REFERENCES public.payments(payment_id) ON DELETE RESTRICT,
  effective_on DATE,
  event_key VARCHAR(120) NOT NULL UNIQUE,
  created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT timezone('UTC', CURRENT_TIMESTAMP),
  CONSTRAINT membership_events_type_check CHECK (event_type IN (
    'purchased', 'upgraded', 'downgrade_scheduled', 'plan_change_cancelled',
    'renewed', 'cancelled', 'reactivated', 'expiration_reminder', 'expired',
    'plan_change_applied'
  )),
  CONSTRAINT membership_events_amount_check CHECK (amount >= 0),
  CONSTRAINT membership_events_scope_check CHECK (access_scope IN ('single_branch', 'all_branches'))
);
CREATE INDEX membership_events_membership_created_idx
  ON public.membership_events (membership_id, created_at DESC);
CREATE INDEX membership_events_payment_idx
  ON public.membership_events (payment_id);
CREATE UNIQUE INDEX membership_events_expiration_notice_idx
  ON public.membership_events (membership_id, event_type, effective_on)
  WHERE event_type IN ('expiration_reminder', 'expired');

-- These tables are accessed only through the FastAPI backend. Supabase's
-- anon/authenticated roles must not access them through the Data API. RLS is
-- enabled without FORCE so the trusted PostgreSQL owner/runtime role can
-- continue serving requests; no client-facing policies are created.
ALTER TABLE public.membership_cancellation_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.membership_plan_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.membership_booking_event_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.membership_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL PRIVILEGES ON TABLE
  public.membership_cancellation_state,
  public.membership_plan_changes,
  public.membership_booking_event_links,
  public.membership_events
FROM PUBLIC, anon, authenticated;

-- The deployed FastAPI connection uses the Supabase postgres pooler identity,
-- which resolves to database role `postgres`. Grant only what these lifecycle
-- APIs need; this does not alter default privileges or grants on existing data.
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.membership_cancellation_state,
  public.membership_plan_changes
TO postgres;
GRANT SELECT, INSERT ON TABLE
  public.membership_booking_event_links,
  public.membership_events
TO postgres;

DO $$
DECLARE
  identity_sequence TEXT;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
    RAISE EXCEPTION 'Week 16 stopped: expected FastAPI database role postgres does not exist.';
  END IF;

  -- Resolve identity sequence names from PostgreSQL metadata instead of
  -- assuming their generated names. Revoke client access and retain sequence
  -- access for the FastAPI role that inserts plan changes and lifecycle events.
  identity_sequence := pg_get_serial_sequence(
    'public.membership_plan_changes', 'plan_change_id'
  );
  IF identity_sequence IS NULL THEN
    RAISE EXCEPTION 'Week 16 stopped: membership_plan_changes identity sequence is missing.';
  END IF;
  EXECUTE format(
    'REVOKE ALL PRIVILEGES ON SEQUENCE %s FROM PUBLIC, anon, authenticated',
    identity_sequence::regclass
  );
  EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO postgres', identity_sequence::regclass);

  identity_sequence := pg_get_serial_sequence('public.membership_events', 'event_id');
  IF identity_sequence IS NULL THEN
    RAISE EXCEPTION 'Week 16 stopped: membership_events identity sequence is missing.';
  END IF;
  EXECUTE format(
    'REVOKE ALL PRIVILEGES ON SEQUENCE %s FROM PUBLIC, anon, authenticated',
    identity_sequence::regclass
  );
  EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO postgres', identity_sequence::regclass);

  -- Fail the transaction if the runtime role would be blocked by RLS or lacks
  -- a required table permission. This accommodates ownership or BYPASSRLS,
  -- while refusing a configuration that would silently break the API.
  IF EXISTS (
    SELECT 1
    FROM (VALUES
      ('membership_cancellation_state'),
      ('membership_plan_changes'),
      ('membership_booking_event_links'),
      ('membership_events')
    ) AS required(table_name)
    JOIN pg_class AS relation
      ON relation.oid = to_regclass('public.' || required.table_name)
    JOIN pg_roles AS runtime_role ON runtime_role.rolname = 'postgres'
    WHERE NOT (
      relation.relowner = runtime_role.oid
      OR runtime_role.rolsuper
      OR runtime_role.rolbypassrls
    )
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: FastAPI role postgres would be blocked by row-level security on a lifecycle table.';
  END IF;

  -- REVOKE removes direct grants. Also verify effective privileges so an
  -- inherited grant from another role or PUBLIC cannot leave client access.
  IF EXISTS (
    SELECT 1
    FROM (VALUES
      ('membership_cancellation_state'),
      ('membership_plan_changes'),
      ('membership_booking_event_links'),
      ('membership_events')
    ) AS required(table_name)
    JOIN pg_class AS relation
      ON relation.oid = to_regclass('public.' || required.table_name)
    CROSS JOIN pg_roles AS client_role
    WHERE client_role.rolname IN ('anon', 'authenticated')
      AND (
        has_table_privilege(client_role.oid, relation.oid, 'SELECT')
        OR has_table_privilege(client_role.oid, relation.oid, 'INSERT')
        OR has_table_privilege(client_role.oid, relation.oid, 'UPDATE')
        OR has_table_privilege(client_role.oid, relation.oid, 'DELETE')
        OR has_table_privilege(client_role.oid, relation.oid, 'TRUNCATE')
        OR has_table_privilege(client_role.oid, relation.oid, 'REFERENCES')
        OR has_table_privilege(client_role.oid, relation.oid, 'TRIGGER')
        OR has_any_column_privilege(client_role.oid, relation.oid, 'SELECT')
        OR has_any_column_privilege(client_role.oid, relation.oid, 'INSERT')
        OR has_any_column_privilege(client_role.oid, relation.oid, 'UPDATE')
        OR has_any_column_privilege(client_role.oid, relation.oid, 'REFERENCES')
      )
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: anon or authenticated still has effective privileges on a lifecycle table.';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM (VALUES
      (pg_get_serial_sequence('public.membership_plan_changes', 'plan_change_id')::regclass),
      (pg_get_serial_sequence('public.membership_events', 'event_id')::regclass)
    ) AS required(sequence_oid)
    CROSS JOIN pg_roles AS client_role
    WHERE client_role.rolname IN ('anon', 'authenticated')
      AND (
        has_sequence_privilege(client_role.oid, required.sequence_oid, 'USAGE')
        OR has_sequence_privilege(client_role.oid, required.sequence_oid, 'SELECT')
        OR has_sequence_privilege(client_role.oid, required.sequence_oid, 'UPDATE')
      )
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: anon or authenticated still has effective privileges on a lifecycle identity sequence.';
  END IF;

  IF NOT (
    has_table_privilege('postgres', 'public.membership_cancellation_state', 'SELECT')
    AND has_table_privilege('postgres', 'public.membership_cancellation_state', 'INSERT')
    AND has_table_privilege('postgres', 'public.membership_cancellation_state', 'UPDATE')
    AND has_table_privilege('postgres', 'public.membership_cancellation_state', 'DELETE')
    AND has_table_privilege('postgres', 'public.membership_plan_changes', 'SELECT')
    AND has_table_privilege('postgres', 'public.membership_plan_changes', 'INSERT')
    AND has_table_privilege('postgres', 'public.membership_plan_changes', 'UPDATE')
    AND has_table_privilege('postgres', 'public.membership_plan_changes', 'DELETE')
    AND has_table_privilege('postgres', 'public.membership_booking_event_links', 'SELECT')
    AND has_table_privilege('postgres', 'public.membership_booking_event_links', 'INSERT')
    AND has_table_privilege('postgres', 'public.membership_events', 'SELECT')
    AND has_table_privilege('postgres', 'public.membership_events', 'INSERT')
    AND has_sequence_privilege(
      'postgres', pg_get_serial_sequence('public.membership_plan_changes', 'plan_change_id'), 'USAGE'
    )
    AND has_sequence_privilege(
      'postgres', pg_get_serial_sequence('public.membership_plan_changes', 'plan_change_id'), 'SELECT'
    )
    AND has_sequence_privilege(
      'postgres', pg_get_serial_sequence('public.membership_events', 'event_id'), 'USAGE'
    )
    AND has_sequence_privilege(
      'postgres', pg_get_serial_sequence('public.membership_events', 'event_id'), 'SELECT'
    )
  ) THEN
    RAISE EXCEPTION 'Week 16 stopped: FastAPI role postgres is missing required lifecycle table privileges.';
  END IF;
END $$;

COMMIT;
