"""Export a generic instructions-only plugin using a fixed two-file allowlist."""
import argparse
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ('plugin.json', 'skills/indexed-memory/SKILL.md')


def build(output, *, root=ROOT):
    root = Path(root).resolve()
    contents = {}
    for name in FILES:
        source = root / name
        if source.is_symlink() or not source.resolve().is_relative_to(root):
            raise ValueError('Plugin source must stay inside the package root without symlinks.')
        contents[name] = source.read_bytes()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED) as bundle:
        for name, data in contents.items():
            bundle.writestr(name, data)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('artifacts/indexed-memory-plugin.zip'))
    args = parser.parse_args()
    print(build(args.output))
