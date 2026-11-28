-- 11/28/2026 data clean-up, step 3 second half: typed tables from the other SpotGamma feeds that
-- tools/sg_tap.js keeps whole in data/sg_tap/<date>/ (loader: tools/sg_tap_feeds.py).
--
-- Every table carries captured_at = the first read that showed that value. A later read that shows a
-- DIFFERENT value for the same key is stored as a new row with its own captured_at, so nothing is
-- overwritten and two reads on one day are two points in time. A read that repeats a value already
-- stored adds no row; every read is still listed in sg_tap_feed_reads.

CREATE TABLE IF NOT EXISTS sg_tap_decoded_files (
    file text NOT NULL, decoder text NOT NULL, done_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (file, decoder)
);

CREATE TABLE IF NOT EXISTS sg_tap_feed_reads (
    feed text NOT NULL, captured_at timestamptz NOT NULL, sym text NOT NULL DEFAULT '', q text NOT NULL DEFAULT '',
    sha1 text NOT NULL, data_at timestamptz NOT NULL, n_rows int, file text NOT NULL, line int NOT NULL,
    PRIMARY KEY (file, line)
);
CREATE INDEX IF NOT EXISTS sg_tap_feed_reads_feed_time ON sg_tap_feed_reads (feed, captured_at);

-- HIRO Stock Screener: the whole screen (about 400 names) at each read. Feed: page state hiro_screener.
CREATE TABLE IF NOT EXISTS sg_hiro_screener (
    sym text NOT NULL, captured_at timestamptz NOT NULL, company text, sector text,
    signal double precision, d1_low double precision, d1_cur double precision, d1_high double precision,
    d5_low double precision, d5_high double precision, d30_low double precision, d30_high double precision,
    price double precision, last_close double precision, price_chg_pct double precision,
    PRIMARY KEY (sym, captured_at)
);
CREATE INDEX IF NOT EXISTS sg_hiro_screener_time ON sg_hiro_screener (captured_at);

-- HIRO flow per name in 5-second steps, calls and puts apart (feed /v4/latestHiro: the last 30 minutes
-- of each name the screener shows). Each value is the flow inside that 5-second step, not a running total.
CREATE TABLE IF NOT EXISTS sg_hiro_flow (
    sym text NOT NULL, series text NOT NULL DEFAULT 'all', point_at timestamptz NOT NULL, cp text NOT NULL,
    mid_signal double precision, gamma_signal double precision, vega_signal double precision,
    stock_price double precision, captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, series, point_at, cp, captured_at)
);

-- HIRO candles (stream /delta_signal): per symbol ("S&P 500", "S&P Equities" ...), Calls / Puts / Total.
-- Each candle starts at 0: high, low and close are the flow inside that candle; n = prints counted.
CREATE TABLE IF NOT EXISTS sg_hiro_candles (
    symbol text NOT NULL, acc_type text NOT NULL, origin text NOT NULL DEFAULT '', filtered text NOT NULL DEFAULT '',
    candle_ms int NOT NULL, candle_at timestamptz NOT NULL,
    o double precision, h double precision, l double precision, c double precision, n double precision,
    captured_at timestamptz NOT NULL,
    PRIMARY KEY (symbol, acc_type, origin, filtered, candle_ms, candle_at, captured_at)
);

-- Price candles from the same stream (stream /prices).
CREATE TABLE IF NOT EXISTS sg_stream_prices (
    symbol text NOT NULL, candle_ms int NOT NULL, candle_at timestamptz NOT NULL,
    o double precision, h double precision, l double precision, c double precision, v double precision,
    captured_at timestamptz NOT NULL,
    PRIMARY KEY (symbol, candle_ms, candle_at, captured_at)
);

-- TRACE heatmap (stream /v2/open_interest/intraday_gamma): the model run at model_at gives a gamma value
-- for each price level (spot) at each time on the chart (proj_at).
CREATE TABLE IF NOT EXISTS sg_trace_heatmap (
    sym text NOT NULL, actor text NOT NULL DEFAULT '', model_at timestamptz NOT NULL, proj_at timestamptz NOT NULL,
    spot double precision NOT NULL, gamma double precision, captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, actor, model_at, proj_at, spot, captured_at)
);

