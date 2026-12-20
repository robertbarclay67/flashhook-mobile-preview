"""Audit a completed native-queue run against persisted synthetic engine/worker state."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    result = json.loads((args.folder / 'results.json').read_text(encoding='utf-8'))
    app = Path(__file__).resolve().parents[1] / 'my-ai-cloud'
    for name, expected in result['manifest']['sourceHashes'].items():
        assert hashlib.sha256((app / name).read_bytes()).hexdigest() == expected, name
    cases = []
    for folder in sorted(p for p in args.folder.iterdir() if p.is_dir()):
        posts = rows = 0
        for engine in folder.glob('*/synthetic-engine.json'):
            data = json.loads(engine.read_text(encoding='utf-8'))
            posts += data['posts']
            databases = list(engine.parent.glob('worker-*.sqlite3'))
            assert len(databases) == 1
            db = sqlite3.connect(databases[0])
            try:
                count, tickets = db.execute('SELECT COUNT(*),COUNT(DISTINCT ticket) FROM dispatches').fetchone()
                assert count == tickets == data['posts'], engine.parent.name
                rows += count
            finally:
                db.close()
        case = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        assert posts == rows == case.get('posts', case.get('generationPosts'))
        cases.append({'case': folder.name, 'posts': posts, 'uniqueDispatchTicketRows': rows})
    audit = {'syntheticOnly': True, 'sourceHashesMatch': True, 'cases': cases,
             'generationPosts': sum(c['posts'] for c in cases),
             'uniqueDispatchTicketRows': sum(c['uniqueDispatchTicketRows'] for c in cases),
             'duplicateDispatchTicketRows': 0}
    (args.folder / 'integrity.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
    print(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()
