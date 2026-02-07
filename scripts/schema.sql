-- scripts/schema.sql
-- V4.1.2 — user-first (clean) + LEXEMES + SRS operational
--
-- Principes:
-- 1) tokens = vérité “texte”
-- 2) grammatical_reference = vérité “référence” (inclut multimédia/extra)
-- 3) grammatical_analysis = travail utilisateur (MIROIR ANALYTIQUE) indexé par user_id
--    => PAS de multimédia dans GA (contenu ≠ utilisateur)
-- 4) user_phrase_progress = progression phrase
-- 5) user_library_authors = bibliothèque (landing “Choisis tes auteurs”)
-- 6) lexemes + user_lexeme_state = mémoire lexicale (objet de 1ère classe)
-- 7) cards/user_cards/user_card_reviews = SRS (Anki-like)
--
-- Identité lexème (validé): UNIQUE(lang, lemme_norm, categorie)

PRAGMA foreign_keys = ON;

-- ============================================================
-- 0) AMONT: auteurs -> œuvres -> parts -> paragraphes -> phrases
-- ============================================================

CREATE TABLE IF NOT EXISTS authors (
  id   INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE,
  name TEXT NOT NULL,
  bio  TEXT
);

CREATE TABLE IF NOT EXISTS works (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  author_id INTEGER NOT NULL,
  slug      TEXT NOT NULL,
  title     TEXT NOT NULL,
  meta_json TEXT,
  UNIQUE(author_id, slug),
  FOREIGN KEY(author_id) REFERENCES authors(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_works_author ON works(author_id);

CREATE TABLE IF NOT EXISTS parts (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  work_id INTEGER NOT NULL,
  slug    TEXT NOT NULL,
  title   TEXT NOT NULL,
  n       INTEGER,
  UNIQUE(work_id, slug),
  FOREIGN KEY(work_id) REFERENCES works(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_parts_work ON parts(work_id);

CREATE TABLE IF NOT EXISTS paragraphs (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  part_id INTEGER NOT NULL,
  slug    TEXT NOT NULL,
  title   TEXT NOT NULL,
  n       INTEGER,
  note    TEXT,
  UNIQUE(part_id, slug),
  FOREIGN KEY(part_id) REFERENCES parts(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_paragraphs_part ON paragraphs(part_id);

CREATE TABLE IF NOT EXISTS phrases (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  paragraph_id INTEGER NOT NULL,
  n            INTEGER NOT NULL,
  content      TEXT NOT NULL,
  meta_json    TEXT,
  UNIQUE(paragraph_id, n),
  FOREIGN KEY(paragraph_id) REFERENCES paragraphs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_phrases_paragraph ON phrases(paragraph_id);

-- ============================================================
-- 1) TOKENS (ordre source + ordre réordonné)
-- ============================================================

CREATE TABLE IF NOT EXISTS tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  phrase_id INTEGER NOT NULL,

  token_n_src   INTEGER NOT NULL,
  token_n_reord INTEGER NOT NULL DEFAULT 0,

  mot TEXT NOT NULL,

  marker7 TEXT NOT NULL DEFAULT '',

  UNIQUE(phrase_id, token_n_src),
  FOREIGN KEY(phrase_id) REFERENCES phrases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tokens_phrase_src   ON tokens(phrase_id, token_n_src);
CREATE INDEX IF NOT EXISTS idx_tokens_phrase_reord ON tokens(phrase_id, token_n_reord);

-- ============================================================
-- 2) USERS (minimal)
-- ============================================================

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,

  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL DEFAULT '',

  slug TEXT UNIQUE,
  display_name TEXT NOT NULL DEFAULT 'User',

  settings_json TEXT NOT NULL DEFAULT '',

  is_active INTEGER NOT NULL DEFAULT 1,

  created_at TEXT DEFAULT (datetime('now')),
  last_login_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

-- ============================================================
-- 2B) BIBLIOTHÈQUE UTILISATEUR (Choisis tes auteurs)
-- ============================================================

CREATE TABLE IF NOT EXISTS user_library_authors (
  user_id   INTEGER NOT NULL,
  author_id INTEGER NOT NULL,
  added_at  TEXT DEFAULT (datetime('now')),

  PRIMARY KEY(user_id, author_id),
  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY(author_id) REFERENCES authors(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_ula_user   ON user_library_authors(user_id);
CREATE INDEX IF NOT EXISTS idx_ula_author ON user_library_authors(author_id);

-- ============================================================
-- 3) GR / GA
-- ============================================================

CREATE TABLE IF NOT EXISTS grammatical_reference (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  phrase_id INTEGER NOT NULL,

  token_n_src   INTEGER NOT NULL,
  token_n_reord INTEGER NOT NULL DEFAULT 0,

  mot       TEXT NOT NULL,
  lemme     TEXT NOT NULL DEFAULT '',
  sens      TEXT NOT NULL DEFAULT '',
  sens_ref  TEXT NOT NULL DEFAULT '',
  categorie TEXT NOT NULL DEFAULT 'inconnu',
  marker7   TEXT NOT NULL DEFAULT '',

  cas    TEXT NOT NULL DEFAULT '',
  nombre TEXT NOT NULL DEFAULT '',
  genre  TEXT NOT NULL DEFAULT '',
  degre  TEXT NOT NULL DEFAULT '',

  mode         TEXT NOT NULL DEFAULT '',
  temps        TEXT NOT NULL DEFAULT '',
  voix         TEXT NOT NULL DEFAULT '',
  personne     TEXT NOT NULL DEFAULT '',
  verbe_nombre TEXT NOT NULL DEFAULT '',

  pronom_type     TEXT NOT NULL DEFAULT '',
  pronom_personne TEXT NOT NULL DEFAULT '',
  pronom_nombre   TEXT NOT NULL DEFAULT '',
  pronom_genre    TEXT NOT NULL DEFAULT '',

  participe_type  TEXT NOT NULL DEFAULT '',
  participe_temps TEXT NOT NULL DEFAULT '',
  participe_voix  TEXT NOT NULL DEFAULT '',

  notes    TEXT NOT NULL DEFAULT '',
  role_lat TEXT NOT NULL DEFAULT '',

  audio_url  TEXT NOT NULL DEFAULT '',
  image_url  TEXT NOT NULL DEFAULT '',
  extra_json TEXT NOT NULL DEFAULT '',

  state INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT DEFAULT (datetime('now')),

  UNIQUE(phrase_id, token_n_src),
  FOREIGN KEY(phrase_id) REFERENCES phrases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_gr_phrase_src   ON grammatical_reference(phrase_id, token_n_src);
CREATE INDEX IF NOT EXISTS idx_gr_phrase_reord ON grammatical_reference(phrase_id, token_n_reord);

CREATE TABLE IF NOT EXISTS grammatical_analysis (
  id INTEGER PRIMARY KEY AUTOINCREMENT,

  user_id INTEGER NOT NULL,
  phrase_id INTEGER NOT NULL,

  token_n_src   INTEGER NOT NULL,
  token_n_reord INTEGER NOT NULL DEFAULT 0,

  mot       TEXT NOT NULL,
  lemme     TEXT NOT NULL DEFAULT '',
  sens      TEXT NOT NULL DEFAULT '',
  sens_ref  TEXT NOT NULL DEFAULT '',
  categorie TEXT NOT NULL DEFAULT 'inconnu',
  marker7   TEXT NOT NULL DEFAULT '',

  cas    TEXT NOT NULL DEFAULT '',
  nombre TEXT NOT NULL DEFAULT '',
  genre  TEXT NOT NULL DEFAULT '',
  degre  TEXT NOT NULL DEFAULT '',

  mode         TEXT NOT NULL DEFAULT '',
  temps        TEXT NOT NULL DEFAULT '',
  voix         TEXT NOT NULL DEFAULT '',
  personne     TEXT NOT NULL DEFAULT '',
  verbe_nombre TEXT NOT NULL DEFAULT '',

  pronom_type     TEXT NOT NULL DEFAULT '',
  pronom_personne TEXT NOT NULL DEFAULT '',
  pronom_nombre   TEXT NOT NULL DEFAULT '',
  pronom_genre    TEXT NOT NULL DEFAULT '',

  participe_type  TEXT NOT NULL DEFAULT '',
  participe_temps TEXT NOT NULL DEFAULT '',
  participe_voix  TEXT NOT NULL DEFAULT '',

  notes    TEXT NOT NULL DEFAULT '',
  role_lat TEXT NOT NULL DEFAULT '',

  state INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT DEFAULT (datetime('now')),

  UNIQUE(user_id, phrase_id, token_n_src),
  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY(phrase_id) REFERENCES phrases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_ga_user_phrase_src   ON grammatical_analysis(user_id, phrase_id, token_n_src);
CREATE INDEX IF NOT EXISTS idx_ga_user_phrase_reord ON grammatical_analysis(user_id, phrase_id, token_n_reord);
CREATE INDEX IF NOT EXISTS idx_ga_user_phrase       ON grammatical_analysis(user_id, phrase_id);
CREATE INDEX IF NOT EXISTS idx_ga_user_updated      ON grammatical_analysis(user_id, updated_at);

-- ============================================================
-- 4) PROGRESSION PHRASE
-- ============================================================

CREATE TABLE IF NOT EXISTS user_phrase_progress (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  phrase_id INTEGER NOT NULL,

  status INTEGER NOT NULL DEFAULT 0,
  score REAL,

  completed_at TEXT,
  updated_at TEXT DEFAULT (datetime('now')),

  UNIQUE(user_id, phrase_id),
  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY(phrase_id) REFERENCES phrases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_upp_user   ON user_phrase_progress(user_id);
CREATE INDEX IF NOT EXISTS idx_upp_phrase ON user_phrase_progress(phrase_id);

-- ============================================================
-- 5) LEXEMES (objet de 1ère classe) + état utilisateur
-- ============================================================

CREATE TABLE IF NOT EXISTS lexemes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,

  lang TEXT NOT NULL DEFAULT 'la',          -- futur multi-langue
  lemme TEXT NOT NULL,                     -- affichage
  lemme_norm TEXT NOT NULL,                -- clé normalisée (app-side)
  categorie TEXT NOT NULL DEFAULT '',       -- identité incluse (validé)

  sens_ref TEXT NOT NULL DEFAULT '',        -- canon
  gloss TEXT NOT NULL DEFAULT '',           -- optionnel: alias "définition courte"

  tags_json TEXT NOT NULL DEFAULT '',
  meta_json TEXT NOT NULL DEFAULT '',

  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT DEFAULT (datetime('now')),
  updated_at TEXT DEFAULT (datetime('now')),

  UNIQUE(lang, lemme_norm, categorie)
);

CREATE INDEX IF NOT EXISTS idx_lex_lang_norm ON lexemes(lang, lemme_norm);
CREATE INDEX IF NOT EXISTS idx_lex_cat       ON lexemes(categorie);

CREATE TABLE IF NOT EXISTS user_lexeme_state (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  lexeme_id INTEGER NOT NULL,

  -- mémoire "simple"
  seen_count INTEGER NOT NULL DEFAULT 0,
  mastered INTEGER NOT NULL DEFAULT 0,

  -- infos utilitaires
  first_seen_at TEXT DEFAULT (datetime('now')),
  last_seen_at  TEXT,
  updated_at TEXT DEFAULT (datetime('now')),

  UNIQUE(user_id, lexeme_id),
  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY(lexeme_id) REFERENCES lexemes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_uls_user ON user_lexeme_state(user_id);
CREATE INDEX IF NOT EXISTS idx_uls_lex  ON user_lexeme_state(lexeme_id);

-- ============================================================
-- 6) CARTES (catalogue) + SRS (Anki-like)
-- ============================================================

CREATE TABLE IF NOT EXISTS cards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,

  slug TEXT NOT NULL UNIQUE,

  type TEXT NOT NULL DEFAULT 'lexeme',
  -- clé stable applicative (ex: "la|ad|preposition")
  -- permet de dédupliquer (UNIQUE(type,key)) quand key non vide
  key TEXT NOT NULL DEFAULT '',

  title TEXT NOT NULL DEFAULT '',

  front_asset TEXT NOT NULL DEFAULT '',
  back_asset  TEXT NOT NULL DEFAULT '',

  front_text TEXT NOT NULL DEFAULT '',
  back_text  TEXT NOT NULL DEFAULT '',

  tags_json TEXT NOT NULL DEFAULT '',
  meta_json TEXT NOT NULL DEFAULT '',

  source_kind TEXT NOT NULL DEFAULT '', -- token|phrase|work|author|rule|manual|lexeme
  source_id   INTEGER,

  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT DEFAULT (datetime('now')),
  updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_cards_type   ON cards(type);
CREATE INDEX IF NOT EXISTS idx_cards_source ON cards(source_kind, source_id);
CREATE INDEX IF NOT EXISTS idx_cards_key    ON cards(type, key);

-- IMPORTANT: SQLite ne supporte pas "UNIQUE WHERE key<>''" via contrainte simple.
-- On applique une unicité globale (type,key) et on accepte key='' pour types non dédupliqués
-- (au besoin, on mettra key=slug pour ces types).
CREATE UNIQUE INDEX IF NOT EXISTS ux_cards_type_key ON cards(type, key);

CREATE TABLE IF NOT EXISTS card_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  card_id INTEGER NOT NULL,

  entity_type TEXT NOT NULL,  -- author|work|part|paragraph|phrase|token|lexeme
  entity_id   INTEGER,        -- utilisé quand l'entité a un id numérique (lexeme, phrase, etc.)
  entity_key  TEXT NOT NULL DEFAULT '', -- utilisé pour token / clé composite

  UNIQUE(card_id, entity_type, entity_id, entity_key),
  FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_card_links_entity_id  ON card_links(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_card_links_entity_key ON card_links(entity_type, entity_key);

CREATE TABLE IF NOT EXISTS user_cards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  card_id INTEGER NOT NULL,

  state TEXT NOT NULL DEFAULT 'new', -- new|learning|review|suspended

  ease REAL NOT NULL DEFAULT 2.5,
  interval_days INTEGER NOT NULL DEFAULT 0,
  reps INTEGER NOT NULL DEFAULT 0,
  lapses INTEGER NOT NULL DEFAULT 0,

  -- priorité de queue (0 défaut). Plus haut = plus prioritaire à servir.
  queue INTEGER NOT NULL DEFAULT 0,

  first_seen_at TEXT DEFAULT (datetime('now')),
  last_seen_at  TEXT,
  next_due_at   TEXT DEFAULT (datetime('now')),

  updated_at TEXT DEFAULT (datetime('now')),

  UNIQUE(user_id, card_id),
  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_uc_user_due      ON user_cards(user_id, next_due_at);
CREATE INDEX IF NOT EXISTS idx_uc_user_state    ON user_cards(user_id, state);
CREATE INDEX IF NOT EXISTS idx_uc_user_duequeue ON user_cards(user_id, next_due_at, queue DESC);

CREATE TABLE IF NOT EXISTS user_card_reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  card_id INTEGER NOT NULL,

  reviewed_at TEXT DEFAULT (datetime('now')),
  grade TEXT NOT NULL, -- again|hard|good|easy

  ease_before REAL,
  ease_after REAL,
  interval_before INTEGER,
  interval_after  INTEGER,

  meta_json TEXT NOT NULL DEFAULT '',

  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_ucr_user_time ON user_card_reviews(user_id, reviewed_at);
CREATE INDEX IF NOT EXISTS idx_ucr_user_card ON user_card_reviews(user_id, card_id);
