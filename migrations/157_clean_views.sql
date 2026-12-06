-- Clean views over the problem tables in docs/playbook/DATA_CLEAN_AUDIT.md (Kris 12/6).
-- Views only: no table is created, changed or emptied. Every original table stays as it is;
-- studies read the v_clean_ views. Safe to re-run (CREATE OR REPLACE VIEW throughout).

-- ---------------------------------------------------------------------------------------
-- 0. The NYSE session calendar, as a view (same rule as tools/trading_calendar.py:
--    weekdays minus full-day closures; half-days are sessions). Checked against the
--    ^GSPC bars in prices_daily for 2026: identical.
-- ---------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_clean_sessions AS
SELECT d::date AS session_date
FROM generate_series('2025-01-01'::date, '2027-12-31'::date, interval '1 day') d
WHERE extract(isodow FROM d) < 6
  AND d::date NOT IN (
    DATE '2025-01-01', DATE '2025-01-09', DATE '2025-01-20', DATE '2025-02-17', DATE '2025-04-18',
    DATE '2025-05-26', DATE '2025-06-19', DATE '2025-07-04', DATE '2025-09-01', DATE '2025-11-27',
    DATE '2025-12-25',
    DATE '2026-01-01', DATE '2026-01-19', DATE '2026-02-16', DATE '2026-04-03', DATE '2026-05-25',
    DATE '2026-06-19', DATE '2026-07-03', DATE '2026-09-07', DATE '2026-11-26', DATE '2026-12-25',
    DATE '2027-01-01', DATE '2027-01-18', DATE '2027-02-15', DATE '2027-03-26', DATE '2027-05-31',
    DATE '2027-06-18', DATE '2027-07-05', DATE '2027-09-06', DATE '2027-11-25', DATE '2027-12-24');

