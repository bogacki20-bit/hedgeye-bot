-- 11/28/2026 (data clean-up weekend, step 3): the two SpotGamma feeds that tools/sg_tap.js kept whole but
-- packed (MessagePack) are decoded into typed tables by tools/sg_tap_decode.py.
--   /v2/latest_greeks  the whole option chain of one name: every expiry x every strike, call and put.
--   /v1/iv_stats       implied-vol history statistics by look-back (30 / 60 / 90 days), tenor and option delta.
-- Every read is kept as its own point in time. The page asks for the same answer several times within
-- seconds, and a quiet name sends the same bytes again later: sg_chain_reads / sg_iv_stats_reads list EVERY
-- read, and data_at points at the first read that carried those exact bytes, where the rows are stored.
-- "As of time T" = the read with the greatest captured_at <= T, then the rows stored under its data_at.

CREATE TABLE IF NOT EXISTS sg_chain_reads (
    sym text NOT NULL, captured_at timestamptz NOT NULL, data_at timestamptz NOT NULL,
    sha1 text NOT NULL, expiries int, contracts int, file text NOT NULL, line int NOT NULL,
    PRIMARY KEY (sym, captured_at, file, line)
);
CREATE INDEX IF NOT EXISTS sg_chain_reads_time ON sg_chain_reads (captured_at);

CREATE TABLE IF NOT EXISTS sg_chain_quotes (
    sym text NOT NULL, captured_at timestamptz NOT NULL, expiry date NOT NULL, strike numeric NOT NULL,
    cp char(1) NOT NULL,                       -- C or P
    bid double precision, ask double precision, delta real, gamma real, theta real, vega real,
    iv real,                                   -- implied vol as a fraction (0.25 = 25%)
    quote_at timestamptz,                      -- the feed's own time on this contract's quote
    expiry_at timestamptz NOT NULL,            -- the feed's expiry instant (the key it arrives under). Index
                                               -- names carry TWO expiries on some dates: morning-settled
                                               -- (9:30 ET) and afternoon-settled (4:00 ET), so this is in the key.
    PRIMARY KEY (sym, captured_at, expiry_at, strike, cp)
);
CREATE INDEX IF NOT EXISTS sg_chain_quotes_contract ON sg_chain_quotes (sym, expiry, strike, cp, captured_at);

CREATE TABLE IF NOT EXISTS sg_iv_stats_reads (
    sym text NOT NULL, captured_at timestamptz NOT NULL, data_at timestamptz NOT NULL,
    sha1 text NOT NULL, cells int, file text NOT NULL, line int NOT NULL,
    PRIMARY KEY (sym, captured_at, file, line)
);

CREATE TABLE IF NOT EXISTS sg_iv_stats (
    sym text NOT NULL, captured_at timestamptz NOT NULL,
    lookback_days int NOT NULL,                -- 30, 60 or 90: the page's look-back
    tenor_ms bigint NOT NULL,                  -- time to expiry as the feed gives it, in milliseconds
    tenor_days numeric NOT NULL,
    delta_key numeric NOT NULL,                -- option delta: negative = puts (-0.001 far out to -0.4), positive = calls (0.001 to 0.5)
    iv_min real, iv_max real, p10 real, p25 real, p75 real, p90 real,
    iv_mean real,                              -- 7th value: read as the average (not shown on the page; inferred)
    iv_median real,                            -- 8th value: matches the page's median
    iv_std real,                               -- 9th value: read as the standard deviation (inferred)
    PRIMARY KEY (sym, captured_at, lookback_days, tenor_ms, delta_key)
);
