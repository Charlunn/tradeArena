"""AST only: no arena imports, constructor call, SDK or service."""
import ast
import json
from pathlib import Path

root = Path(__file__).resolve().parent
names = ('create_counterfactual_fixture.py', 'create_r06_short_fixture.py',
         'r06_solar_point40_pair.py', 'r06_thermal_point40_pair.py')
for name in names:
    ast.parse((root / name).read_text(encoding='utf-8'), filename=name)
result = {'status': 'AST4_STATIC_PASS_NOT_RUN', 'files': names,
          'arena_imported': False, 'constructors_or_tests_executed': False}
target = root / 'SINGLE-ROOM-AST4.json'
with target.open('x', encoding='utf-8') as stream:
    json.dump(result, stream, indent=2)
print(json.dumps(result))
