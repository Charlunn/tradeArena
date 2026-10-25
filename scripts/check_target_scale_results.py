"""Verify the bounded target-scale experiment's recorded correctness gates."""
import argparse
import json
from pathlib import Path
from target_scale_recovery import sha, write


def check(root):
    names = ('day16-profile', 'day16-control', 'day31-profile')
    results = {name: json.loads((root / name / 'result.json').read_text()) for name in names}
    validations = {name: json.loads((root / name / 'validation.json').read_text()) for name in names}
    tool_sha = sha(root / 'source-proof' / 'target_scale_http.py')
    for name in names:
        result = results[name]
        assert result['status'] == 'completed', name
        assert result['archive_unchanged'] and result['cursor_equal'], name
        assert result['audit_before'] == result['audit_after'], name
        assert result['validation_completed'], name
        profile = json.loads((root / name / 'profile.json').read_text())
        assert profile['tool_sha256'] == tool_sha, name
    first, second = (validations[name] for name in names[:2])
    assert first['before'] == second['before'], 'independent restores differ'
    assert first['after_one_tick'] == second['after_one_tick'], 'continued states differ'
    for value in (first, second):
        assert value['advance_error'] is None and not value['finished']
        assert value['cursor_after']['current_point'] == value['cursor_before']['current_point'] + 1
        assert value['before']['commands'] != value['after_one_tick']['commands']
        assert value['before']['physics'] != value['after_one_tick']['physics']
    assert results[names[0]]['audit_before'] == results[names[1]]['audit_before']
    terminal = validations[names[2]]
    assert terminal['finished'] and terminal['advance_error'] == 'room is not trading'
    assert terminal['cursor_before'] == terminal['cursor_after']
    assert terminal['before'] == terminal['after_one_tick'], 'terminal rejection mutated records'
    checkpoints = {}
    for stage in sorted((root / 'run' / 'stages').iterdir()):
        manifest = json.loads((stage / 'manifest.json').read_text())
        for key, record in manifest['files'].items():
            path = stage / 'data' / key
            assert path.stat().st_size == record['bytes'] and sha(path) == record['sha256'], path
        checkpoints[stage.name] = sum(value['bytes'] for value in manifest['files'].values())
    summary = {
        'status': 'passed', 'restore_samples_passed': 3,
        'independent_day16_before_and_after_equal': True,
        'terminal_invariance': True, 'original_audit_contents_unchanged': True,
        'checkpoint_bytes': checkpoints, 'measured_tool_sha256': tool_sha,
        'samples': {name: {
            'load_seconds': json.loads((root / name / 'profile.json').read_text())['load_wall'],
            'first_useful_http_seconds': results[name]['spawn_to_first_usable_http'],
            'validation_seconds': validations[name]['seconds'],
            'original_decision_records': results[name]['audit_before']['counts']['decisions'],
        } for name in names},
        'scope': 'Selected complete business records; day16 positive advance is one Saturday interval. '
                 'Not full original-live-memory equivalence or real-human/LAN/Windows acceptance.',
    }
    write(root / 'checked-results.json', summary)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    check(parser.parse_args().output)
