import csv,glob,os,re,sys
def num(x):
    try: return float(str(x).replace(',',''))
    except: return None
def tmin(t):
    mm=re.match(r'(\d+):(\d\d)',t); return int(mm.group(1))*60+int(mm.group(2))
print("DRIFT at ~13:00  |  PIN 14:00-15:15")
rows=[]
for f in sorted(glob.glob('data/sg_watch/watch_*.csv')):
    d=os.path.basename(f)[6:16]
    R=[r for r in csv.DictReader(open(f,encoding='utf-8',errors='replace')) if re.match(r'^\d{1,2}:\d\d',r.get('time') or '') and num(r.get('spx'))]
    if not R: continue
    for r in R: r['m']=tmin(r['time']); r['s']=num(r['spx']); r['p']=num(r.get('charm_pin'))
    last=R[-1]; close=last['s']
    # drift at the read nearest 13:00 (12:45-13:15)
    c=[r for r in R if 765<=r['m']<=795]
    dr=min(c,key=lambda r:abs(r['m']-780)) if c else None
    drift=(dr.get('drift') or '').strip() if dr else ''
    # pin trigger: two consecutive reads 14:00-15:15 with pin, within 10 pts, spx 20+ away
    trig=None; prev=None
    for r in R:
        if 840<=r['m']<=915 and r['p']:
            if prev and abs(prev['p']-r['p'])<=10 and abs(r['s']-r['p'])>=20: trig=r; break
            prev=r
        elif 840<=r['m']<=915: prev=None
    pins=[(r['time'],r['p']) for r in R if r['p'] and r['m']>=780]
    lastpin=[r for r in R if r['p'] and 840<=r['m']<=915]
    lp=lastpin[-1] if lastpin else None
    print(f"{d} close {close:.0f} ({last['time']}) | 13:00 spx {dr['s'] if dr else None} drift='{drift[:40]}' chg_to_close {close-dr['s'] if dr else None:+.0f}" if dr else f"{d} no 13:00 read")
    if lp: print(f"    last pin 14:00-15:15: {lp['time']} pin {lp['p']:.0f} spx {lp['s']:.0f} dist {lp['p']-lp['s']:+.0f} -> close-pin {close-lp['p']:+.0f}; move toward pin {'YES' if (close-lp['s'])*(lp['p']-lp['s'])>0 else 'no'} ({close-lp['s']:+.0f})")
    if trig: print(f"    TRIGGER {trig['time']} pin {trig['p']:.0f} spx {trig['s']:.0f}; close {close:.0f}; pts toward pin {(close-trig['s'])*(1 if trig['p']>trig['s'] else -1):+.0f}")
    print("    pins:",' '.join(f"{t}:{p:.0f}" for t,p in pins)[:230])
