// tools/sg_tape_full.js - the WHOLE SpotGamma tape above a premium floor, with side (Kris 12/6/2026: "yes, build it").
//
// The 15-minute read (tools/sg_tape_capture.js) keeps only the ~500 latest prints the grid shows: 0.1% of a day's
// premium. This pages the tape's own feed (/sg/tns_feed on api.stream.spotgamma.com, the same feed the page loads)
// for every trade of $100K premium or more since the last pull. Tested 12/6 on Friday 12/4: 41,161 trades,
// $21.4B of the day's $45.0B, 42 requests of 1,000 rows, 27 seconds.
//
// Use (tape reader, the tape tab, signed in):
//   first time in a tab:   paste this file into the javascript tool (it stores itself under __sgtapefull)
//   every read after:      (0,eval)(localStorage.getItem('__sgtapefull'))
//   then, about 30-60 s later:   JSON.stringify(window.__sgTapeFull.status)   -> done:true, rows, pages, file
//   The file lands in Downloads as sg_tapefull_<YYYYMMDD>_<HHMM>.json; load it with
//   railway run py -m tools.sg_tape_full --ingest-downloads
// Options, set before the eval:  window.__sgTapeFullOpt = {from: <ms>, to: <ms>, floor: 100000}
//   (default from = the last pull's end, kept in localStorage, else 9:30 AM ET today; to = now).
//
// How it signs its requests: it listens for the page's OWN next call to that feed and repeats it with a different
// time window. The sign-in headers stay in the page's memory for that; they are never read out, stored or saved.
// It asks only for tape rows, changes no setting, and pauses 250 ms between pages.
(function sgTapeFull() {
  localStorage.setItem('__sgtapefull', '(' + sgTapeFull.toString() + ')()');
  const S = window.__sgTapeFull = window.__sgTapeFull || {};
  if (S.status && S.status.running) return 'already running: ' + JSON.stringify(S.status);
  S.status = { running: true, done: false, pages: 0, rows: 0, err: null, file: null };
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // MessagePack reader (the feed answers in MessagePack). 64-bit ids come back as strings so no digit is lost.
  const unpack = buf => {
    const d = new DataView(buf.buffer, buf.byteOffset, buf.byteLength), td = new TextDecoder();
    let p = 0;
    const str = n => { const s = td.decode(buf.subarray(p, p + n)); p += n; return s; };
    const arr = n => { const a = []; for (let i = 0; i < n; i++) a.push(rd()); return a; };
    const map = n => { const o = {}; for (let i = 0; i < n; i++) { const k = rd(); o[k] = rd(); } return o; };
    const big = v => (v <= 9007199254740991n && v >= -9007199254740991n ? Number(v) : v.toString());
    const rd = () => {
      const b = buf[p++];
      if (b < 0x80) return b; if (b < 0x90) return map(b & 15); if (b < 0xa0) return arr(b & 15);
      if (b < 0xc0) return str(b & 31); if (b >= 0xe0) return b - 256;
      let n, v;
      switch (b) {
        case 0xc0: return null; case 0xc2: return false; case 0xc3: return true;
        case 0xc4: n = buf[p++]; p += n; return null;
        case 0xc5: n = d.getUint16(p); p += 2 + n; return null;
        case 0xc6: n = d.getUint32(p); p += 4 + n; return null;
        case 0xca: v = d.getFloat32(p); p += 4; return v;
        case 0xcb: v = d.getFloat64(p); p += 8; return v;
        case 0xcc: return buf[p++];
        case 0xcd: v = d.getUint16(p); p += 2; return v;
        case 0xce: v = d.getUint32(p); p += 4; return v;
        case 0xcf: v = d.getBigUint64(p); p += 8; return big(v);
        case 0xd0: v = d.getInt8(p); p += 1; return v;
        case 0xd1: v = d.getInt16(p); p += 2; return v;
        case 0xd2: v = d.getInt32(p); p += 4; return v;
        case 0xd3: v = d.getBigInt64(p); p += 8; return big(v);
        case 0xd9: return str(buf[p++]);
        case 0xda: n = d.getUint16(p); p += 2; return str(n);
        case 0xdb: n = d.getUint32(p); p += 4; return str(n);
        case 0xdc: n = d.getUint16(p); p += 2; return arr(n);
        case 0xdd: n = d.getUint32(p); p += 4; return arr(n);
        case 0xde: n = d.getUint16(p); p += 2; return map(n);
        case 0xdf: n = d.getUint32(p); p += 4; return map(n);
        default: throw new Error('unpack: byte ' + b.toString(16) + ' at ' + p);
      }
    };
    return rd();
  };

  // 1. hear the page's own feed request once (kept in memory only)
  if (!window.__sgTapeFullHear) {
    const of = window.fetch;
    window.__sgTapeFullHear = true;
    window.fetch = function (input, init) {
      try {
        const url = typeof input === 'string' ? input : input.url;
        if (/\/sg\/tns_feed/.test(url) && typeof input === 'string') S.req = { url, init };
      } catch (e) { /* never break the page */ }
      return of.apply(this, arguments);
    };
  }
  const bounce = async () => {          // leave the tape page and come back without a reload: the page re-asks the feed
    history.pushState({}, '', '/home'); dispatchEvent(new PopStateEvent('popstate')); await sleep(3500);
    history.pushState({}, '', '/tape'); dispatchEvent(new PopStateEvent('popstate'));
    for (let i = 0; i < 40 && !S.req; i++) await sleep(500);
  };

  const etParts = ms => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric',
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
    .formatToParts(new Date(ms)).reduce((a, x) => (a[x.type] = x.value, a), {});

  (async () => {
    try {
      if (!S.req) await bounce();
      if (!S.req) throw new Error('the page never asked the tape feed (signed out, or the page changed)');
      const opt = window.__sgTapeFullOpt || {};
      const now = Date.now(), e = etParts(now);
      // 9:30 AM ET today, in ms: take "now" and subtract the ET time of day
      const open = now - ((Number(e.hour) % 24) * 60 + Number(e.minute)) * 60000 + 570 * 60000 - (now % 60000);
      const last = Number(localStorage.getItem('__sgtapefull_last') || 0);
      const from = opt.from || (last > open ? last : open), to = opt.to || now, floor = opt.floor || 100000;
      const filters = [{ field: 'ts', value: from, id: 'min_date_time', operator: '>=' },
        { field: 'ts', value: to, id: 'max_date_time', operator: '<=' },
        { field: 'premium', value: floor, id: 'min_premium', operator: '>=' }];
      const rows = [];
      for (let off = 0; S.status.pages < 150;) {
        const u = new URL(S.req.url);
        u.searchParams.set('filters', JSON.stringify(filters)); u.searchParams.set('sorting', '[]');
        u.searchParams.set('offset', String(off)); u.searchParams.set('limit', '1000');
        const res = await fetch(u.toString(), S.req.init);
        if (res.status === 401 || res.status === 403) { S.req = null; throw new Error('sign-in expired (' + res.status + '): run it again'); }
        if (res.status !== 200) throw new Error('feed answered ' + res.status);
        const page = unpack(new Uint8Array(await res.arrayBuffer()));
        if (!Array.isArray(page) || !page.length) break;
        for (const r of page) rows.push(r);
        S.status.pages++; S.status.rows = rows.length; off += page.length;
        if (page.length < 1000) break;
        await sleep(250);
      }
      const f = etParts(to), stamp = `${f.year}${f.month}${f.day}_${f.hour}${f.minute}`;
      const body = JSON.stringify({ read_at: new Date(now).toISOString(), from, to, floor, capped: S.status.pages >= 150,
        cols: 'underlying,ts,delta,gamma,vega,stock_price,tns,expiry,strike,size,flags,cond,price,bid,ask,ivol,x16,daily_vol,prev_oi,premium',
        rows });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([body], { type: 'application/json' }));
      a.download = `sg_tapefull_${stamp}.json`;
      document.body.appendChild(a); a.click(); a.remove();
      if (!opt.to) localStorage.setItem('__sgtapefull_last', String(to));
      Object.assign(S.status, { running: false, done: true, file: a.download, from, to, floor, bytes: body.length });
    } catch (err) {
      Object.assign(S.status, { running: false, done: false, err: String(err && err.message || err) });
    }
  })();
  return 'started';
})()
