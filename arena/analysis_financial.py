"""Read-only finality of the existing closed-day analysis amount, never full costs."""
from collections import Counter

def closed_statement_status(room,actor,realized_days):
    bills=room.settlements.get(actor,())
    summaries=list(bills.iter_summaries()) if hasattr(bills,'iter_summaries') else list(bills)
    days={b.delivery_day.isoformat():i for i,b in enumerate(summaries)}
    pending={d:getattr(summaries[i],'pending_reference_points',None) for d,i in days.items()}
    unknown=any(type(v) is not int or v<0 for v in pending.values())
    resolved=set()
    # Corrections append final point statuses. Decode original bills only for
    # touched days; do not reprice or decode the entire physical history.
    originals={}
    for change in room.settlement_adjustments.get(actor,()):
        day=change.get('delivery_day')
        if day not in days:unknown=True;continue
        if day not in originals:
            originals[day]={p['point']:p for p in bills[days[day]].point_rows}
        for point in change.get('point_rows',()):
            original=originals[day].get(point.get('point'))
            if original is None or type(original.get('recovery_pending')) is not bool:
                unknown=True;continue
            status=point.get('settlement_status')
            if status not in {'final','not_required','pending_reference','provisional'}:unknown=True;continue
            if original['recovery_pending'] and status in {'final','not_required'}:
                resolved.add((day,point['point']))
    counts=Counter(day for day,_ in resolved)
    for day,count in counts.items():
        if pending[day] is None or count>pending[day]:unknown=True
        else:pending[day]-=count
    total=None if unknown else sum(pending.values())
    months=sorted({d[:7] for d in days});closed=all(m in room.finalized_months for m in months)
    phase=('not_billed' if not days else 'unknown' if unknown else 'pending_reference' if total else 'final_modeled' if closed else 'provisional')
    return {'schema_version':1,'amount_scope':'closed_daily_statements_plus_existing_adjustments',
        'source':'immutable_daily_summaries_and_append_only_correction_point_statuses',
        'phase':phase,'billed_day_count':len(days),'pending_reference_points':total,
        'known_amount_only':None if unknown else bool(total),
        'realized_unbilled_day_count':len(set(realized_days)-days.keys()),
        'calendar_months_closed':closed if days else False,
        'coverage':'partial','full_costs_final':False,
        'uncovered_fee_status':'not_modeled_or_not_calibrated',
        'uncovered_fee_categories':['transmission','tax','government_funds','cross_subject_recovery_allocation','interprovincial_adjustments','metering_residuals'],
        'profit_scope':'not_company_net_profit'}