-- TRACE strike bars (stream /v2/open_interest/intraday_strike_bars): per strike per model run, the value
-- held by each market actor, all expiries and same-day expiry (_0) apart. bar_type says which greek.
CREATE TABLE IF NOT EXISTS sg_trace_strike_bars (
    sym text NOT NULL, bar_type text NOT NULL, model_at timestamptz NOT NULL, strike double precision NOT NULL,
    bd double precision, cust double precision, firm double precision, mm double precision, procust double precision,
    bd_0 double precision, cust_0 double precision, firm_0 double precision, mm_0 double precision,
    procust_0 double precision, captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, bar_type, model_at, strike, captured_at)
);

-- TRACE reference statistics (stream /v2/open_interest/intraday_stats): the look-back distributions the
-- page colours its lenses with. One row per leaf number.
CREATE TABLE IF NOT EXISTS sg_trace_stats (
    sym text NOT NULL, stat_date date NOT NULL, metric text NOT NULL, lookback text NOT NULL, actor text NOT NULL,
    series text NOT NULL, stat text NOT NULL, value double precision, captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, stat_date, metric, lookback, actor, series, stat, captured_at)
);

-- Equity Hub, Put & Call Impact (/synth_oi/v1/chart_data): per strike.
CREATE TABLE IF NOT EXISTS sg_eh_strikes (
    sym text NOT NULL, captured_at timestamptz NOT NULL, strike double precision NOT NULL, asof_date date,
    oi_puts double precision, oi_calls double precision, oi_chg_puts double precision, oi_chg_calls double precision,
    netpos_puts double precision, netpos_calls double precision,
    delta_all_puts double precision, delta_all_calls double precision,
    delta_monthly_puts double precision, delta_monthly_calls double precision,
    delta_ne_puts double precision, delta_ne_calls double precision,
    gamma_all_puts double precision, gamma_all_calls double precision,
    gamma_monthly_puts double precision, gamma_monthly_calls double precision,
    gamma_ne_puts double precision, gamma_ne_calls double precision,
    PRIMARY KEY (sym, captured_at, strike)
);

-- Equity Hub, the same feed's curves: total delta and gamma by price level.
CREATE TABLE IF NOT EXISTS sg_eh_curves (
    sym text NOT NULL, captured_at timestamptz NOT NULL, spot double precision NOT NULL, asof_date date,
    delta_all double precision, delta_monthly double precision, delta_ne double precision,
    gamma_all double precision, gamma_monthly double precision, gamma_ne double precision,
    PRIMARY KEY (sym, captured_at, spot)
);

-- Equity Hub, Risk Reversal history per name (/v1/rr).
CREATE TABLE IF NOT EXISTS sg_eh_rr (
    sym text NOT NULL, trade_date date NOT NULL, rr double precision, upx double precision,
    captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, trade_date, captured_at)
);

-- Scanners, Explorer View (/v1/compass and /v1/compass_hist).
CREATE TABLE IF NOT EXISTS sg_compass (
    sym text NOT NULL, x_param text NOT NULL DEFAULT '', price double precision, rsi double precision,
    bollinger_band double precision, captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, x_param, captured_at)
);
CREATE TABLE IF NOT EXISTS sg_compass_hist (
    sym text NOT NULL, trade_date date NOT NULL, iv_rank double precision, skew_rank double precision,
    cws double precision, pws double precision, atm_iv30 double precision, rv30 double precision,
    captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, trade_date, captured_at)
);

-- Earnings with the options-implied move (/v1/earnings per name, /v1/free_earnings for the week).
CREATE TABLE IF NOT EXISTS sg_earnings (
    sym text NOT NULL, earn_day date NOT NULL, earn_utc timestamptz, company text, period text, confirmed text,
    implied_move double precision, cv double precision, pv double precision, activity_factor double precision,
    in_hiro text, source text, captured_at timestamptz NOT NULL,
    PRIMARY KEY (sym, earn_day, captured_at)
);
