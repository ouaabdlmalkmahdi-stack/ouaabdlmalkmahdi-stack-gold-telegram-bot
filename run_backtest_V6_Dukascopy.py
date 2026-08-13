#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MEHDI GOLD AI PRO V6 - Dukascopy Backtester

Downloads XAUUSD M5 and M15 from Dukascopy through dukascopy-node,
runs the V6 entry model without look-ahead, and writes:
  reports/v6_report.html
  reports/v6_report.json
  reports/v6_trades.csv

Requirements:
  Python 3.10+
  pandas, numpy
  Node.js + npm/npx

Example:
  python run_backtest.py --from 2026-01-01 --to 2026-08-01
"""

import argparse, json, os, re, subprocess, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "backtest_data"
REPORTS = ROOT / "reports"

SL, TP1, TP2, TP3 = 20.0, 6.0, 12.0, 20.0
MAX_MINUTES = 45
COOLDOWN = 10
MAX_TRADES_DAY = 6

def run(cmd):
    print(">", " ".join(map(str, cmd)))
    p = subprocess.run(cmd, cwd=ROOT, text=True)
    if p.returncode:
        raise SystemExit(p.returncode)

def download(tf, start, end):
    DATA.mkdir(exist_ok=True)
    out = DATA / tf
    out.mkdir(exist_ok=True)
    # dukascopy-node is the downloader used by this package.
    cmd = [
        "npx", "--yes", "dukascopy-node@latest",
        "-i", "xauusd",
        "-from", start,
        "-to", end,
        "-t", tf,
        "-f", "csv",
        "-o", str(out),
    ]
    run(cmd)
    files = sorted(out.rglob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No Dukascopy {tf} CSV was produced in {out}")
    frames = []
    for f in files:
        try:
            frames.append(read_csv(f))
        except Exception:
            pass
    if not frames:
        raise RuntimeError(f"Could not parse any {tf} CSV files.")
    df = pd.concat(frames, ignore_index=True)
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    return df

def read_csv(path):
    raw = pd.read_csv(path)
    cols = {str(c).lower().strip(): c for c in raw.columns}
    def find(*names):
        for n in names:
            if n in cols: return cols[n]
        return None
    tc = find("timestamp","time","datetime","date")
    oc, hc, lc, cc = find("open"), find("high"), find("low"), find("close")
    vc = find("volume","vol")
    if not all([tc,oc,hc,lc,cc]):
        # Some dukascopy-node versions use epoch milliseconds.
        raise ValueError(f"Unknown columns in {path}: {list(raw.columns)}")
    x = pd.DataFrame({
        "time": pd.to_datetime(raw[tc], utc=True, errors="coerce"),
        "open": pd.to_numeric(raw[oc], errors="coerce"),
        "high": pd.to_numeric(raw[hc], errors="coerce"),
        "low": pd.to_numeric(raw[lc], errors="coerce"),
        "close": pd.to_numeric(raw[cc], errors="coerce"),
        "volume": pd.to_numeric(raw[vc], errors="coerce") if vc else 1.0,
    })
    return x.dropna(subset=["time","open","high","low","close"])

def ema(s,n): return s.ewm(span=n,adjust=False).mean()

def rsi(s,n=14):
    d=s.diff()
    g=d.clip(lower=0)
    l=-d.clip(upper=0)
    ag=g.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    al=l.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    return (100-(100/(1+ag/al.replace(0,np.nan)))).fillna(50)

def atr(df,n=14):
    p=df.close.shift(1)
    tr=pd.concat([(df.high-df.low),(df.high-p).abs(),(df.low-p).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False,min_periods=n).mean()

def adx(df,n=14):
    up=df.high.diff(); dn=-df.low.diff()
    plus=pd.Series(np.where((up>dn)&(up>0),up,0.0),index=df.index)
    minus=pd.Series(np.where((dn>up)&(dn>0),dn,0.0),index=df.index)
    p=df.close.shift(1)
    tr=pd.concat([(df.high-df.low),(df.high-p).abs(),(df.low-p).abs()],axis=1).max(axis=1)
    av=tr.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    pdi=100*plus.ewm(alpha=1/n,adjust=False,min_periods=n).mean()/av
    mdi=100*minus.ewm(alpha=1/n,adjust=False,min_periods=n).mean()/av
    dx=100*(pdi-mdi).abs()/(pdi+mdi).replace(0,np.nan)
    return dx.ewm(alpha=1/n,adjust=False,min_periods=n).mean()

def prep(df):
    x=df.copy().set_index("time")
    x["EMA20"]=ema(x.close,20); x["EMA50"]=ema(x.close,50); x["EMA200"]=ema(x.close,200)
    x["RSI"]=rsi(x.close); fast=ema(x.close,12); slow=ema(x.close,26)
    x["MACD"]=fast-slow; x["MACD_SIGNAL"]=ema(x.MACD,9)
    x["ATR"]=atr(x); x["ADX"]=adx(x)
    vol=x.volume.fillna(0)
    if vol.sum()==0: vol=pd.Series(1.0,index=x.index)
    typ=(x.high+x.low+x.close)/3
    day=x.index.tz_convert("Africa/Casablanca").normalize()
    x["VWAP"]=(typ*vol).groupby(day).cumsum()/vol.groupby(day).cumsum()
    return x

def score_at(i, d5, d15):
    c=d5.iloc[i]
    t=c.name
    # latest M15 candle already CLOSED at/before this M5 candle
    pos=d15.index.searchsorted(t, side="right")-1
    if pos < 220 or i < 220: return None
    h=d15.iloc[pos]
    if not np.isfinite([c.EMA20,c.EMA50,c.EMA200,c.RSI,c.MACD,c.MACD_SIGNAL,c.ATR,c.ADX,h.EMA20,h.EMA50,h.EMA200]).all():
        return None
    if c.ADX < 25 or c.ATR <= 0: return None

    hour=t.tz_convert("Africa/Casablanca").hour + t.tz_convert("Africa/Casablanca").minute/60
    threshold=80 if 6 <= hour < 20 else 90

    out=[]
    for direction in ("BUY","SELL"):
        s=0
        if direction=="BUY":
            if c.EMA20>c.EMA50>c.EMA200 and h.EMA20>h.EMA50 and h.close>h.EMA200: s+=25
        else:
            if c.EMA20<c.EMA50<c.EMA200 and h.EMA20<h.EMA50 and h.close<h.EMA200: s+=25

        recent=d5.iloc[i-10:i]
        if direction=="BUY":
            sweep=d5.iloc[i-1].low < recent.low.min()
            disp=c.close>d5.iloc[i-1].high and c.close>c.open
        else:
            sweep=d5.iloc[i-1].high > recent.high.max()
            disp=c.close<d5.iloc[i-1].low and c.close<c.open
        if sweep and disp: s+=25

        if (direction=="BUY" and c.close>c.VWAP) or (direction=="SELL" and c.close<c.VWAP): s+=15
        if (direction=="BUY" and c.MACD>c.MACD_SIGNAL and c.RSI>=50) or (direction=="SELL" and c.MACD<c.MACD_SIGNAL and c.RSI<=50): s+=15
        if c.ADX>=25: s+=10
        if abs(c.close-c.open)>=0.30*c.ATR: s+=10
        if s>=threshold: out.append((s,direction))
    return max(out) if out else None

def simulate(d5, d15):
    trades=[]
    last_entry=None
    per_day={}
    i=220
    while i < len(d5)-1:
        sig=score_at(i,d5,d15)
        if not sig:
            i+=1; continue
        score,direction=sig
        entry_i=i+1
        entry=d5.iloc[entry_i].open
        entry_time=d5.index[entry_i]
        if last_entry is not None and (entry_time-last_entry).total_seconds()/60 < COOLDOWN:
            i+=1; continue
        day=str(entry_time.tz_convert("Africa/Casablanca").date())
        if per_day.get(day,0)>=MAX_TRADES_DAY:
            i+=1; continue
        per_day[day]=per_day.get(day,0)+1
        last_entry=entry_time

        if direction=="BUY": sl,tp1,tp2,tp3=entry-SL,entry+TP1,entry+TP2,entry+TP3
        else: sl,tp1,tp2,tp3=entry+SL,entry-TP1,entry-TP2,entry-TP3

        tp1hit=tp2hit=tp3hit=False
        realized=0.0
        remaining=1.0
        exit_reason="TIME_EXIT"
        exit_time=entry_time
        j=entry_i
        while j<len(d5):
            bar=d5.iloc[j]; exit_time=d5.index[j]
            mins=(exit_time-entry_time).total_seconds()/60
            if direction=="BUY":
                # Conservative intrabar assumption: SL is checked before targets.
                if bar.low<=sl:
                    realized += remaining*(sl-entry)
                    exit_reason="SL"
                    break
                if not tp1hit and bar.high>=tp1:
                    tp1hit=True; realized += 0.0; sl=entry
                if tp1hit and not tp2hit and bar.high>=tp2:
                    tp2hit=True; realized += 0.70*(tp2-entry); remaining=0.30
                if tp2hit and bar.high>=tp3:
                    tp3hit=True; realized += remaining*(tp3-entry); remaining=0; exit_reason="TP3"; break
            else:
                if bar.high>=sl:
                    realized += remaining*(entry-sl)
                    exit_reason="SL"
                    break
                if not tp1hit and bar.low<=tp1:
                    tp1hit=True; sl=entry
                if tp1hit and not tp2hit and bar.low<=tp2:
                    tp2hit=True; realized += 0.70*(entry-tp2); remaining=0.30
                if tp2hit and bar.low<=tp3:
                    tp3hit=True; realized += remaining*(entry-tp3); remaining=0; exit_reason="TP3"; break

            if mins>=MAX_MINUTES:
                price=bar.close
                realized += remaining*((price-entry) if direction=="BUY" else (entry-price))
                exit_reason="TIME_EXIT"; break
            j+=1

        # Normalize result: positive P&L is a win, negative is loss, zero BE.
        result="WIN" if realized>0.00001 else "LOSS" if realized<-0.00001 else "BE"
        trades.append({
            "entry_time":entry_time.isoformat(),"direction":direction,"score":score,
            "entry":round(entry,2),"exit_time":exit_time.isoformat(),
            "pnl_points":round(realized,4),"result":result,"reason":exit_reason,
            "session":"MAIN" if 6<=entry_time.tz_convert("Africa/Casablanca").hour<20 else "QUIET",
        })
        i=max(i+1,j+1)
    return pd.DataFrame(trades)

def report(trades, start, end):
    REPORTS.mkdir(exist_ok=True)
    if trades.empty:
        stats={"trades":0,"win_rate":0,"profit_factor":0,"net_points":0,"max_drawdown":0}
    else:
        wins=(trades.result=="WIN").sum(); losses=(trades.result=="LOSS").sum(); be=(trades.result=="BE").sum()
        gp=trades.loc[trades.pnl_points>0,"pnl_points"].sum()
        gl=-trades.loc[trades.pnl_points<0,"pnl_points"].sum()
        eq=trades.pnl_points.cumsum()
        dd=(eq-eq.cummax()).min()
        stats={
            "trades":int(len(trades)),"wins":int(wins),"losses":int(losses),"break_even":int(be),
            "win_rate_percent":round(100*wins/len(trades),2),
            "win_rate_excluding_be_percent":round(100*wins/max(1,wins+losses),2),
            "profit_factor":round(gp/gl,3) if gl else None,
            "net_points":round(float(trades.pnl_points.sum()),4),
            "max_drawdown_points":round(float(-dd),4),
            "start":start,"end":end
        }
        for session in ("MAIN","QUIET"):
            x=trades[trades.session==session]
            stats[session.lower()]={"trades":int(len(x)),"wins":int((x.result=="WIN").sum()),"losses":int((x.result=="LOSS").sum()),
                "win_rate_percent":round(100*(x.result=="WIN").sum()/len(x),2) if len(x) else 0,
                "net_points":round(float(x.pnl_points.sum()),4) if len(x) else 0}
    trades.to_csv(REPORTS/"v6_trades.csv",index=False)
    (REPORTS/"v6_report.json").write_text(json.dumps(stats,indent=2),encoding="utf-8")
    rows="".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k,v in stats.items() if not isinstance(v,dict))
    html=f"""<!doctype html><html><head><meta charset='utf-8'><title>MEHDI GOLD AI PRO V6 Backtest</title>
    <style>body{{font-family:Arial;margin:30px}}table{{border-collapse:collapse}}td{{border:1px solid #ccc;padding:8px}}</style></head>
    <body><h1>MEHDI GOLD AI PRO V6 — Backtest</h1><p>Data: Dukascopy XAUUSD M5 + M15</p><table>{rows}</table>
    <h2>Session breakdown</h2><pre>{json.dumps({k:v for k,v in stats.items() if isinstance(v,dict)},indent=2)}</pre>
    <p>Important: historical performance is not a guarantee of future results.</p></body></html>"""
    (REPORTS/"v6_report.html").write_text(html,encoding="utf-8")
    return stats

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--from",dest="start",default="2026-01-01")
    ap.add_argument("--to",dest="end",default="2026-08-01")
    ap.add_argument("--no-download",action="store_true")
    args=ap.parse_args()
    if args.no_download:
        m5=read_csv(next((DATA/"m5").rglob("*.csv")))
        m15=read_csv(next((DATA/"m15").rglob("*.csv")))
    else:
        m5=download("m5",args.start,args.end)
        m15=download("m15",args.start,args.end)
    m5=prep(m5); m15=prep(m15)
    trades=simulate(m5,m15)
    stats=report(trades,args.start,args.end)
    print(json.dumps(stats,indent=2))
    print(f"\nReport: {REPORTS/'v6_report.html'}")
    print(f"Trades: {REPORTS/'v6_trades.csv'}")

if __name__=="__main__":
    main()
