"""Read-only, positive-allowlist public scoreboard projection."""
from calendar import monthrange
from datetime import date
from math import fsum


def snapshot(room, room_id, month=None):
    month = month or room.trading_day.strftime('%Y-%m')
    try:
        first=date.fromisoformat(month+'-01')
    except (ValueError,TypeError):
        raise ValueError('月份格式须为YYYY-MM')
    if first.strftime('%Y-%m') != month or not room.start_day.strftime('%Y-%m') <= month <= room.training_end_day.strftime('%Y-%m'):
        raise ValueError('请选择本场训练范围内的月份')
    rt=room.public_spot if room.started else {}
    da={row['day']:row for row in room.published_day_ahead()}
    days=[]
    for number in range(1,monthrange(first.year,first.month)[1]+1):
        day=first.replace(day=number); key=day.isoformat()
        valid=room.start_day<=day<=room.training_end_day
        realized=rt.get(key,[]) if day<=room.trading_day and valid else []
        cleared=da.get(key) if valid else None
        days.append({'day':key,'in_training':valid,
            'day_ahead_state':('outside' if not valid else 'published' if cleared else 'unrecorded' if room.started and day<=room.trading_day else 'unpublished'),
            'realtime':[round(v*1000,4) for v in realized]+[None]*(96-len(realized)),
            'day_ahead':[round(v*1000,4) for v in cleared['prices']] if cleared else [None]*96})
    total=fsum(t.quantity_mwh for t in room.market.trades)
    mean=fsum(t.quantity_mwh*t.price*1000 for t in room.market.trades)/total if total else None
    points=room.physical.step
    public_notices=[]
    names={'thermal_outage':'已发布机组故障公告','cloudy_supply':'已发布新能源供给变化','line_capacity_reduction':'已发布线路容量调整'}
    for event in room.physical.events:
        if event.get('published_step',points+1)<=points:
            public_notices.append({'kind':names.get(event.get('kind'),'已发布系统事件'), 'published_step':event['published_step']})
    # Deliberately omit account identity, actor ids, ledgers, plans, seed,
    # raw scenarios, per-actor orders and all future trajectory arrays.
    return {'room_id':room_id,'month':month,'start_day':room.start_day.isoformat(),
            'end_day':room.training_end_day.isoformat(),'trading_day':room.trading_day.isoformat(),
            'started':room.started,'finished':room.finished,'clock':room.clock.snapshot(),
            'committed_step':points,'total_steps':((room.training_end_day-room.start_day).days+1)*96,
            'simulation_time':(room.start_day.isoformat()+' 00:00' if not room.started else
                (room.start_day.fromordinal(room.start_day.toordinal()+points//96).isoformat()+f' {points%96//4:02d}:{points%4*15:02d}')),
            'days':days,'price_unit':'元/MWh','scale':[room.rules.spot_price_min*1000,room.rules.spot_price_max*1000],
            'market':{'confirmed_volume_mwh':round(total,3),'confirmed_mean_yuan_per_mwh':round(mean,2) if mean is not None else None},
            'weather':{'cloud_percent':round(room.physical.cloud*100,1),'wind_factor':round(room.physical.wind_factor,3)} if room.started else None,
            'notices':public_notices[-3:],
            'method':'教学日前逐点DC预测供需出清 · 实时为已实现统一负荷加权价',
            'limitations':'日前沿用已知机组状态、爬坡和储能计划，未进行最优机组组合与储能调度；不是官方市场结果。',
            'publication':'实时仅已出清15分钟点；日前跨入当日才发布整日96点；未发布留空。'}
