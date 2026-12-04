"""Bounded offline TPEx workbook reader: exact date/label/base/value evidence, not admission."""
from datetime import date, datetime
from decimal import Decimal
import io
import re
from zipfile import ZipFile, BadZipFile
from scripts import v110_tpex_static_monthly_download as k

require=k.require
norm=k.j.i.norm
MAX_RAW=k.MAX_RAW

def base_date(value):
    if isinstance(value,(date,datetime)):
        return value.isoformat()[:10]
    s=norm(str(value))
    m=re.fullmatch(r"(\d{2,3})年\((\d{4})\)/?(\d{1,2})/(\d{1,2})",s)
    if m:
        roc,y,mo,d=map(int,m.groups())
        require(roc+1911==y,"BASE_YEAR")
        return date(y,mo,d).isoformat()
    d=k.j.i.h.date_cell(s)
    require(d is not None,"BASE_FORMAT")
    return d

def day(value,month,fmt=""):
    y,m=map(int,month.split("-"))
    if isinstance(value,(datetime,date)):
        if value.year!=y:
            require(value.year in (1900,1904) and "y" not in fmt.lower(),"DATE_YEAR")
        d=date(y,value.month,value.day).isoformat()
    else:
        s=str(value).strip()
        md=re.fullmatch(r"(\d{1,2})/(\d{1,2})",s)
        if md:
            a,b=map(int,md.groups());d=date(y,a,b).isoformat()
        else:
            d=k.j.i.h.date_cell(s)
            if d is None:
                require(not re.match(r"^\d",s),"DATE_TOKEN")
                return None
    require(d.startswith(month+"-"),"WRONG_MONTH")
    return d

