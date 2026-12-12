"""Reference immutable media without duplicating file contents."""
import hashlib
import os
import time
import uuid
from pathlib import Path


def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as file:
        for block in iter(lambda:file.read(1024*1024),b''):
            result.update(block)
    return result.hexdigest()


def ensure_media_reference(source,destination):
    """NTFS hard link; cross-volume copying is deliberately forbidden."""
    source=Path(source).resolve(strict=True)
    destination=Path(destination).absolute()
    if not source.is_file():raise ValueError('源素材不是文件：'+str(source))
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists() and os.path.samefile(source,destination):
        return False
    original_stat=source.stat()
    if destination.exists():
        if destination.is_symlink():raise ValueError('目标已经是符号链接，请先核对：'+str(destination))
        if destination.stat().st_size!=original_stat.st_size or digest(source)!=digest(destination):
            raise ValueError('目标内容与源文件不同，未覆盖：'+str(destination))
    temporary=destination.with_name('.media-reference-'+uuid.uuid4().hex)
    try:
        # No copy fallback: a different volume/filesystem must use a source service.
        os.link(source,temporary)
        current=source.stat()
        if (current.st_size,current.st_mtime_ns)!=(original_stat.st_size,original_stat.st_mtime_ns):
            raise ValueError('源素材正在变化，停止替换')
        for attempt in range(10):
            try:
                os.replace(temporary,destination)
                break
            except PermissionError:
                if attempt==9:raise
                time.sleep(.1)
        return True
    finally:
        if temporary.exists():temporary.unlink()
