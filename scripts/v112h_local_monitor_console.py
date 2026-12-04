"""V112H: local Tkinter research monitor with deterministic synthetic replay.

No network, API key, account access, persistence, real-time feed or orders.
The simulated clock advances only when the operator steps or plays the demo.
"""
import argparse
from datetime import date,datetime,timedelta
from decimal import Decimal
import json
from scripts import v112g_daily_intraday_fusion as g

f=g.f;d=g.d;b=g.b
START=datetime(2026,12,7,9,tzinfo=b.TZ)
REFERENCE=date(2026,12,4)
SCENARIOS={
    "breakout":((11,99),(311,102),(611,103),(911,104),(912,108),(1211,99),(1511,98),(1527,None)),
    "holding":((1,100),(2,90),(3,105),(20,None)),
    "missing_mark":((11,99),(311,102),(611,103),(911,104),(927,None)),
}
LABELS={"breakout":"突破／追價上限／假突破","holding":"持股停損／價格回升／過期",
    "missing_mark":"其他持股缺漏行情"}
STATES={
    "WATCH_OBSERVATION":"觀察中","BREAKOUT_OBSERVATION_UNVERIFIED":"突破觀察（未驗證）",
    "ABOVE_ENTRY_CAP":"超過追價上限","BREAKOUT_RETEST_OBSERVATION":"跌回突破區",
    "STOP_REVIEW_REQUIRED":"停損事件：人工覆核","PORTFOLIO_REVIEW_REQUIRED":"資金風險覆核",
    "MARKET_OBSERVATION_UNAVAILABLE":"行情不可用","HOLDING_OBSERVATION":"持股觀察",
    "BREAKOUT_CAP_UNAVAILABLE":"缺少追價上限",
}
BREAKOUT_STATES={
    "UNAVAILABLE":"不可用","AWAITING_BASELINE":"等待基準","BELOW_BREAKOUT":"突破價以下",
    "AWAITING_SECOND_CLOSE":"等待第二根確認","ABOVE_CONFIRMED_BREAKOUT":"已觀察到確認突破",
    "ABOVE_WITHOUT_OBSERVED_CROSS":"高於突破價，未觀察到穿越",
}
EVENTS={"BREAKOUT_FIRST_CLOSE_CANDIDATE":"第一次收盤突破",
    "BREAKOUT_CONFIRMED_CANDIDATE":"兩根收盤確認","BREAKOUT_FAILED_CANDIDATE":"假突破警示",
    "BREAKOUT_REJECTED_BEFORE_CONFIRMATION":"確認前跌回","STOP_LEVEL_OBSERVED":"觸及保護價"}
def frame(event,data=None,**fields):
    return json.dumps({"event":event,"data":data,**fields})

