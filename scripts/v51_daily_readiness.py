"""Aggregate health of an already authenticated first research bundle; no retrieval."""
from scripts.v51_daily_increment_research import SIGNAL,LAG

def health(data):
    if (data.get("signal_date")!=SIGNAL or data.get("chip_reference_date")!=LAG
        or data.get("research_only") is not True or data.get("trade_authorized") is not False
        or data.get("model_release")!="BLOCKED" or data.get("prospective_holdout_started") is not False):
        raise ValueError("READINESS_RELEASE_GUARD")
    c=data["counts"]
    partial=data.get("partial_bundle",False)
    if type(partial) is not bool or partial!=(c["next_chip_rows"] is None):
        raise ValueError("READINESS_STATE")
    for k in ("technical_rows","joined_rows","score_rows"):
        if type(c[k]) is not int or c[k]<=0:
            raise ValueError("READINESS_COUNTS")
    if (c["joined_rows"]>c["technical_rows"] or c["score_rows"]!=2*c["joined_rows"]
        or len(data["stock_details"])!=c["joined_rows"]
        or sum(data["joined_by_market"].values())!=c["joined_rows"]):
        raise ValueError("READINESS_COUNTS")
    if not partial and (type(c["next_chip_rows"]) is not int or not 0<c["next_chip_rows"]<=c["technical_rows"]):
        raise ValueError("READINESS_CHIP_COUNTS")
    f=data.get("fundamental_coverage")
    v=data.get("valuation_coverage")
    for cov in (f,v):
        if cov is not None and (cov["cohort"]!=c["joined_rows"] or cov["database_writes"]!=0):
            raise ValueError("READINESS_COVERAGE")
    return {"status":"DAILY_PARTIAL_AUTHENTICATED" if partial else "DAILY_PARENT_AUTHENTICATED",
            "signal_date":SIGNAL,"chip_reference_date":LAG,
            "technical_rows":c["technical_rows"],"joined_rows":c["joined_rows"],
            "score_rows":c["score_rows"],"next_chip_rows":c["next_chip_rows"],
            "completion_marker_authenticated":not partial,
            "prior_state_available_for_next_session":not partial,
            "fundamental_coverage":f,"valuation_coverage":v,
            "next_session_calendar_verified":False,"next_session_retrieval_authorized":False,
            "blockers":(["NEXT_CHIP_AND_COMPLETION_MARKER_MISSING"] if partial else [])
                        +["NEXT_SESSION_CALENDAR_NOT_INDEPENDENTLY_VERIFIED"],
            "settlement_maturity_assessed":False,"scheduler_enabled":False,
            "http_request_attempts":0,"database_writes":0,"line_messages_sent":0,
            "new_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False}
