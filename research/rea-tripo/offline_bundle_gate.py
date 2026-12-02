"""Offline bundle integrity preflight, not an inference or installer certification."""
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

REQUIRED = {'launcher', 'runtime', 'weights', 'license'}
PLATFORMS = {'windows-x64': '.exe', 'android-arm64': '.apk'}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def audit(root, manifest):
    root = Path(root).resolve(strict=True)
    errors, seen, roles = [], set(), set()
    platform = manifest.get('platform')
    if manifest.get('schema') != 1 or platform not in PLATFORMS:
        errors.append('unsupported_schema_or_platform')
    files = manifest.get('files')
    if not isinstance(files, list) or not files:
        return {'passed': False, 'errors': errors + ['missing_files'], 'offlineCertified': False}
    for entry in files:
        if not isinstance(entry, dict):
            errors.append('invalid_entry'); continue
        name, role = entry.get('path'), entry.get('role')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_. /-]+', name):
            errors.append('invalid_path'); continue
        parts = name.split('/')
        if any(p in ('', '.', '..') or p.endswith(('.', ' ')) or re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', p, re.I) for p in parts):
            errors.append('unsafe_path:'+name); continue
        key = name.casefold()
        if key in seen:
            errors.append('duplicate_path:'+name); continue
        seen.add(key)
        if role not in REQUIRED:
            errors.append('unknown_role:'+name); continue
        if role == 'launcher' and (platform not in PLATFORMS or PurePosixPath(name).suffix.lower() != PLATFORMS[platform]):
            errors.append('wrong_launcher:'+name); continue
        path = root
        for part in parts:
            path = path / part
            if path.is_symlink(): break
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            errors.append('missing_or_unsafe_file:'+name); continue
        size = entry.get('bytes')
        checksum = entry.get('sha256')
        if type(size) is not int or size <= 0 or path.stat().st_size != size:
            errors.append('size_mismatch:'+name); continue
        if not isinstance(checksum, str) or not re.fullmatch(r'[a-f0-9]{64}', checksum) or digest(path) != checksum:
            errors.append('hash_mismatch:'+name); continue
        roles.add(role)
    for role in sorted(REQUIRED - roles): errors.append('missing_verified_role:'+role)
    # A manifest describes intended package contents, not actual offline behavior.
    return {'platform':platform, 'passed':not errors, 'errors':errors, 'verifiedRoles':sorted(roles),
            'offlineCertified':False, 'runtimeInferenceTested':False, 'licenseReviewed':False}


def self_test():
    from tempfile import TemporaryDirectory
    from copy import deepcopy
    with TemporaryDirectory() as folder:
        root=Path(folder)
        entries=[]
        for name,role in [('Hayuya.exe','launcher'),('runtime.bin','runtime'),('weights.bin','weights'),('LICENSE.txt','license')]:
            p=root/name; p.write_bytes(name.encode()); entries.append(dict(path=name,role=role,bytes=p.stat().st_size,sha256=digest(p)))
        m=dict(schema=1,platform='windows-x64',files=entries)
        r=audit(root,m); assert r['passed']; assert not r['offlineCertified']; assert not r['runtimeInferenceTested']
        def reject(change):
            bad=deepcopy(m); change(bad); assert not audit(root,bad)['passed']
        reject(lambda x:x.update(platform='android-arm64'))
        reject(lambda x:x['files'].pop(2))
        reject(lambda x:x['files'][2].update(sha256='0'*64))
        reject(lambda x:x['files'][2].update(bytes=0))
        reject(lambda x:x['files'][2].update(path='../weights.bin'))
        reject(lambda x:x['files'][2].update(path='C:/weights.bin'))
        reject(lambda x:x['files'].append(dict(x['files'][0],path='HAYUYA.EXE')))
        reject(lambda x:x['files'][2].update(path='NUL.bin'))
        (root/'weights.bin').unlink(); assert not audit(root,m)['passed']
        (root/'weights.bin').symlink_to(root/'runtime.bin'); assert not audit(root,m)['passed']
        (root/'weights.bin').unlink(); (root/'weights.bin').write_bytes(b'weights.bin')
        (root/'Hayuya.exe').rename(root/'Hayuya.apk'); android=deepcopy(m); android['platform']='android-arm64'; android['files'][0]['path']='Hayuya.apk'; assert audit(root,android)['passed']
    print('PASS: 14 synthetic offline bundle assertions; no executable or inference certified')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--self-test',action='store_true'); parser.add_argument('--root',type=Path); parser.add_argument('--manifest',type=Path); args=parser.parse_args()
    if args.self_test: self_test()
    elif args.root and args.manifest:
        result=audit(args.root,json.loads(args.manifest.read_text())); print(json.dumps(result,indent=2)); raise SystemExit(0 if result['passed'] else 3)
    else: parser.error('--root and --manifest required')
