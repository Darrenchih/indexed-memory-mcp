"""Run every local synthetic test script; optional network agent runs are separate."""
from pathlib import Path
import subprocess
import sys

for test in sorted(Path(__file__).resolve().parent.glob('test_*.py')):
    print('Running '+test.name, flush=True)
    subprocess.run([sys.executable, '-X', 'utf8', str(test)], check=True)
print('PASS: all local synthetic test scripts.')
