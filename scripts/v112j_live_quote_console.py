"""V112J: local read-only single-symbol quote console.

The window starts disconnected. A live connection requires explicit free-plan
confirmation, a regular-session candidate and a masked local API key. No
portfolio values, fabricated levels, predictions, orders or saved ticks.
"""
import argparse
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
import threading
import time
from scripts import v112i_live_readonly_bridge as i

a=i.a;b=i.b

def sample(bridge,now):
    now=b.local(now)
    p=bridge.probe
    q=bridge.snapshot()
    stamp=None
    if p.last_time is not None:
        stamp=datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(microseconds=p.last_time)
    price=None if p.last_price is None else str(p.last_price)
    rows=q["bars"]["finalized"] if q["bars"] else []
    bars={}
    for r in rows:
        bars[str(r["period_minutes"])]={
            "start":r["start"].isoformat(),"end":r["end"].isoformat(),
            **{k:str(r[k]) for k in ("open","high","low","close")},
            "observed_volume":r["volume_observed_units"],
            "partial_start":r["connected_after_bucket_start"],
            "short_tail":r["short_session_tail"]}
    return {"state":"STREAM_REVIEW" if bridge.failed else
        "OBSERVING" if q["subscription_acknowledged"] else "CONNECTING",
        "sampled_at":now.isoformat(),"trade_time":b.local(stamp).isoformat() if stamp else None,
        "historical_price":price,"accepted_trades":q["observed_trades"],
        "latest_finalized_bars":bars,
        "anomaly_candidates":q["anomaly_candidates"][-8:],
        "accepted_price":q["observed_trades"]>0 and q["observed_trades"]==q["probe_fresh_trades"],
        "reason":None}

def initial():
    return {"state":"DISCONNECTED","sampled_at":None,"trade_time":None,
        "historical_price":None,"accepted_trades":0,"latest_finalized_bars":{},
        "anomaly_candidates":[],"accepted_price":False,"reason":None}

def view(z,now):
    now=b.local(now)
    stamp=datetime.fromisoformat(z["trade_time"]) if z["trade_time"] else None
    sampled=datetime.fromisoformat(z["sampled_at"]) if z["sampled_at"] else None
    age=(now-stamp).total_seconds() if stamp else None
    fresh=(z["state"]=="OBSERVING" and z["accepted_price"] and stamp is not None and
        sampled is not None and timedelta(0)<=now-sampled<=timedelta(seconds=10)
        and stamp.date()==now.date() and a.session(now) and -2<=age<=10)
    anomalies=[]
    if fresh:
        for r in z["anomaly_candidates"]:
            end=datetime.fromisoformat(r["bar_end"])
            if timedelta(0)<=now-end<=timedelta(seconds=70):anomalies.append(r)
    return {**z,"current_observed_price":z["historical_price"] if fresh else None,
        "current_price_available":fresh,"timestamp_age_seconds":age if fresh else None,
        "current_anomaly_candidates":anomalies,"full_bar_completeness_verified":False,
        "live_ai_prediction":None,"trade_authorized":False,"model_release":"BLOCKED"}

class Latest:
    def __init__(self):
        self.lock=threading.Lock()
        self.data=initial()
        self.terminal=None
        self.last_publish=None
    def read(self):
        with self.lock:return self.data,self.terminal
    def connecting(self):
        with self.lock:self.data={**initial(),"state":"CONNECTING"}
    def observe(self,bridge,now):
        # Limit UI publication overhead; raw frames stay within the bridge.
        t=b.local(now)
        if self.last_publish is not None and t-self.last_publish<timedelta(milliseconds=250):return
        z=sample(bridge,t)
        with self.lock:self.data=z
        self.last_publish=t
    def disconnect(self,reason):
        with self.lock:self.data={**self.data,"state":"DISCONNECTED","reason":reason}
    def finish(self,result):
        with self.lock:
            self.data={**self.data,"state":"DISCONNECTED","reason":result["stop_reason"]}
            self.terminal=result

def worker(key,transport,latest,cancel,*,seconds=480,simulated=False,**kwargs):
    latest.connecting()
    try:
        r=i.run(key,transport,seconds=seconds,simulated=simulated,
            on_observation=latest.observe,should_stop=cancel.is_set,
            on_disconnecting=latest.disconnect,**kwargs)
    except Exception:
        latest.disconnect("CONSOLE_REVIEW")
        r={"status":"V112J_REVIEW_REQUIRED","stop_reason":"CONSOLE_REVIEW"}
    finally:
        del key
    latest.finish(r)
    return r

