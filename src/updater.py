# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Check a release manifest and stage only files whose contents changed."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, Request, build_opener
import zlib


VERSION = '1.0.16'
EXE = 'kana macro.exe'
HELPER = 'kana-update.exe'
MANIFEST_LIMIT = 4 * 1024 * 1024


class SecureRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme!='https':
            raise ValueError('An update download tried to leave HTTPS.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def version_key(version):
    if not isinstance(version,str) or not re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}',version):
        raise ValueError('The release version must have three numeric parts.')
    return tuple(map(int,version.split('.')))


def managed_path(name):
    path = PurePosixPath(name)
    if (str(path)!=name or path.is_absolute() or any(
            part in ('.','..') or part.endswith((' ','.'))
            or not re.fullmatch(r'[a-zA-Z0-9_.+ -]+',part)
            or PurePosixPath(part).stem.upper() in
            {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
            for part in path.parts)):
        raise ValueError(f'Invalid update path {name!r}.')
    if name not in (EXE,HELPER) and not name.startswith('_internal/'):
        raise ValueError(f'The release cannot replace {name!r}.')
    if path.name.lower() in ('rods.json','update-source.txt'):
        raise ValueError('The release cannot replace personal settings.')
    return path


def file_hash(path):
    with path.open('rb') as file:
        digest = sha256()
        for data in iter(lambda:file.read(1024*1024),b''):
            digest.update(data)
    return digest.hexdigest()


def local_file(root, path):
    target = root.joinpath(*path.parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Update path points outside the app folder: {path}')
    return target


@dataclass(frozen=True)
class FileUpdate:
    path: PurePosixPath
    url: str
    size: int
    digest: str
    offset: int | None = None
    packed_size: int | None = None


class UpdateFeed:
    def __init__(self, root, url):
        self.root = root
        source = urlsplit(url)
        if source.scheme!='https' or not source.hostname or source.username or source.password:
            raise ValueError('The update source must be an HTTPS manifest URL.')
        self.url = url
        self.client = build_opener(HTTPSHandler(),SecureRedirects())

    def open(self, url):
        return self.client.open(url,timeout=20)

    def check(self):
        with self.open(self.url) as response:
            raw = response.read(MANIFEST_LIMIT+1)
        if len(raw)>MANIFEST_LIMIT:
            raise ValueError('Update manifest is too large.')
        manifest = json.loads(raw)
        version = manifest['version']
        if version_key(version)<=version_key(VERSION):
            return version,[]
        changes = []
        seen = set()
        for item in manifest['files']:
            path = managed_path(item['path'])
            key = str(path).casefold()
            if key in seen:
                raise ValueError('The update contains a duplicate file.')
            seen.add(key)
            size,digest = item['size'],item['sha256']
            if type(size) is not int or not 0<=size<=512*1024**2 or not re.fullmatch(r'[a-f0-9]{64}',digest):
                raise ValueError(f'Invalid update metadata for {path}.')
            relative = item['url']
            link = urlsplit(relative)
            if (link.scheme or link.netloc or relative.startswith(('/','\\'))
                    or any(part in ('..','.') for part in link.path.split('/')) or '\\' in relative):
                raise ValueError('Update files must use paths relative to the trusted manifest.')
            target = local_file(self.root,path)
            if not (target.is_file() and target.stat().st_size==size and file_hash(target)==digest):
                offset,packed = item.get('offset'),item.get('packed_size')
                if (offset is None)!=(packed is None) or (offset is not None and
                        (type(offset) is not int or type(packed) is not int or offset<0
                         or not 0<packed<=512*1024**2)):
                    raise ValueError(f'Invalid download range for {path}.')
                changes.append(FileUpdate(path,urljoin(self.url,relative),size,digest,offset,packed))
        if EXE.casefold() not in seen:
            raise ValueError('The release does not include the main app.')
        return version,changes

    def fetch(self, change, dest):
        if change.offset is None:
            request = change.url
            remaining = change.size
            decoder = None
        else:
            remaining = change.packed_size
            start,end = change.offset,change.offset+remaining-1
            request = Request(change.url,headers={'Range':f'bytes={start}-{end}','Accept-Encoding':'identity'})
            decoder = zlib.decompressobj(-zlib.MAX_WBITS)
        written = 0
        with self.open(request) as source:
            if decoder and (source.status!=206 or
                    not source.headers.get('Content-Range','').startswith(f'bytes {start}-{end}/')):
                raise ValueError('The release server did not return the requested file range.')
            while remaining:
                chunk = source.read(min(remaining,65536))
                if not chunk:
                    raise ValueError(f'Incomplete download for {change.path}.')
                remaining -= len(chunk)
                output = decoder.decompress(chunk,change.size-written+1) if decoder else chunk
                written += len(output)
                if written>change.size or (decoder and decoder.unconsumed_tail):
                    raise ValueError(f'Unexpected download size for {change.path}.')
                dest.write(output)
            if (source.read(1) or written!=change.size
                    or (decoder and (not decoder.eof or decoder.unused_data))):
                raise ValueError(f'Unexpected download size for {change.path}.')

    def stage(self, changes):
        stage = Path(tempfile.mkdtemp(prefix='.kana-update-',dir=self.root))
        try:
            for change in changes:
                target = stage.joinpath('files',*change.path.parts)
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open('wb') as dest:
                    self.fetch(change,dest)
                if file_hash(target)!=change.digest:
                    raise ValueError(f'Could not verify {change.path}.')
            (stage/'files.txt').write_text('\n'.join(str(change.path) for change in changes),encoding='utf-8')
            shutil.copy2(self.root/HELPER,stage/HELPER)
        except Exception:
            shutil.rmtree(stage,ignore_errors=True)
            raise
        return stage

    def apply(self, stage, pid):
        executable = Path(tempfile.mkdtemp(prefix='kana-updater-'))/HELPER
        shutil.copy2(stage/HELPER,executable)
        subprocess.Popen([str(executable),str(self.root),str(stage),str(pid)],
                         cwd=str(self.root),creationflags=subprocess.CREATE_NO_WINDOW)


def app_folder():
    """Where the settings and reports are: beside the app, or beside Start Fisch.cmd."""
    return Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent.parent