def value_decimal(value):
    require(value is not None and not isinstance(value,bool),"BLANK_OR_BOOL")
    s=str(value).strip()
    require(re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",s),"VALUE_TOKEN")
    d=Decimal(s.replace(",",""))
    require(d.is_finite() and d>0,"VALUE_RANGE")
    return d

def csv_table(raw,month,cal):
    x=k.j.i.parse(raw,month,cal)
    require(x["status"]=="DATE_MATCHED_VALUE_REVIEW" and x["unreviewed_token_count"]==0,"CSV_PILOT")
    rows=k.csv_cells(raw)
    marker=next(i for i,r in enumerate(rows) if r and norm(r[0])=="日期Day")
    bases={z["label"]:base_date(z["base"]) for z in x["columns"]}
    values={}
    for r in rows[marker+1:]:
        if not r:continue
        d=day(r[0],month)
        if d is None:continue
        for z in x["columns"]:
            key=(d,z["label"])
            require(key not in values,"CSV_DUPLICATE")
            values[key]=value_decimal(r[z["column"]-1])
    return bases,values

def month_context(cells,hr,hc,endcol):
    """Only pre-header metadata may establish the month; never infer it from daily rows."""
    result=set()
    for row in cells[max(0,hr-3):hr]:
        for q in row[hc:endcol]:
            v=q.value
            if isinstance(v,str):
                result.update((int(a)+1911,int(b)) for a,b in
                    re.findall(r"民國(\d{2,3})年(\d{1,2})月",norm(v)))
            elif isinstance(v,(date,datetime)) and q.number_format in (
                    '"民""國"e"年"mm"月"',r"mmmm\ yyyy"):
                require(v.day==1 and (not isinstance(v,datetime) or
                    (v.hour,v.minute,v.second,v.microsecond)==(0,0,0,0)),"MONTH_HEADER_DATE")
                result.add((v.year,v.month))
    return result

def workbook_table(raw,month,cal):
    from openpyxl import load_workbook
    require(0<len(raw)<=MAX_RAW and raw.startswith(b"PK\x03\x04"),"XLSX_SIGNATURE")
    with ZipFile(io.BytesIO(raw)) as z:
        entries=z.infolist()
        require(len(entries)<=256 and sum(x.file_size for x in entries)<=16*1024*1024
            and len({x.filename for x in entries})==len(entries)
            and all(not x.flag_bits&1 and not x.filename.startswith("/") and ".." not in x.filename.split("/")
                for x in entries),"XLSX_ZIP_SCOPE")
        require("[Content_Types].xml" in z.namelist() and "xl/workbook.xml" in z.namelist()
            and not any("vbaProject" in n or n.startswith("xl/externalLinks/") for n in z.namelist()),"XLSX_PACKAGE")
    wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        require(1<=len(wb.worksheets)<=12,"SHEET_COUNT")
        bases={};values={};panels=[];contexts=set();all_days=[]
        for ws in wb.worksheets:
            require(ws.max_row is not None and ws.max_column is not None
                and ws.max_row<=200 and ws.max_column<=128,"SHEET_SIZE")
            cells=list(ws.iter_rows())
            def cell(r,c):
                return cells[r][c]
            def txt(r,c):
                v=cell(r,c).value
                return "" if v is None else norm(str(v))
            heads=[(r,c) for r,row in enumerate(cells) for c,q in enumerate(row)
                if q.value is not None and norm(str(q.value))=="指數種類"]
            if not heads:
                require(not any(q.value is not None for row in cells for q in row),"UNREVIEWED_SHEET")
                continue
            for hr,hc in heads:
                endrow=min((r for r,c in heads if r>hr and c==hc),default=len(cells))
                endcol=min((c for r,c in heads if r==hr and c>hc),default=len(cells[hr]))
                context=month_context(cells,hr,hc,endcol)
                require(context=={tuple(map(int,month.split("-")))},"MONTH_CONTEXT")
                contexts.update(context)
                markers=[r for r in range(hr+1,endrow) if txt(r,hc)=="日期Day"]
                require(len(markers)==1,"DAY_MARKER")
                marker=markers[0]
                br=[r for r in range(hr+1,marker) if txt(r,hc)=="基期Base"]
                require(len(br)==1,"BASE_MARKER")
                cols={}
                for c in range(hc+1,endcol):
                    label=txt(hr,c)
                    if not label:continue
                    require(label.endswith("指數") and label not in bases,"INDEX_LABEL")
                    require(cell(br[0],c).value is not None,"BASE_BLANK")
                    bases[label]=base_date(cell(br[0],c).value)
                    cols[c]=label
                require(bool(cols),"EMPTY_PANEL")
                dates=[]
                for r in range(marker+1,endrow):
                    q=cell(r,hc)
                    d=day(q.value,month,q.number_format or "") if q.value is not None else None
                    if d is None:continue
                    dates.append(d)
                    require(all(cell(r,c).value is None or not str(cell(r,c).value).strip()
                        for c in range(hc+1,endcol) if c not in cols),"UNLABELED_DATA")
                    for c,label in cols.items():
                        key=(d,label)
                        require(key not in values,"DUPLICATE_VALUE")
                        values[key]=value_decimal(cell(r,c).value)
                require(bool(dates) and dates==sorted(set(dates)),"DATE_ORDER")
                all_days.append(set(dates))
                panels.append({"sheet":ws.title,"header_row":hr+1,"date_column":hc+1,
                    "date_rows":len(dates),"index_columns":len(cols)})
        y,m=map(int,month.split("-"))
        require(contexts=={(y,m)},"MONTH_CONTEXT")
        require(bool(all_days) and all(ds==all_days[0] for ds in all_days),"PANEL_DATE_PARITY")
        dates=all_days[0]
        expected={d for d in cal if d.startswith(month+"-")}
        require(bool(expected) and expected<=dates and not {d for d in dates-expected if min(cal)<=d<=max(cal)},"DATE_COVERAGE")
        price={s[:-2] for s in bases if not s.endswith("報酬指數")}
        total={s[:-4] for s in bases if s.endswith("報酬指數")}
        require(bool(price) and price==total and len(values)==len(dates)*len(bases),"INDEX_PAIR")
        return {"bases":bases,"values":values,"panels":panels,"matched_dates":len(expected),
            "monthly_date_rows":len(dates),"price_columns":len(price),"total_return_columns":len(total)}
    finally:wb.close()

def compare_pilot(x,raw,month,cal):
    bases,values=csv_table(raw,month,cal)
    require(x["bases"]==bases,"PILOT_BASE_OR_LABEL_PARITY")
    require(x["values"].keys()==values.keys(),"PILOT_DATE_LABEL_PARITY")
    diffs=[(d,label,str(values[d,label]),str(x["values"][d,label]))
        for d,label in sorted(values) if values[d,label]!=x["values"][d,label]]
    require(not diffs,"PILOT_VALUE_PARITY "+str(diffs[:3]))
    return len(values)
