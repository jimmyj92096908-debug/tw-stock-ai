"""V112M: Tkinter multi-symbol monitoring and segmented candle replay.

Synthetic events only. Reuses V112K routing and V112L recovery; never opens
a socket. Charts show observed, time-finalized buckets from ONE generation.
No interpolation across missing buckets or reconnects, no live predictions.
"""
import argparse
from datetime import datetime,timedelta
from decimal import Decimal
import json
from copy import deepcopy
from scripts import v112l_bounded_reconnect_research as l

k=l.k;b=l.b
START=datetime(2026,12,7,9,tzinfo=b.TZ)
WATCH=(("2330","twse"),("6488","tpex"))
# Illustrative prices, not historical or live market data.
TIMELINE=[
    (0,"connect",None,None),
    (1,"trade","2330",100),(2,"trade","6488",500),
    (61,"trade","2330",102),(62,"trade","6488",498),
    (121,"trade","2330",101),(122,"trade","6488",502),
    (181,"trade","2330",104),(182,"trade","6488",501),
    (241,"trade","2330",103),(242,"trade","6488",503),
    (301,"trade","2330",106),(302,"trade","6488",504),
    (311,"advance",None,None),(315,"disconnect",None,None),
    (320,"connect",None,None),
    (321,"trade","2330",108),(322,"trade","6488",495),
    (361,"trade","2330",107),(362,"trade","6488",497),
    (421,"trade","2330",109),(422,"trade","6488",496),
    (440,"advance",None,None),(450,"stop",None,None)]
PERIODS=(1,5,15,60)

def frame(event,data=None,**fields):
    return json.dumps({"event":event,"data":data,**fields})

def observed_bars(router):
    out={}
    for sid,child in router.children.items():
        rows=child.bars.closed if child.bars is not None else []
        out[sid]=[{"period":r["period_minutes"],"start":r["start"].isoformat(),
            "end":r["end"].isoformat(),**{key:str(r[key]) for key in ("open","high","low","close")},
            "volume":r["volume_observed_units"],
            "partial_start":r["connected_after_bucket_start"],
            "short_tail":r["short_session_tail"],"completeness_verified":False}
            for r in rows]
    return out

