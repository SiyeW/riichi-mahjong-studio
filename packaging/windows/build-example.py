"""Pack the public fixture once, without creating user workspace or save metadata."""

import gzip
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))

from rms_backend.analysis_cache import cache_key_context
from rms_backend.records.archive import PortableBody, write_archive
from rms_backend.records.codec_worker import CodecJobs


def build_example():
    with gzip.open(ROOT / 'examples' / 'example-record.mjstudio', 'rt', encoding='utf-8') as source:
        record = json.load(source)

    codec = CodecJobs()
    codec.run('bind', dict(namespace='example', schemas=[]))
    entries, schemas, bodies = [], [], []
    for node_id, node in record['game']['nodes'].items():
        for field, kind in [('analysisCache', 'decision'), ('opponentAnalysisCache', 'opponent')]:
            for key, result in (node.pop(field, None) or {}).items():
                context = cache_key_context(key)
                if not context or context['kind'] != kind:
                    raise ValueError(f'Unexpected example cache key: {key}')
                encoded = codec.run('encode', dict(namespace='example', kind=kind, exportOnly=True,
                                                   seat=context['seat'], result=result))
                codec.finish(True)
                schemas.extend(encoded['schemas'])
                entries.append(dict(node=node_id, field=field, key=key,
                                    body=len(bodies), fields=encoded['fields']))
                bodies.append(PortableBody.from_bytes(encoded['data']))

    output = ROOT / 'release' / 'example-record.mjstudio'
    output.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory:
        staged = Path(directory) / output.name
        write_archive(staged, record, entries, schemas, bodies)
        staged.replace(output)


if __name__ == '__main__':
    build_example()
