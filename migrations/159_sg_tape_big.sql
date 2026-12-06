-- The whole SpotGamma tape above a premium floor, with side (Kris 12/6/2026). Loaded by tools/sg_tape_full.py
-- from the files tools/sg_tape_full.js saves (it pages the tape's own feed for every trade of $100K+ premium).
-- Same columns as sg_tape_prints, plus the raw flags word so anything not decoded yet can be decoded later.
-- read_at = the trade time rounded UP to the next quarter hour, so it lines up with the 15-minute reads.
-- aggressor (buy / sell / n/a), put, retail, next_exp and spread come from the flags word (bits 3, 4, 0, 6, 5, 8,
-- matched against the page's own grid on 12/6). Block, sweep and cross bits are not mapped yet: those three
-- columns stay NULL until a live session shows them. side (aa, a, m, b, bb) is worked out from price vs bid/ask.
CREATE TABLE IF NOT EXISTS sg_tape_big (
    tns        TEXT NOT NULL,             -- SpotGamma's print id; the legs of one multi-leg trade share it
    leg        TEXT NOT NULL,             -- expiry|strike|P or C|price|size: tells the legs apart
    ts         TIMESTAMPTZ NOT NULL,
    read_at    TIMESTAMPTZ NOT NULL,
    trade_date DATE NOT NULL,
    sym        TEXT NOT NULL,
    aggressor  TEXT,
    side       TEXT,
    is_put     BOOLEAN,
    strike     NUMERIC,
    expiry     TIMESTAMPTZ,
    size       INTEGER,
    premium    NUMERIC,
    spot       NUMERIC,
    price      NUMERIC,
    bid        NUMERIC,
    ask        NUMERIC,
    iv         NUMERIC,
    delta      NUMERIC,
    gamma      NUMERIC,
    vega       NUMERIC,
    day_vol    NUMERIC,
    prev_oi    NUMERIC,
    is_block   BOOLEAN,
    is_sweep   BOOLEAN,
    is_spread  BOOLEAN,
    is_cross   BOOLEAN,
    is_retail  BOOLEAN,
    next_exp   BOOLEAN,
    cond       TEXT,
    flags      BIGINT,
    floor_usd  NUMERIC,
    loaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tns, leg)
);
CREATE INDEX IF NOT EXISTS sg_tape_big_day ON sg_tape_big (trade_date, sym);
CREATE INDEX IF NOT EXISTS sg_tape_big_ts ON sg_tape_big (ts);
CREATE TABLE IF NOT EXISTS sg_tape_tally_full (LIKE sg_tape_tally INCLUDING ALL);