class Demo:
    def __init__(self):
        self.recovery=l.Recovery(WATCH,START)
        self.index=0;self.now=START;self.serial={};self.archive={}
    @property
    def done(self):return self.index==len(TIMELINE)
    def step(self):
        if self.done:return self.view()
        sec,kind,sid,price=TIMELINE[self.index]
        stamp=START+timedelta(seconds=sec)
        now=stamp+timedelta(seconds=1) if kind=="trade" else stamp
        g=self.recovery.generation
        if kind=="connect":
            g=self.recovery.open_attempt(now)
            self.serial={s:0 for s,_ in WATCH}
            request=self.recovery.receive(g,frame("authenticated",{}),now)
            if request["data"]!={"channel":"trades","symbols":[s for s,_ in WATCH]}:
                raise ValueError("DEMO_SUBSCRIPTION_PARITY")
            entries=[{"symbol":s,"id":f"demo-{g}-{s}","channel":"trades"} for s,_ in WATCH]
            self.recovery.receive(g,frame("subscribed",entries),now)
        elif kind=="trade":
            self.serial[sid]+=1
            n=self.serial[sid]
            exchange,market=k.MARKETS[dict(WATCH)[sid]]
            data={"symbol":sid,"type":"EQUITY","exchange":exchange,"market":market,
                "time":int(stamp.timestamp()*1000000),"serial":n,
                "price":price,"size":10,"volume":10*n}
            self.recovery.receive(g,frame("data",data,id=f"demo-{g}-{sid}",channel="trades"),now)
        elif kind=="advance":
            self.recovery.advance(g,now)
        elif kind in ("disconnect","stop"):
            self.archive[g]=observed_bars(self.recovery.router)
            self.recovery.disconnect(g,"CONNECTION_CLOSED" if kind=="disconnect" else "USER_STOP",
                now,socket_closed_declared=True)
        else:raise ValueError("DEMO_EVENT")
        self.now=now;self.index+=1
        return self.view()
    def view(self):
        q=self.recovery.snapshot(self.now)
        segments=deepcopy(self.archive)
        if self.recovery.router is not None:
            segments[self.recovery.generation]=observed_bars(self.recovery.router)
        return {"mode":"SYNTHETIC_MULTI_REPLAY_ONLY","step":self.index,"total_steps":len(TIMELINE),
            "simulated_at":self.now.isoformat(),"done":self.done,
            "recovery":q,"segments":segments,"live_connections":0,
            "actual_predictions_issued":0,"orders_submitted":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

def chart_data(view,symbol,period,generation):
    if view["mode"]!="SYNTHETIC_MULTI_REPLAY_ONLY":raise ValueError("DISPLAY_SCOPE")
    if symbol not in dict(WATCH) or type(period) is not int or period not in PERIODS:
        raise ValueError("CHART_SCOPE")
    if type(generation) is not int or generation not in view["segments"]:
        raise ValueError("GENERATION_SCOPE")
    rows=sorted((r for r in view["segments"][generation][symbol] if r["period"]==period),
        key=lambda r:r["start"])
    return {"generation":generation,"symbol":symbol,"period":period,"rows":deepcopy(rows),
        "active":bool(view["recovery"]["active_segment"] is not None
            and generation==view["recovery"]["generation"]),
        "segments_merged":False,"completeness_verified":False}

def display_rows(view):
    q=view["recovery"];active=q["active_segment"]
    rows=[]
    for sid,market in WATCH:
        r=active["symbols"][sid] if active else None
        last=r["historical_price"] if r else None
        generation=q["generation"] if last is not None else None
        if last is None:
            for retired in reversed(q["retired_segments"]):
                value=retired["symbols"][sid]["historical_price"]
                if value is not None:
                    last=value;generation=retired["generation"];break
        rows.append({"symbol":sid,"market":market,
            "current":r["current_observed_price"] if r else None,
            "historical":last,"historical_generation":generation,
            "age":r["timestamp_age_seconds"] if r else None,
            "current_segment_trades":r["accepted_trades"] if r else 0,
            "anomalies":len(r["current_anomaly_candidates"]) if r else 0})
    return rows

def launch():
    import tkinter as tk
    from tkinter import ttk
    root=tk.Tk();root.title("台股 AI 多檔監控中心 — V112M 離線模擬")
    root.geometry("1020x700");root.minsize(850,600)
    panel=ttk.Frame(root,padding=12);panel.pack(fill="both",expand=True)
    ttk.Label(panel,text="多檔股票監控中心",font=("Microsoft JhengHei",18,"bold")).pack(anchor="w")
    ttk.Label(panel,text="離線模擬｜虛構成交｜不連線、不下單｜正式 AI 未啟用",foreground="#9a3412").pack(anchor="w")
    status=tk.StringVar()
    ttk.Label(panel,textvariable=status).pack(anchor="w",pady=8)
    controls=ttk.Frame(panel);controls.pack(fill="x")
    demo=Demo();timer=None
    table=ttk.Treeview(panel,columns=("sid","market","current","old","gen","age","count","anomalies"),
        show="headings",height=3)
    for key,label,width in zip(table["columns"],("股票","市場","有效觀察價","最後歷史價","歷史區段","時間差秒","本段成交","異常數"),
        (80,80,130,130,90,100,100,80)):
        table.heading(key,text=label);table.column(key,width=width,stretch=True)
    table.pack(fill="x",pady=8)
    choices=ttk.Frame(panel);choices.pack(fill="x")
    selected=tk.StringVar(value="2330");period=tk.StringVar(value="1");segment=tk.StringVar(value="目前區段")
    for name,var,values in (("股票",selected,[s for s,_ in WATCH]),("分鐘",period,[str(n) for n in PERIODS])):
        ttk.Label(choices,text=name).pack(side="left",padx=4)
        box=ttk.Combobox(choices,textvariable=var,values=values,state="readonly",width=8)
        box.pack(side="left");box.bind("<<ComboboxSelected>>",lambda event:render_chart())
    ttk.Label(choices,text="圖表區段").pack(side="left",padx=4)
    segment_box=ttk.Combobox(choices,textvariable=segment,values=["目前區段"],state="readonly",width=14)
    segment_box.pack(side="left");segment_box.bind("<<ComboboxSelected>>",lambda event:render_chart())
    note=tk.StringVar()
    ttk.Label(panel,textvariable=note).pack(anchor="w",pady=4)
    canvas=tk.Canvas(panel,height=250,background="#f8fafc",highlightthickness=0)
    canvas.pack(fill="both",expand=True)
    history=ttk.Treeview(panel,columns=("gen","ended","reason"),show="headings",height=3)
    for key,label,width in (("gen","已結束區段",100),("ended","結束時間（台灣）",300),("reason","停止原因",400)):
        history.heading(key,text=label);history.column(key,width=width)
    history.pack(fill="x",pady=8)
    ttk.Label(panel,text="K 線為觀察成交，完整性與量單位未驗證；斷線前後不合併，缺漏分鐘不補值。").pack(anchor="w")
    def render_chart():
        canvas.delete("all");v=demo.view();q=v["recovery"]
        g=q["generation"] if segment.get()=="目前區段" and q["active_segment"] else None
        if segment.get()!="目前區段":g=int(segment.get().split()[-1])
        if g is None or g not in v["segments"]:
            note.set("目前沒有可用區段；可選擇已結束區段檢視歷史。");return
        z=chart_data(v,selected.get(),int(period.get()),g);rows=z["rows"]
        note.set(f'區段 {g}｜'+("目前觀察" if z["active"] else "歷史區段")+
            f'｜{z["period"]} 分鐘｜{len(rows)} 根時間已結束、完整性未驗證 K 線')
        if not rows:
            canvas.create_text(20,20,text="尚無此週期已結束的觀察 K 線",anchor="nw",fill="#475569");return
        w=max(300,canvas.winfo_width());h=max(150,canvas.winfo_height())
        prices=[float(Decimal(r[key])) for r in rows for key in ("high","low")]
        lo=min(prices);hi=max(prices);pad=max((hi-lo)*.1,1)
        lo-=pad;hi+=pad
        origin=datetime.fromisoformat(rows[0]["start"])
        seconds=z["period"]*60
        span=max(seconds,(datetime.fromisoformat(rows[-1]["end"])-origin).total_seconds())
        def y(p):return 15+(hi-float(Decimal(p)))/(hi-lo)*(h-48)
        def x(t):return 20+(t-origin).total_seconds()/span*(w-75)
        for n in range(5):
            p=lo+(hi-lo)*n/4
            canvas.create_line(20,y(p),w-55,y(p),fill="#e2e8f0")
            canvas.create_text(w-8,y(p),text=f"{p:.2f}",anchor="e",fill="#475569")
        for r in rows:
            start=datetime.fromisoformat(r["start"]);end=datetime.fromisoformat(r["end"])
            center=x(start+(end-start)/2);half=min(14,max(2,(x(end)-x(start))*.28))
            color="#b91c1c" if Decimal(r["close"])>=Decimal(r["open"]) else "#15803d"
            canvas.create_line(center,y(r["high"]),center,y(r["low"]),fill=color,width=2)
            top=min(y(r["open"]),y(r["close"]));bottom=max(y(r["open"]),y(r["close"]))
            canvas.create_rectangle(center-half,top,center+half,max(top+2,bottom),
                fill="" if r["partial_start"] else color,outline=color)
        canvas.create_text(20,h-8,text=rows[0]["start"][11:16],anchor="sw",fill="#475569")
        canvas.create_text(w-55,h-8,text=rows[-1]["end"][11:16],anchor="se",fill="#475569")
    def render():
        v=demo.view();q=v["recovery"]
        status.set(f'模擬時間 {v["simulated_at"]}｜步驟 {v["step"]}/{v["total_steps"]}｜'
            f'{q["state"]}｜區段 {q["generation"]}｜重連 {q["logical_reconnects"]}/3')
        for item in table.get_children():table.delete(item)
        for r in display_rows(v):
            table.insert("","end",values=(r["symbol"],r["market"],r["current"] or "不可用",
                r["historical"] or "未知",r["historical_generation"] or "—",
                "—" if r["age"] is None else f'{r["age"]:.2f}',r["current_segment_trades"],r["anomalies"]))
        available=["目前區段"]+[f"區段 {n}" for n in sorted(v["segments"])]
        segment_box.configure(values=available)
        if segment.get() not in available:segment.set("目前區段")
        for item in history.get_children():history.delete(item)
        for r in q["retired_segments"]:history.insert("","end",values=(r["generation"],r["ended_at"],r["reason"]))
        render_chart()
    def pause():
        nonlocal timer
        if timer is not None:root.after_cancel(timer);timer=None
    def step():
        pause();demo.step();render()
    def play():
        nonlocal timer
        timer=None
        if not demo.done:
            demo.step();render()
            if not demo.done:timer=root.after(450,play)
    def start_play():
        pause();play()
    def reset():
        nonlocal demo
        pause();demo=Demo();segment.set("目前區段");render()
    for name,fn in (("單步",step),("播放",start_play),("暫停",pause),("重設",reset)):
        ttk.Button(controls,text=name,command=fn).pack(side="left",padx=4)
    canvas.bind("<Configure>",lambda event:render_chart())
    def close():
        pause();root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    render();root.mainloop()

def selfcheck():
    d=Demo();states=[]
    while not d.done:
        v=d.step();states.append(v["recovery"]["state"])
    v=d.view()
    return {"status":"V112M_OFFLINE_MULTI_CONSOLE_READY","synthetic_replay_only":True,
        "symbols":len(WATCH),"steps":len(TIMELINE),"segments":len(v["segments"]),
        "logical_reconnects":v["recovery"]["logical_reconnects"],
        "states":states,"chart_periods":PERIODS,"segments_merged":False,"gui_opened":False,
        "live_connections":0,"actual_predictions_issued":0,"orders_submitted":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--gui",action="store_true")
    if p.parse_args().gui:launch()
    else:print(json.dumps(selfcheck(),ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":main()