class Demo:
    def __init__(self,scenario="breakout"):
        if scenario not in SCENARIOS:raise ValueError("DEMO_SCOPE")
        self.scenario=scenario
        self.timeline=SCENARIOS[scenario]
        self.index=0
        self.now=START
        self.serial=0
        self.volume=0
        self.points=[]
        holding=scenario=="holding"
        self.monitor=d.Monitor(d.Plan("2330",REFERENCE,START.date(),100,95,holding))
        self.positions=([f.Position("2330",100,9000,95)] if holding else
            [f.Position("2317",100,9000,85)] if scenario=="missing_mark" else [])
        self.cash=Decimal(90000) if self.positions else Decimal(100000)
        # Illustrative thresholds only, not configured account limits.
        self.limits=f.Limits(".30",".70",".03")
        self.monitor.receive(frame("authenticated",{}),self.now)
        self.monitor.receive(frame("subscribed",{"id":"synthetic","channel":"trades","symbol":"2330"}),self.now)
    @property
    def done(self):return self.index>=len(self.timeline)
    def step(self):
        if self.done:return self.view()
        sec,price=self.timeline[self.index]
        stamp=START+timedelta(seconds=sec)
        now=stamp+timedelta(seconds=1)
        if price is None:
            self.monitor.advance(now)
        else:
            self.serial+=1;self.volume+=10
            data={"symbol":"2330","type":"EQUITY","exchange":"TWSE","market":"TSE",
                "time":int(stamp.timestamp()*1000000),"serial":self.serial,
                "price":price,"size":10,"volume":self.volume}
            self.monitor.receive(frame("data",data,channel="trades",id="synthetic"),now)
            self.points.append((sec,price))
        self.now=now;self.index+=1
        return self.view()
    def view(self):
        r=g.fusion(self.monitor,self.positions,self.cash,[],self.limits,self.now,
            entry_cap=None if self.monitor.plan.holding else 105)
        return {"mode":"SYNTHETIC_REPLAY_ONLY","scenario":self.scenario,
            "simulated_at":self.now.isoformat(),"step":self.index,"total_steps":len(self.timeline),
            "done":self.done,"points":list(self.points),"fusion":r,
            "live_connections":0,"actual_predictions_issued":0,"orders_submitted":0,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

def display(view):
    if view["mode"]!="SYNTHETIC_REPLAY_ONLY":raise ValueError("DISPLAY_SCOPE")
    r=view["fusion"];m=r["monitor"];p=r["portfolio"]
    def fmt(x):
        return "未知" if x is None else format(Decimal(x),",.2f")
    def percent(x):
        return "未知" if x is None else format(100*Decimal(x),".2f")+"%"
    return {
        "clock":view["simulated_at"],
        "progress":str(view["step"])+"/"+str(view["total_steps"]),
        "state":STATES[r["status"]],
        "price":fmt(m["last_observed_price"]) if m["last_price_is_current_candidate"] else "不可用（非即時）",
        "historical_price":fmt(m["last_observed_price"]),
        "breakout":BREAKOUT_STATES[m["breakout_state"]],
        "stop":fmt(m["frozen_stop"]),
        "cap":fmt(r["entry_cap"]),
        "equity":fmt(p["equity"]),
        "pnl":fmt(p["unrealized_gross_pnl"]),
        "invested":percent(p["invested_weight"]),
        "distance":percent(p["stop_distance_weight"]),
        "score":"無即時 AI 預測",
        "unknown":"、".join(p["unknown_symbols"]) or "無",
        "stop_latched":"是（待覆核）" if m["stop_level_observed_latched"] else "否",
        "events":[(x["bar_end"],EVENTS[x["type"]]) for x in m["breakout_events_history"]]+
            ([(b.local(datetime.fromisoformat(m["stop_event_history"]["exchange_time"])).isoformat(),EVENTS["STOP_LEVEL_OBSERVED"])]
                if m["stop_event_history"] else []),
    }

def launch():
    import tkinter as tk
    from tkinter import ttk
    root=tk.Tk();root.title("台股 AI 監控中心 — V112H 離線模擬")
    root.geometry("940x680");root.minsize(780,600)
    panel=ttk.Frame(root,padding=14);panel.pack(fill="both",expand=True)
    ttk.Label(panel,text="台股 AI 監控中心",font=("Microsoft JhengHei",18,"bold")).pack(anchor="w")
    ttk.Label(panel,text="離線模擬｜不接收真實行情｜不產生買賣指令",foreground="#9a3412").pack(anchor="w",pady=(0,10))
    controls=ttk.Frame(panel);controls.pack(fill="x")
    selected=tk.StringVar(value="breakout")
    box=ttk.Combobox(controls,textvariable=selected,values=list(SCENARIOS),state="readonly",width=18)
    box.pack(side="left")
    desc=ttk.Label(controls);desc.pack(side="left",padx=8)
    fields=ttk.LabelFrame(panel,text="研究觀察",padding=10);fields.pack(fill="x",pady=10)
    labels=[("clock","模擬時間"),("progress","播放步驟"),("state","綜合狀態"),
        ("price","有效觀察價"),("historical_price","最後歷史觀察價"),("breakout","突破狀態"),
        ("stop","保護價"),("cap","追價上限"),("equity","申報組合淨值"),
        ("pnl","未實現毛損益"),("invested","股票配置"),("distance","停損距離曝險"),
        ("score","AI 狀態"),("unknown","缺漏股票"),("stop_latched","停損事件")]
    values={}
    for i,(key,title) in enumerate(labels):
        r=i//3;col=(i%3)*2
        ttk.Label(fields,text=title+"：").grid(row=r,column=col,sticky="w",pady=4)
        v=tk.StringVar();values[key]=v
        ttk.Label(fields,textvariable=v).grid(row=r,column=col+1,sticky="w",padx=(0,12))
    canvas=tk.Canvas(panel,height=170,background="#f8fafc",highlightthickness=0)
    canvas.pack(fill="x")
    log=ttk.Treeview(panel,columns=("time","event"),show="headings",height=5)
    log.heading("time",text="模擬事件時間");log.heading("event",text="歷史觀察事件（非成交）")
    log.column("time",width=280);log.column("event",width=400)
    log.pack(fill="both",expand=True,pady=8)
    ttk.Label(panel,text="所有數字皆為虛構示例；停損距離並非最大虧損。正式模型 BLOCKED。").pack(anchor="w")
    demo=Demo();timer=None
    def render():
        v=demo.view();q=display(v)
        desc.configure(text=LABELS[demo.scenario])
        for k,var in values.items():var.set(q[k])
        for item in log.get_children():log.delete(item)
        for item in q["events"]:log.insert("","end",values=item)
        canvas.delete("all")
        width=max(320,canvas.winfo_width());height=max(150,canvas.winfo_height())
        pts=v["points"]
        lo=min([90,95,100,105]+[p for _,p in pts])-2
        hi=max([90,95,100,105]+[p for _,p in pts])+2
        def y(p):return 15+(hi-p)/(hi-lo)*(height-40)
        span=max(1,demo.timeline[-1][0])
        def x(sec):return 24+sec/span*(width-75)
        for level,color in ((100,"#2563eb"),(95,"#b45309")):
            canvas.create_line(24,y(level),width-24,y(level),fill=color,dash=(4,4))
            canvas.create_text(width-8,y(level),text=str(level),fill=color,anchor="e")
        xy=[coord for sec,p in pts for coord in (x(sec),y(p))]
        if len(xy)>2:canvas.create_line(*xy,fill="#334155",width=2)
        for sec,p in pts:canvas.create_oval(x(sec)-3,y(p)-3,x(sec)+3,y(p)+3,fill="#334155",outline="")
        canvas.create_text(24,height-8,text="模擬成交觀察（時間比例）",anchor="sw",fill="#475569")
    def pause():
        nonlocal timer
        if timer is not None:root.after_cancel(timer);timer=None
    def reset(*_):
        nonlocal demo
        pause();demo=Demo(selected.get());render()
    def step():
        pause();demo.step();render()
    def play():
        nonlocal timer
        timer=None
        if not demo.done:
            demo.step();render()
            if not demo.done:timer=root.after(650,play)
    def start_play():
        pause();play()
    box.bind("<<ComboboxSelected>>",reset)
    for label,action in (("單步",step),("播放",start_play),("暫停",pause),("重設",reset)):
        ttk.Button(controls,text=label,command=action).pack(side="right",padx=3)
    canvas.bind("<Configure>",lambda event:render())
    def close():
        pause();root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    render();root.mainloop()

def selfcheck():
    results={}
    for scenario in SCENARIOS:
        demo=Demo(scenario);states=[]
        while not demo.done:
            v=demo.step();display(v);states.append(v["fusion"]["status"])
        results[scenario]=states
    return {"status":"V112H_OFFLINE_CONSOLE_READY","scenarios":results,
        "synthetic_replay_only":True,"gui_opened":False,"live_connections":0,
        "actual_predictions_issued":0,"orders_submitted":0,"production_neon_writes":0,
        "line_messages_sent":0,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gui",action="store_true")
    x=p.parse_args()
    if x.gui:launch()
    else:print(json.dumps(selfcheck(),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
