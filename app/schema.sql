CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    current_cycle INTEGER NOT NULL DEFAULT 1 CHECK (current_cycle > 0)
);

CREATE TABLE IF NOT EXISTS purchases (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    card_id TEXT NOT NULL REFERENCES cards (id),
    cycle INTEGER NOT NULL CHECK (cycle > 0),
    merchant TEXT NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS purchases_by_card_and_cycle ON purchases (card_id, cycle, id);

CREATE TABLE IF NOT EXISTS invoices (
    card_id TEXT NOT NULL REFERENCES cards (id),
    cycle INTEGER NOT NULL CHECK (cycle > 0),
    total NUMERIC(12, 2) NOT NULL CHECK (total > 0),
    closed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    object_key TEXT NOT NULL UNIQUE,
    PRIMARY KEY (card_id, cycle)
);

INSERT INTO cards (id, label) VALUES ('a', 'Cartão A'), ('b', 'Cartão B')
ON CONFLICT (id) DO NOTHING;
