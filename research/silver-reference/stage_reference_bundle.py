"""Stage owner-supplied VST3 and unmodified Resources in a disposable bundle.
This is a file-layout check only; no execution, activation, or LUNA DLL transplant.
"""
import argparse
import hashlib
import json
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

VST_NAME = 'uaudio_teletronix_la-2a_silver.vst3'
VST_SHA = '34dc07f577e2aeb955578ce04966d885cc51745fda871d5df28311f572fc6783'
ZIP_SHA = 'c19e74926a32ffd7fa9b282452b9e9ad053435cc4fa774206b1ff5b7b8310f07'

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def stage(vst, resources, target):
    if vst.stat().st_size != 11493672 or digest(vst) != VST_SHA:
        raise ValueError('VST3 identity mismatch')
    if resources.stat().st_size != 656124 or digest(resources) != ZIP_SHA:
        raise ValueError('Resources ZIP identity mismatch')
    bundle = target / VST_NAME
    if bundle.exists():
        raise FileExistsError(bundle)
    files = []
    with zipfile.ZipFile(resources) as z:
        if z.testzip() is not None:
            raise ValueError('Resources CRC failure')
        seen = set()
        for i in z.infolist():
            p = PurePosixPath(i.filename)
            if p.is_absolute() or '..' in p.parts or not p.parts or p.parts[0] != 'Resources' or '\\' in i.filename or ':' in i.filename:
                raise ValueError('Unexpected resource path')
            if stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError('Symlink not allowed')
            if i.is_dir():
                continue
            if i.filename.casefold() in seen:
                raise ValueError('Duplicate resource path')
            seen.add(i.filename.casefold())
            files.append((i, p))
        manifest = json.loads(z.read('Resources/manifest.json'))
        alg = manifest['algo_manifest']['uaudio_teletronix_la-2a_silver']
        if len(files) != 9 or alg['version'] != '1.3.16' or alg['build_number'] != 1292:
            raise ValueError('Unexpected resource manifest')
        binary = bundle / 'Contents' / 'x86_64-win' / VST_NAME
        try:
            binary.parent.mkdir(parents=True)
            shutil.copyfile(vst, binary)
            copied = []
            for i, p in files:
                dst = bundle / 'Contents' / Path(*p.parts)
                dst.parent.mkdir(parents=True, exist_ok=True)
                data = z.read(i)
                dst.write_bytes(data)
                if dst.read_bytes() != data:
                    raise ValueError('Resource copy mismatch')
                copied.append({'path':str(dst.relative_to(bundle)).replace('\\','/'),'size':len(data),'sha256':digest(dst)})
            if digest(binary) != VST_SHA:
                raise ValueError('Staged binary mismatch')
        except Exception:
            shutil.rmtree(bundle, ignore_errors=True)
            raise
    return {'status':'bundle_layout_verified_only','layout':'VST3 bundle candidate; vendor installed layout not independently confirmed','binary_sha256':digest(binary),'resources_sha256':ZIP_SHA,'resource_files':copied,'plugin_execution':'not_attempted','license_status':'not_independently_verified','luna_engine_transplant':False}

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--vst',type=Path,required=True)
    p.add_argument('--resources',type=Path,required=True)
    p.add_argument('--target',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    a = p.parse_args()
    a.report.write_text(json.dumps(stage(a.vst,a.resources,a.target),indent=2),encoding='utf-8')
