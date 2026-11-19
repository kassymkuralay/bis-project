-- Add the JWT logout/revocation table required by the FastAPI PostgreSQL adapter.
-- Additive only: this leaves the existing users, classes, and booking data intact.
-- Do not execute until the team has reviewed and approved this migration.

CREATE TABLE public.revoked_tokens (
    jti VARCHAR(64) PRIMARY KEY,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL
);
