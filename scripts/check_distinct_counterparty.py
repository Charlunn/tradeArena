"""Diagnostic counterparty ranking without repeated daily hour groups.

Same 24 private assessments and 72 extra public slot screens as the unconstrained
candidate. Distinct hours are guaranteed, not better fills. Maturity formula is
unchanged, but selecting a different round changes a slot's delivery date.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_counterparty_selection as base


def prior_groups(room, actor, logical_round):
    if logical_round not in (1, 2, 3):
        raise ValueError('requires three logical rounds')
    rounds = {}
    for key in room.ai_ordered:
        seat, day, period, rnd = key
        if seat != actor:
            continue
        if rnd not in (1, 2, 3) or rnd > logical_round:
            raise ValueError('future or invalid assessment round')
        if type(period) is not int or not 0 <= period < 24:
            raise ValueError('invalid assessment hour')
        rounds.setdefault(rnd, []).append(period)
    if set(rounds) - {logical_round} != set(range(1, logical_round)):
        raise ValueError('missing prior assessment round')
    groups = {}
    for rnd, periods in rounds.items():
        offsets = {(-h) % 3 for h in periods}
        if len(periods) != 8 or len(set(periods)) != 8 or len(offsets) != 1:
            raise ValueError('partial, duplicate-hour or mixed-group round')
        groups[rnd] = offsets.pop()
    if len(set(groups.values())) != len(groups):
        raise ValueError('repeated assessment group')
    return [groups[r] for r in range(1, logical_round)]


def choose_group(scores, fallback, used):
    if len(scores) != 3 or fallback not in (0, 1, 2) or len(set(used)) != len(used) or any(g not in (0,1,2) for g in used):
        raise ValueError('invalid group evidence')
    remaining = [(fallback+i)%3 for i in range(3) if (fallback+i)%3 not in used]
    if not remaining:
        raise ValueError('no unassessed group')
    return max(remaining, key=lambda g: scores[g])


def screen(room, active, eligible_days, logical_round):
    # Validate before any public screening, including completed duplicate calls.
    used = {actor: prior_groups(room, actor, logical_round) for actor in active}
    for actor, day, period, rnd in room.ai_ordered:
        if actor in active:
            offset = base.hour.ORIGINAL_RNG(room.seed, actor, period, 'maturity').randrange(len(eligible_days))
            if day != eligible_days[(offset+rnd-1)%len(eligible_days)]:
                raise ValueError('assessment maturity evidence mismatch')
    result = base.screen(room, active, eligible_days, logical_round)
    for actor, e in result.items():
        group = choose_group(e['group_scores'], e['fallback_group'], used[actor])
        e.update(protocol='distinct-public-counterparty-v1', mode='distinct',
                 used_groups=used[actor], unconstrained_group=e['selected_group'],
                 selected_group=group, selected_hours=[h for h in range(24) if (h+group)%3 == 0])
    return result


@contextmanager
def selection_context(mode):
    if mode != 'distinct':
        raise ValueError('requires distinct mode')
    if base.room_module.TrainingRoom._legacy_ai_orders is not base.ORIGINAL:
        raise AssertionError('another policy patch is active')
    method, _ = base.candidate_method()
    with patch.object(base.room_module, '_counterparty_screen', screen, create=True), patch.object(base.room_module.TrainingRoom, '_legacy_ai_orders', method):
        yield


def attention_summary(records, mode):
    if mode != 'distinct':
        raise ValueError('requires distinct mode')
    # Reuse unchanged base validation with a local scoring adapter that models
    # eligibility. It must never alter the production selector or source file.
    original_rank = base.rank_groups
    groups = {}
    actor_days = {}
    for r in records:
        e = r['observation']['counterparty_selection']
        key = (r['trading_day'], r['seat_id'], base.hour.round_at_point(r['point']))
        if e['mode'] != 'distinct' or e['protocol'] != 'distinct-public-counterparty-v1':
            raise AssertionError('wrong diagnostic evidence')
        if key in groups and groups[key] != e:
            raise AssertionError('selection changed within round')
        groups[key] = e
        actor_days.setdefault(key[:2], set()).add(r['observation']['period'])
    for key, e in groups.items():
        prior = [groups.get((*key[:2], rnd)) for rnd in range(1, key[2])]
        if any(p is None for p in prior):
            raise AssertionError('missing prior round evidence')
        used = [p['selected_group'] for p in prior]
        if e['used_groups'] != used or len(set(used)) != len(used):
            raise AssertionError('prior group evidence mismatch')
        unconstrained, scores = original_rank(e['slots'], e['fallback_group'])
        if unconstrained != e['unconstrained_group'] or scores != e['group_scores']:
            raise AssertionError('original ranking mismatch')
        if choose_group(scores, e['fallback_group'], used) != e['selected_group']:
            raise AssertionError('distinct ranking mismatch')
    # Adapt only the eligibility check; retain original scores and evidence.
    selections = {id(e['slots']): e for e in groups.values()}
    def eligible_rank(slots, fallback):
        _, scores = original_rank(slots, fallback)
        e = selections[id(slots)]
        return choose_group(scores, fallback, e['used_groups']), scores
    # JSON deserialization creates separate copies on each decision. The base
    # summary retains the last copy of each round, matching groups above.
    with patch.object(base, 'rank_groups', eligible_rank):
        result = base.attention_summary(records, 'counterparty')
    if any(hours != set(range(24)) for hours in actor_days.values()):
        raise AssertionError('daily distinct-hour coverage is not 24')
    result.update(mode='distinct', forced_nonrepeated_groups=sum(e['selected_group'] != e['unconstrained_group'] for e in groups.values()),
        scope='24 private assessments covering 24 distinct hours plus 72 extra public slot screens per actor/day. Same maturity formula, not necessarily same selected delivery dates. No fill improvement guaranteed.')
    return result


def run_case(mode='distinct', seed=42, scenario='normal', days=7, resume=True, replay=True):
    if mode == 'rotating':
        return base.run_case(mode, seed, scenario, days, resume, replay)
    if mode != 'distinct':
        raise ValueError('unsupported selector mode')
    with patch.object(base.hour, 'hour_selection', selection_context), patch.object(base.hour, 'attention_summary', attention_summary):
        result = base.outcomes.run_case(mode, seed, scenario, days, resume, replay)
    result['experiment'].update(protocol='distinct-public-counterparty-v1', mode=mode,
        default_policy_modified=False, vpp_risk_cap_enabled=False,
        boundary='Only hour selection eligibility/rank differs. Original quantity/price/maturity formula and execution sequence. Additional public information budget disclosed separately; no future/teacher data.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('distinct','rotating'),default='distinct')
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--scenario',choices=('normal','cloudy','outage'),default='normal')
    p.add_argument('--days',type=int,default=7)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(); summary=a.output.with_name(a.output.stem+'-summary.json')
    if a.output.exists() or summary.exists():
        raise FileExistsError('preserve existing outputs')
    before=base.hour.full.joint.fixture.source_manifest(ROOT)
    paths=('scripts/check_distinct_counterparty.py','scripts/check_counterparty_selection.py',
           'scripts/check_market_outcomes.py','scripts/summarize_order_outcomes.py',
           'scripts/check_hour_rotation.py','scripts/check_full_market.py',
           'scripts/check_joint_market.py','scripts/check_multiday_market.py')
    hashes={p:sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    _,generated=base.candidate_method()
    selector_source=inspect.getsource(screen)
    result=run_case(a.mode,a.seed,a.scenario,a.days)
    assert before==base.hour.full.joint.fixture.source_manifest(ROOT)
    assert hashes=={p:sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}, 'diagnostic source changed during run'
    result.update(source=before,diagnostic_sha256=hashes,candidate_method=generated,selector_source=selector_source)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    base.hour.full.joint.fixture.write(a.output,result)
    base.hour.full.joint.fixture.write(summary,result['summary'])
    print(json.dumps({k:result['summary'][k] for k in ('seed','scenario','total_trades','total_traded_mwh','checks','hour_attention')}),flush=True)

if __name__=='__main__':
    main()
