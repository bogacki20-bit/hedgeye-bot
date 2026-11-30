-- One continuous daily price table and one intraday price table for the whole inventory,
-- plus the map from every source spelling to one symbol (data clean-up, Kris 11/30).

CREATE TABLE IF NOT EXISTS symbol_map (
    spelling      TEXT NOT NULL,              -- the name as a source table stores it
    scope         TEXT NOT NULL DEFAULT '',   -- '' = everywhere; else the one source this row is for
    symbol        TEXT,                       -- the one spelling used in prices_daily / prices_intraday
    asset_type    TEXT NOT NULL,              -- equity, index, future, fx, crypto, rate, option, cash, unknown
    priced        BOOLEAN NOT NULL DEFAULT FALSE,   -- a public daily history exists for it
    note          TEXT,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (spelling, scope)
);

CREATE TABLE IF NOT EXISTS prices_daily (
    symbol      TEXT NOT NULL,
    bar_date    DATE NOT NULL,
    open        DOUBLE PRECISION,
    high        DOUBLE PRECISION,
    low         DOUBLE PRECISION,
    close       DOUBLE PRECISION,             -- adjusted for splits only
    adj_close   DOUBLE PRECISION,             -- adjusted for splits and dividends
    volume      DOUBLE PRECISION,
    dividend    DOUBLE PRECISION,             -- paid on this day, 0 if none
    split       DOUBLE PRECISION,             -- split ratio on this day, 0 if none
    source      TEXT NOT NULL DEFAULT 'yfinance',
    loaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, bar_date)
);
CREATE INDEX IF NOT EXISTS prices_daily_date ON prices_daily (bar_date);

CREATE TABLE IF NOT EXISTS prices_intraday (
    symbol      TEXT NOT NULL,
    bar_size    TEXT NOT NULL,                -- '5m'
    bar_start   TIMESTAMPTZ NOT NULL,
    open        DOUBLE PRECISION,
    high        DOUBLE PRECISION,
    low         DOUBLE PRECISION,
    close       DOUBLE PRECISION,
    volume      DOUBLE PRECISION,
    source      TEXT NOT NULL DEFAULT 'yfinance',
    loaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, bar_size, bar_start)
);
