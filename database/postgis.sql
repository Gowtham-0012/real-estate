BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('user','admin')));
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, expires_at BIGINT NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_by_account ON sessions(account_id, expires_at);
CREATE TABLE IF NOT EXISTS bookmarks (account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK (kind IN ('market','sale')), item_id TEXT NOT NULL, PRIMARY KEY (account_id, kind, item_id));
CREATE TABLE IF NOT EXISTS parcels (
    jurisdiction_fips VARCHAR(5) NOT NULL,
    parcel_id TEXT NOT NULL,
    source_url TEXT NOT NULL,
    observed_at DATE NOT NULL,
    point geography(Point,4326),
    PRIMARY KEY (jurisdiction_fips, parcel_id)
);
CREATE INDEX IF NOT EXISTS parcels_point_gix ON parcels USING gist(point);
COMMIT;


