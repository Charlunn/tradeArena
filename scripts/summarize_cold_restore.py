"""Validate fixed-workload replay evidence and summarize timings, without a speed gate."""
import argparse
import json
from pathlib import Path
from statistics import median


def summarize(paths):
    reports = [json.loads((path / 'report.json').read_text()) for path in paths]
    for key in ('commands_sha256', 'subjects', 'physical_steps', 'platform', 'python'):
        assert len({report[key] for report in reports}) == 1, 'uncontrolled ' + key
    runs = [run for report in reports for run in report['runs']]
    assert len({run['digest'] for run in runs}) == 1, 'economic replay differs across sources'
    for run in runs:
        assert all(run[key] is True for key in ('exact_replay', 'evidence_ids_equal', 'archive_unchanged'))
        assert run['stages']['index']['calls'] == 1
    def group(selected):
        samples = [run for report in selected for run in report['runs']]
        seconds = [run['seconds'] for run in samples]
        return {'source_commit': selected[0]['source_commit'], 'samples': len(samples),
                'seconds': seconds, 'median_seconds': median(seconds),
                'range_seconds': [min(seconds), max(seconds)],
                'median_cpu_seconds': median(run['cpu_seconds'] for run in samples),
                'median_gc_seconds': median(sum(event['seconds'] for event in run['gc']) for run in samples),
                'peak_process_memory_bytes': [run.get('peak_process_memory_bytes') for run in samples],
                'median_stage_seconds': {name: median(run['stages'][name]['wall_seconds'] for run in samples)
                                         for name in samples[0]['stages']}}
    baseline = [reports[0], reports[2]]
    assert baseline[0]['source_commit'] == baseline[1]['source_commit']
    return {'workload': {key: reports[0][key] for key in ('subjects', 'physical_steps', 'commands', 'commands_sha256')},
            'full_replay_digest': runs[0]['digest'], 'all_invariants_pass': True,
            'order': ['baseline'] * len(reports[0]['runs']) + ['pr20'] * len(reports[1]['runs']) + ['baseline'] * len(reports[2]['runs']),
            'baseline': group(baseline), 'pr20': group([reports[1]]),
            'scope': 'fixed-workload process cold replay; inclusive stage/GC timers overlap; no performance pass threshold; no OS cache purge or office LAN'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('blocks', type=Path, nargs=3, metavar=('A1', 'B', 'A2'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('x') as output:
        json.dump(summarize(args.blocks), output, indent=2)


if __name__ == '__main__':
    main()
