-- Options flow by expiry and side (Kris 12/4/2026). Built by tools/tape_tally.py from sg_tape_prints.
--
-- One row per read time x underlying x expiry bucket x call/put x side. underlying 'ALL' = every name
-- in that read. Each print is counted once, in the read that first showed it (sg_tape_prints.read_at).
--
-- side      = SpotGamma's own aggressor label on the print: bought / sold / unknown (label "n/a").
-- premium   = premium of the prints in the cell.
-- at_quote_premium = the part of it that printed AT the quote on that side (bought at or above the ask,
--             sold at or below the bid). The rest printed between bid and ask, where the label is
--             SpotGamma's estimate, so the at-quote number is the firm part of the cell.
-- dte bucket: calendar days from the trade date to the expiry date (both New York dates).
--
-- COVERAGE: sg_tape_prints holds only the ~500 latest prints the page shows at each 15-minute read
-- (about 0.1% of the day's premium). This table is a tally of that sample, not of the whole tape.

CREATE TABLE IF NOT EXISTS sg_tape_tally (
    read_at           TIMESTAMPTZ NOT NULL,      -- the 15-minute read (sg_tape_reads.read_at)
    trade_date        DATE NOT NULL,             -- New York date of the read
    underlying        TEXT NOT NULL,             -- as the tape spells it, or 'ALL'
    bucket            TEXT NOT NULL,             -- '0-1d', '2-30d', '31d+'
    cp                TEXT NOT NULL,             -- 'call' or 'put'
    side              TEXT NOT NULL,             -- 'bought', 'sold', 'unknown'
    premium           DOUBLE PRECISION NOT NULL,
    n_prints          INTEGER NOT NULL,
    at_quote_premium  DOUBLE PRECISION NOT NULL,
    at_quote_prints   INTEGER NOT NULL,
    loaded_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (read_at, underlying, bucket, cp, side)
);
CREATE INDEX IF NOT EXISTS sg_tape_tally_day ON sg_tape_tally (trade_date, underlying);