def launch():
    import tkinter as tk
    from tkinter import ttk,simpledialog,messagebox
    root=tk.Tk();root.title("台股 AI 真實行情觀察 — V112J")
    root.geometry("980x620");root.minsize(850,540)
    panel=ttk.Frame(root,padding=14);panel.pack(fill="both",expand=True)
    ttk.Label(panel,text="2330 台積電｜唯讀成交行情觀察",font=("Microsoft JhengHei",18,"bold")).pack(anchor="w")
    ttk.Label(panel,text="真實行情接入研究｜不提供即時 AI 預測或買賣指令｜完整行情尚未驗證").pack(anchor="w")
    controls=ttk.Frame(panel);controls.pack(fill="x",pady=12)
    consent=tk.BooleanVar(value=False)
    ttk.Checkbutton(controls,text="已確認免費方案，且無其他使用中的行情連線",variable=consent).pack(side="left")
    latest=Latest();cancel=threading.Event();thread=None;closing=False
    fields=ttk.LabelFrame(panel,text="行情狀態",padding=8);fields.pack(fill="x")
    labels=(("state","連線狀態"),("price","有效觀察價"),("historical","最後歷史觀察價"),
        ("stamp","最後成交時間（台灣）"),("age","觀察到的時間戳差異"),("count","接收成交筆數"),
        ("reason","停止原因"),("ai","AI 狀態"))
    values={}
    for n,(key,label) in enumerate(labels):
        ttk.Label(fields,text=label+"：").grid(row=n//2,column=(n%2)*2,sticky="w",pady=4)
        var=tk.StringVar();values[key]=var
        ttk.Label(fields,textvariable=var).grid(row=n//2,column=(n%2)*2+1,sticky="w",padx=(0,18))
    table=ttk.Treeview(panel,columns=("period","end","o","h","l","c","vol","scope"),show="headings",height=4)
    for name,title,width in zip(table["columns"],("分鐘","區間結束","開","高","低","收","觀察量","資料狀態"),
        (60,100,80,80,80,80,100,280)):
        table.heading(name,text=title);table.column(name,width=width,stretch=name=="scope")
    table.pack(fill="x",pady=10)
    text=tk.Text(panel,height=7,wrap="word",state="disabled");text.pack(fill="both",expand=True)
    ttk.Label(panel,text="K 線僅為已觀察成交的聚合，並非已驗證完整市場 K 線；成交量單位待確認。").pack(anchor="w")
    ttk.Label(panel,text="單檔、單連線、最多 8 分鐘、不自動重連、不寫入資料庫或 LINE。").pack(anchor="w")
    def start():
        nonlocal thread
        if thread is not None:return
        if not consent.get():
            messagebox.showwarning("尚未確認","請先確認既有免費方案及連線額度。",parent=root);return
        if not a.session(datetime.now(timezone.utc)):
            messagebox.showinfo("非盤中","目前不在一般交易時段候選區間，未進行連線。",parent=root);return
        try:import websocket
        except ImportError:
            messagebox.showerror("套件缺漏","缺少 websocket-client。",parent=root);return
        if not callable(getattr(websocket,"create_connection",None)) or not callable(getattr(websocket,"enableTrace",None)):
            messagebox.showerror("套件異常","WebSocket 套件未通過介面檢查。",parent=root);return
        websocket.enableTrace(False)
        key=simpledialog.askstring("行情 API Key","請輸入富果行情 API Key（不會儲存）",show="*",parent=root)
        if not key or not key.strip():return
        start_button.configure(state="disabled")
        stop_button.configure(state="normal")
        thread=threading.Thread(target=worker,args=(key,websocket,latest,cancel),daemon=False)
        thread.start();del key
    def stop():
        cancel.set();stop_button.configure(state="disabled")
        latest.disconnect("USER_STOP_REQUESTED")
    def poll():
        z,result=latest.read()
        if cancel.is_set():z={**z,"state":"DISCONNECTED"}
        q=view(z,datetime.now(timezone.utc))
        values["state"].set({"CONNECTING":"連線／認證中","OBSERVING":"接收觀察中","STREAM_REVIEW":"需覆核",
            "DISCONNECTED":"未連線／已停止"}[q["state"]])
        values["price"].set(q["current_observed_price"] or "不可用")
        values["historical"].set(q["historical_price"] or "未知")
        values["stamp"].set(q["trade_time"] or "未知")
        values["age"].set("未知" if q["timestamp_age_seconds"] is None else f'{q["timestamp_age_seconds"]:.3f} 秒')
        values["count"].set(str(q["accepted_trades"]))
        values["reason"].set(q["reason"] or "—")
        values["ai"].set("無即時 AI 預測")
        for item in table.get_children():table.delete(item)
        for period,r in sorted(q["latest_finalized_bars"].items(),key=lambda x:int(x[0])):
            table.insert("","end",values=(period,r["end"][11:19],r["open"],r["high"],r["low"],r["close"],
                r["observed_volume"],"歷史觀察／未驗證"+("／起始不完整" if r["partial_start"] else "")))
        lines=["當前異常價量觀察（未驗證）"]
        lines.extend(f'{r["bar_end"]} 量比 {r["observed_volume_ratio_prior5"]} 向上 {r["close_above_prior5_high"]} 向下 {r["close_below_prior5_low"]}' for r in q["current_anomaly_candidates"])
        if not q["current_anomaly_candidates"]:lines.append("無有效觀察或尚未累積足夠資料")
        if result:
            lines.append("驗收摘要："+result["status"])
            stop_button.configure(state="disabled")
        text.configure(state="normal");text.delete("1.0","end");text.insert("end","\n".join(lines));text.configure(state="disabled")
        if closing and (thread is None or not thread.is_alive()):root.destroy()
        else:root.after(300,poll)
    def close():
        nonlocal closing
        closing=True;stop();start_button.configure(state="disabled")
    start_button=ttk.Button(controls,text="開始唯讀行情觀察",command=start);start_button.pack(side="right")
    stop_button=ttk.Button(controls,text="停止",command=stop,state="disabled");stop_button.pack(side="right",padx=8)
    root.protocol("WM_DELETE_WINDOW",close)
    poll();root.mainloop()
    if thread is not None:thread.join()
    _,result=latest.read()
    if result:print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gui",action="store_true")
    x=ap.parse_args()
    if x.gui:launch()
    else:print(json.dumps({"status":"V112J_OFFLINE_CONSOLE_READY","gui_opened":False,
        "starts_disconnected":True,"requires_explicit_free_plan_confirmation":True,
        "live_connections":0,"automatic_reconnects":0,"actual_predictions_issued":0,
        "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED"},indent=2))

if __name__=="__main__":main()
