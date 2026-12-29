-- Un document par marchand et par jour. Le tableau conserve l'ordre et les doublons.
CREATE TABLE IF NOT EXISTS vp_documents (
  site TEXT NOT NULL,
  day TEXT NOT NULL,
  rows_count INTEGER NOT NULL CHECK(rows_count >= 0),
  etag TEXT NOT NULL,
  body TEXT NOT NULL CHECK(json_valid(body)),
  PRIMARY KEY(site, day)
);
-- Le Worker ne lit jamais les fragments en cours d'import.
CREATE TABLE IF NOT EXISTS vp_fragments (
  digest TEXT NOT NULL,
  part INTEGER NOT NULL,
  body TEXT NOT NULL,
  PRIMARY KEY(digest, part)
);
