"""Bind the offline default ref to a verified, explicitly downloaded snapshot."""
import hashlib
import re
from pathlib import Path


def bind_default(config, revision, digest):
    config = Path(config).absolute()  # retain the snapshot path, not the blob symlink
    if not re.fullmatch(r'[0-9a-f]{40}', revision) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('invalid revision or digest')
    if config.name != 'config.json' or config.parent.name != revision or config.parent.parent.name != 'snapshots':
        raise ValueError('unexpected snapshot path')
    if hashlib.sha256(config.read_bytes()).hexdigest() != digest:
        raise ValueError('config checksum mismatch')
    ref = config.parents[2] / 'refs' / 'main'
    ref.parent.mkdir(parents=True, exist_ok=True)
    if ref.exists() and ref.read_text().strip() != revision:
        raise ValueError('ref already points to another revision')
    ref.write_text(revision, encoding='ascii')
    return ref


def self_test():
    from tempfile import TemporaryDirectory
    revision = 'a' * 40
    with TemporaryDirectory() as d:
        root = Path(d)
        config = root / 'snapshots' / revision / 'config.json'
        config.parent.mkdir(parents=True)
        blob = root / 'config-blob'
        blob.write_bytes(b'{}')
        config.symlink_to(blob)
        digest = hashlib.sha256(blob.read_bytes()).hexdigest()
        ref = bind_default(config, revision, digest)
        assert ref == root / 'refs' / 'main'
        assert ref.read_text() == revision
        assert bind_default(config, revision, digest) == ref
        for args in [(config, revision, '0'*64), (config, 'b'*40, digest), (blob, revision, digest)]:
            try:
                bind_default(*args)
            except ValueError:
                pass
            else:
                raise AssertionError('invalid cache accepted')
        ref.write_text('b'*40)
        try:
            bind_default(config, revision, digest)
        except ValueError:
            pass
        else:
            raise AssertionError('existing ref overwritten')
        assert ref.read_text() == 'b'*40
    print('PASS: 8 synthetic pinned-cache checks')


if __name__ == '__main__':
    self_test()