-- Every calendar day with the session on or before it and the session on or after it.
CREATE OR REPLACE VIEW v_clean_session_map AS
SELECT cal_date,
       is_session,
       max(CASE WHEN is_session THEN cal_date END)
           OVER (ORDER BY cal_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS session_on_or_before,
       min(CASE WHEN is_session THEN cal_date END)
           OVER (ORDER BY cal_date ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING) AS session_on_or_after
FROM (SELECT d::date AS cal_date,
             EXISTS (SELECT 1 FROM v_clean_sessions s WHERE s.session_date = d::date) AS is_session
      FROM generate_series('2025-01-01'::date, '2027-12-31'::date, interval '1 day') d) c;

-- ---------------------------------------------------------------------------------------
-- 1. Time zones. signal_ts in hedgeye_rta and hedgeye_hedgai holds the ET clock time
--    labelled UTC. The clean signal_ts reads that clock time as America/New_York.
-- ---------------------------------------------------------------------------------------
-- hedgeye_rta: also one row per signal_ts + ticker + action (the copy with a mail id wins,
-- then the newest id).
CREATE OR REPLACE VIEW v_clean_hedgeye_rta AS
SELECT DISTINCT ON (r.signal_ts, r.ticker, r.action)
       r.id,
       r.signal_date,
       ((r.signal_ts AT TIME ZONE 'UTC') AT TIME ZONE 'America/New_York')        AS signal_ts,
       r.signal_ts                                                              AS signal_ts_raw,
       (r.signal_ts AT TIME ZONE 'UTC')::date                                   AS signal_date_et,
       (r.signal_ts AT TIME ZONE 'UTC')::time                                   AS signal_time_et,
       e.received_at                                                            AS mail_received_at,
       r.ticker, r.company_name, r.analyst, r.signal_type, r.action, r.is_cover_short, r.side,
       r.price, r.km_flag, r.note, r.feed_item_id, r.source_email_id, r.parsed_at
FROM hedgeye_rta r
LEFT JOIN hedgeye_emails_raw e ON e.message_id = r.source_email_id
ORDER BY r.signal_ts, r.ticker, r.action, (r.source_email_id IS NULL), r.id DESC;

-- hedgeye_hedgai: one row per signal_date + asset_name + action. The repeats are the same
-- call sent again later the same day, so the FIRST send is kept (that is when it was known);
-- n_sends says how many times it came.
CREATE OR REPLACE VIEW v_clean_hedgeye_hedgai AS
SELECT DISTINCT ON (h.signal_date, h.asset_name, h.action)
       h.id,
       h.signal_date,
       ((h.signal_ts AT TIME ZONE 'UTC') AT TIME ZONE 'America/New_York')        AS signal_ts,
       h.signal_ts                                                              AS signal_ts_raw,
       (h.signal_ts AT TIME ZONE 'UTC')::date                                   AS signal_date_et,
       (h.signal_ts AT TIME ZONE 'UTC')::time                                   AS signal_time_et,
       e.received_at                                                            AS mail_received_at,
       h.asset_name, h.ticker, h.action, h.side, h.is_close, h.feed_item_id, h.source_email_id,
       h.parsed_at,
       count(*) OVER (PARTITION BY h.signal_date, h.asset_name, h.action)       AS n_sends
FROM hedgeye_hedgai h
LEFT JOIN hedgeye_emails_raw e ON e.message_id = h.source_email_id
ORDER BY h.signal_date, h.asset_name, h.action, h.signal_ts, h.id;

-- ---------------------------------------------------------------------------------------
-- 2. mfr_snapshots. snapshot_date is the read date on the UTC clock. Each row's payload
--    carries the session its range was built from (latestRangeDate, on every row) and the
--    time of its price (latestPriceDate, on 77% of rows). market_date = that range session.
--    A read at 2 AM or 9 AM ET on Tuesday holds Monday's range, so it belongs to Monday;
--    an evening read holds that day's range. One row per ticker per market_date: a read
--    whose price is from the same day wins, then the latest read.
--    read_session_date is the plain read-time rule (ET read day, weekend/holiday -> prior
--    session) for anyone who wants "which session was this read taken in".
--    Crypto has real weekend market_dates (is_session = false); they are kept.
-- ---------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_clean_mfr_snapshots AS
SELECT DISTINCT ON (x.ticker, x.market_date)
       x.*
FROM (
    SELECT m.*,
           COALESCE(left(m.full_payload->>'latestRangeDate', 10)::date, rs.session_on_or_before) AS market_date,
           ((m.full_payload->>'latestPriceDate')::timestamptz AT TIME ZONE 'America/New_York')::date AS price_date,
           (m.fetched_at AT TIME ZONE 'America/New_York')                                         AS read_at_et,
           (m.fetched_at AT TIME ZONE 'America/New_York')::date                                   AS read_date_et,
           rs.session_on_or_before                                                                AS read_session_date,
           -- false = the price is a later day's (a morning read shows the live price next to
           -- yesterday's range); use prices_daily for the close on market_date then.
           COALESCE(((m.full_payload->>'latestPriceDate')::timestamptz AT TIME ZONE 'America/New_York')::date
                    = left(m.full_payload->>'latestRangeDate', 10)::date, TRUE)                   AS price_is_market_date
    FROM mfr_snapshots m
    LEFT JOIN v_clean_session_map rs ON rs.cal_date = (m.fetched_at AT TIME ZONE 'America/New_York')::date
) x
ORDER BY x.ticker, x.market_date,
         CASE WHEN x.price_date = x.market_date THEN 0 WHEN x.price_date IS NULL THEN 1 ELSE 2 END,
         x.fetched_at DESC;

-- ---------------------------------------------------------------------------------------
-- 3. Dates.
-- ---------------------------------------------------------------------------------------
-- spotgamma_snapshots: market_date = the ET read day, weekend/holiday reads -> prior session.
-- (Old eod / premarket rows were re-written months later, so their fetched_at is not the
-- read time: when fetched_at is not within a day of snapshot_date, snapshot_date is used.)
-- One row per ticker per market_date: a read taken on the session day itself wins over a
-- weekend read mapped back to it (so Friday's row is what was known on Friday), then the
-- Equity Hub file over the older capture types, then the latest read.
CREATE OR REPLACE VIEW v_clean_spotgamma_snapshots AS
SELECT DISTINCT ON (x.ticker, x.market_date)
       x.*
FROM (
    SELECT s.*,
           sm.session_on_or_before                                                   AS market_date,
           CASE WHEN s.snapshot_date - (s.fetched_at AT TIME ZONE 'America/New_York')::date BETWEEN 0 AND 1
                THEN (s.fetched_at AT TIME ZONE 'America/New_York')::date
                ELSE s.snapshot_date END                                             AS read_date_et,
           (s.fetched_at AT TIME ZONE 'America/New_York')                            AS read_at_et
    FROM spotgamma_snapshots s
    JOIN v_clean_session_map sm
      ON sm.cal_date = CASE WHEN s.snapshot_date - (s.fetched_at AT TIME ZONE 'America/New_York')::date BETWEEN 0 AND 1
                            THEN (s.fetched_at AT TIME ZONE 'America/New_York')::date
                            ELSE s.snapshot_date END
) x
ORDER BY x.ticker, x.market_date,
         (x.read_date_et <> x.market_date),
         (x.capture_type <> 'equityhub_csv'),
         x.fetched_at DESC;

-- rp_divergence: seen_on was the UTC date. seen_on = the ET day of the read;
-- market_date = that day's session (weekend/holiday -> prior). One row per ticker per
-- market_date, latest read.
CREATE OR REPLACE VIEW v_clean_rp_divergence AS
SELECT DISTINCT ON (r.ticker, sm.session_on_or_before)
       sm.session_on_or_before                              AS market_date,
       (r.created_at AT TIME ZONE 'America/New_York')::date AS seen_on,
       r.seen_on                                            AS seen_on_raw,
       r.ticker, r.published, r.derived, r.delta, r.band_note, r.created_at
FROM rp_divergence r
JOIN v_clean_session_map sm ON sm.cal_date = (r.created_at AT TIME ZONE 'America/New_York')::date
ORDER BY r.ticker, sm.session_on_or_before, r.created_at DESC;

-- The four mail tables below. signal_date = the ET day the mail arrived
-- (hedgeye_emails_raw.received_at). market_date = the first session the mail could be
-- acted in: the arrival day if it is a session and the mail came before 4 PM ET, else the
-- next session (a Sunday-evening mail -> Monday).
CREATE OR REPLACE VIEW v_clean_hedgeye_keiths_signals AS
SELECT k.id,
       COALESCE((e.received_at AT TIME ZONE 'America/New_York')::date, k.signal_date) AS signal_date,
       k.signal_date                                                                 AS signal_date_raw,
       CASE WHEN e.received_at IS NULL THEN k.signal_date
            WHEN d0.is_session AND (e.received_at AT TIME ZONE 'America/New_York')::time < TIME '16:00'
                 THEN d0.cal_date
            ELSE d1.session_on_or_after END                                          AS market_date,
       e.received_at                                                                 AS mail_received_at,
       k.ticker, k.side, k.source_email_id, k.feed_item_id, k.parsed_at
FROM hedgeye_keiths_signals k
LEFT JOIN hedgeye_emails_raw e ON e.message_id = k.source_email_id
LEFT JOIN v_clean_session_map d0 ON d0.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date
LEFT JOIN v_clean_session_map d1 ON d1.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date + 1;

-- Also one row per market_date + sector + ticker + verb + side + tier. The same mail comes
-- twice (often Sunday evening and again Monday), so the key is the session, and the FIRST
-- arrival is kept (that is when it was known).
CREATE OR REPLACE VIEW v_clean_hedgeye_sector_monitor_events AS
SELECT DISTINCT ON (x.market_date, x.sector, x.ticker, x.verb, x.side, x.tier) x.*
FROM (
    SELECT k.id,
           COALESCE((e.received_at AT TIME ZONE 'America/New_York')::date, k.signal_date) AS signal_date,
           k.signal_date                                                                 AS signal_date_raw,
           CASE WHEN e.received_at IS NULL THEN k.signal_date
                WHEN d0.is_session AND (e.received_at AT TIME ZONE 'America/New_York')::time < TIME '16:00'
                     THEN d0.cal_date
                ELSE d1.session_on_or_after END                                          AS market_date,
           e.received_at                                                                 AS mail_received_at,
           k.sector, k.ticker, k.tier, k.side, k.verb, k.raw, k.source_email_id, k.parsed_at
    FROM hedgeye_sector_monitor_events k
    LEFT JOIN hedgeye_emails_raw e ON e.message_id = k.source_email_id
    LEFT JOIN v_clean_session_map d0 ON d0.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date
    LEFT JOIN v_clean_session_map d1 ON d1.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date + 1
) x
ORDER BY x.market_date, x.sector, x.ticker, x.verb, x.side, x.tier, x.mail_received_at NULLS LAST, x.id;

CREATE OR REPLACE VIEW v_clean_hedgeye_retail AS
SELECT k.id,
       COALESCE((e.received_at AT TIME ZONE 'America/New_York')::date, k.signal_date) AS signal_date,
       k.signal_date                                                                 AS signal_date_raw,
       CASE WHEN e.received_at IS NULL THEN k.signal_date
            WHEN d0.is_session AND (e.received_at AT TIME ZONE 'America/New_York')::time < TIME '16:00'
                 THEN d0.cal_date
            ELSE d1.session_on_or_after END                                          AS market_date,
       e.received_at                                                                 AS mail_received_at,
       k.ticker, k.product, k.side, k.tier, k.feed_item_id, k.source_email_id, k.parsed_at
FROM hedgeye_retail k
LEFT JOIN hedgeye_emails_raw e ON e.message_id = k.source_email_id
LEFT JOIN v_clean_session_map d0 ON d0.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date
LEFT JOIN v_clean_session_map d1 ON d1.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date + 1;

CREATE OR REPLACE VIEW v_clean_hedgeye_research_notes AS
SELECT k.id,
       COALESCE((e.received_at AT TIME ZONE 'America/New_York')::date, k.signal_date) AS signal_date,
       k.signal_date                                                                 AS signal_date_raw,
       CASE WHEN e.received_at IS NULL THEN k.signal_date
            WHEN d0.is_session AND (e.received_at AT TIME ZONE 'America/New_York')::time < TIME '16:00'
                 THEN d0.cal_date
            ELSE d1.session_on_or_after END                                          AS market_date,
       e.received_at                                                                 AS mail_received_at,
       k.product, k.title, k.quad, k.authors, k.tickers_mentioned, k.body_chars, k.feed_item_id,
       k.source_email_id, k.parsed_at, k.tilt_target_quads, k.effective_from_date, k.full_report_url
FROM hedgeye_research_notes k
LEFT JOIN hedgeye_emails_raw e ON e.message_id = k.source_email_id
LEFT JOIN v_clean_session_map d0 ON d0.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date
LEFT JOIN v_clean_session_map d1 ON d1.cal_date = (e.received_at AT TIME ZONE 'America/New_York')::date + 1;

-- ---------------------------------------------------------------------------------------
-- 4. Duplicates: one row per natural key, the latest kept.
-- ---------------------------------------------------------------------------------------
-- One mention per ticker + ET day + source + position. n_mentions keeps the count.
CREATE OR REPLACE VIEW v_clean_hedgeye_ticker_history AS
SELECT DISTINCT ON (t.ticker, (t.seen_at AT TIME ZONE 'America/New_York')::date, t.source, t.position)
       t.*,
       (t.seen_at AT TIME ZONE 'America/New_York')::date AS seen_date_et,
       count(*) OVER (PARTITION BY t.ticker, (t.seen_at AT TIME ZONE 'America/New_York')::date,
                                   t.source, t.position) AS n_mentions
FROM hedgeye_ticker_history t
ORDER BY t.ticker, (t.seen_at AT TIME ZONE 'America/New_York')::date, t.source, t.position,
         t.seen_at DESC, t.id DESC;

CREATE OR REPLACE VIEW v_clean_hedgeye_inflation_nowcast AS
SELECT DISTINCT ON (n.signal_date) n.*
FROM hedgeye_inflation_nowcast n
ORDER BY n.signal_date, n.parsed_at DESC NULLS LAST, n.id DESC;

CREATE OR REPLACE VIEW v_clean_research_calls AS
SELECT DISTINCT ON (c.signal_date, c.product, c.kind, c.name, c.direction) c.*
FROM research_calls c
ORDER BY c.signal_date, c.product, c.kind, c.name, c.direction, c.digest_id DESC NULLS LAST, c.id DESC;

CREATE OR REPLACE VIEW v_clean_hedgeye_portfolio_actions AS
SELECT DISTINCT ON (a.action_date, a.ticker, a.action, a.bps) a.*
FROM hedgeye_portfolio_actions a
ORDER BY a.action_date, a.ticker, a.action, a.bps, a.captured_at DESC NULLS LAST, a.id DESC;

CREATE OR REPLACE VIEW v_clean_hedgeye_the_call AS
SELECT DISTINCT ON (c.signal_date, c.ticker, c.side) c.*
FROM hedgeye_the_call c
ORDER BY c.signal_date, c.ticker, c.side, c.parsed_at DESC NULLS LAST, c.id DESC;

-- The event time moved and the old row stayed: latest per UTC day + country + event.
CREATE OR REPLACE VIEW v_clean_sg_events AS
SELECT DISTINCT ON ((e.event_at AT TIME ZONE 'UTC')::date, e.country, e.event) e.*
FROM sg_events e
ORDER BY (e.event_at AT TIME ZONE 'UTC')::date, e.country, e.event, e.updated_at DESC NULLS LAST, e.event_at DESC;

-- A forming candle read more than once: the last capture.
CREATE OR REPLACE VIEW v_clean_sg_hiro_candles AS
SELECT DISTINCT ON (h.symbol, h.acc_type, h.origin, h.filtered, h.candle_ms, h.candle_at) h.*
FROM sg_hiro_candles h
ORDER BY h.symbol, h.acc_type, h.origin, h.filtered, h.candle_ms, h.candle_at, h.captured_at DESC;

CREATE OR REPLACE VIEW v_clean_sg_stream_prices AS
SELECT DISTINCT ON (p.symbol, p.candle_ms, p.candle_at) p.*
FROM sg_stream_prices p
ORDER BY p.symbol, p.candle_ms, p.candle_at, p.captured_at DESC;

CREATE OR REPLACE VIEW v_clean_sg_earnings AS
SELECT DISTINCT ON (g.sym, g.earn_day) g.*
FROM sg_earnings g
ORDER BY g.sym, g.earn_day, g.captured_at DESC;

-- One alert per ticker + boundary + ET day it fired. fired_date_et is the event day;
-- signal_date stays as "the range's date" (range_date repeats it under a clearer name).
CREATE OR REPLACE VIEW v_clean_alerts_fired AS
SELECT DISTINCT ON (a.ticker, a.boundary, (a.fired_at AT TIME ZONE 'America/New_York')::date)
       a.*,
       (a.fired_at AT TIME ZONE 'America/New_York')::date AS fired_date_et,
       a.signal_date                                     AS range_date
FROM alerts_fired a
ORDER BY a.ticker, a.boundary, (a.fired_at AT TIME ZONE 'America/New_York')::date, a.fired_at DESC, a.id DESC;

-- ---------------------------------------------------------------------------------------
-- 5. Symbols: what USD, BTC, ETH, SOL and GOLD mean in each source table.
--    clean_symbol is the prices_daily spelling to price the rows with (NULL = do not price).
--    row_filter narrows it when one table holds both meanings. map_is_wrong = symbol_map
--    sends this spelling somewhere else today (symbol_map itself is not changed here).
-- ---------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_clean_symbol_fix AS
SELECT v.source_table, v.spelling, v.row_filter, v.means, v.clean_symbol, v.asset_type,
       sm.symbol AS symbol_map_says,
       (sm.symbol IS DISTINCT FROM v.clean_symbol) AS map_is_wrong,
       v.note
FROM (VALUES
  ('hedgeye_risk_ranges', 'USD',  NULL, 'US dollar index', 'DX-Y.NYB', 'index', 'description = U.S. Dollar Index'),
  ('quote_snapshots',     'USD',  NULL, 'US dollar index', 'DX-Y.NYB', 'index', 'price 101 to 105'),
  ('alerts_fired',        'USD',  NULL, 'US dollar index', 'DX-Y.NYB', 'index', 'fired off the Hedgeye dollar range'),
  ('yahoo_snapshots',     'USD',  NULL, 'US dollar index', 'DX-Y.NYB', 'index', 'yf_symbol = DX-Y.NYB'),
  ('tv_levels',           'USD',  'tv_symbol = ''TVC:DXY''',  'US dollar index', 'DX-Y.NYB', 'index', '14 rows, 9/25 to 10/22'),
  ('tv_levels',           'USD',  'tv_symbol = ''BATS:USD''', 'ProShares Ultra Semiconductors (2x semis fund)', 'USD', 'equity', '2 rows, 10/28 and 10/29'),
  ('book_positions',      'USD',  NULL, 'ProShares Ultra Semiconductors (2x semis fund)', 'USD', 'equity', 'the fund Kris holds'),
  ('prices_daily',        'USD',  NULL, 'ProShares Ultra Semiconductors (2x semis fund)', 'USD', 'equity', NULL),
  ('spotgamma_snapshots', 'USD',  NULL, 'ProShares Ultra Semiconductors (2x semis fund)', 'USD', 'equity', NULL),
  ('mfr_snapshots',       'USD',  NULL, 'unknown: three price levels (27 to 39, 91 to 105, then the semis fund)', NULL, 'unknown', 'leave these rows out until MFR says what USD returns'),
  ('quote_snapshots',     'BTC',  'price < 1000',  'Yahoo fund trading as BTC (not the coin)', NULL, 'equity', 'rows up to 10/5; drop from coin studies'),
  ('quote_snapshots',     'BTC',  'price >= 1000', 'Bitcoin, the coin', 'BTC-USD', 'crypto', 'from 10/5'),
  ('spotgamma_snapshots', 'BTC',  NULL, 'fund trading as BTC (not the coin)', NULL, 'equity', 'price 24 to 39; no fund series in prices_daily'),
  ('yahoo_snapshots',     'BTC',  NULL, 'fund trading as BTC (not the coin)', NULL, 'equity', 'yf_symbol = BTC'),
  ('mfr_snapshots',       'BTC',  NULL, 'Bitcoin, the coin', 'BTC-USD', 'crypto', NULL),
  ('tv_levels',           'BTC',  NULL, 'Bitcoin, the coin', 'BTC-USD', 'crypto', 'BITSTAMP:BTCUSD'),
  ('quote_snapshots',     'ETH',  'price < 200',   'Yahoo fund trading as ETH (not the coin)', NULL, 'equity', 'rows up to 10/5; drop from coin studies'),
  ('quote_snapshots',     'ETH',  'price >= 200',  'Ether, the coin', 'ETH-USD', 'crypto', 'from 10/5'),
  ('spotgamma_snapshots', 'ETH',  NULL, 'fund trading as ETH (not the coin)', NULL, 'equity', 'price 15 to 27; no fund series in prices_daily'),
  ('yahoo_snapshots',     'ETH',  NULL, 'fund trading as ETH (not the coin)', NULL, 'equity', 'yf_symbol = ETH'),
  ('mfr_snapshots',       'ETH',  NULL, 'Ether, the coin', 'ETH-USD', 'crypto', NULL),
  ('tv_levels',           'ETH',  NULL, 'Ether, the coin', 'ETH-USD', 'crypto', 'BITSTAMP:ETHUSD'),
  ('mfr_snapshots',       'SOL',  NULL, 'Solana, the coin', 'SOL-USD', 'crypto', 'price 70 to 120; the map says Emeren, the stock'),
  ('spotgamma_snapshots', 'GOLD', NULL, 'the stock trading as GOLD (not the metal)', NULL, 'equity', 'price 36 to 48; no series in prices_daily'),
  ('hedgeye_risk_ranges', 'GOLD', NULL, 'gold, the metal', 'GC=F', 'future', 'description = Gold Spot Price'),
  ('alerts_fired',        'GOLD', NULL, 'gold, the metal', 'GC=F', 'future', NULL),
  ('yahoo_snapshots',     'GOLD', NULL, 'gold, the metal', 'GC=F', 'future', 'yf_symbol = GC=F'),
  ('tv_levels',           'GOLD', NULL, 'gold, the metal', 'GC=F', 'future', 'COMEX_DL:GC1!')
) AS v(source_table, spelling, row_filter, means, clean_symbol, asset_type, note)
LEFT JOIN symbol_map sm ON sm.spelling = v.spelling AND sm.scope = '';
