from hashlib import sha256
from pathlib import PureWindowsPath
from uuid import uuid4

from sqlalchemy import select, text
from starlette.concurrency import run_in_threadpool

from contracts.api import UploadResult
from contracts.models import Review, SourceSpan, VersionRef
from contracts.research import CatalogEntry
from ..errors import ApiFailure
from ..storage.models import ResearchUpload
from .catalog import Document
from .ingest import extract, MAX_BYTES


def upload_result(row):
    return UploadResult(upload_id=row.id, status=row.status, material_ids=[s['id'] for s in row.spans],
                        message=row.message)


def upload_document(row):
    entry = CatalogEntry(ref=VersionRef(id=str(row.id), version=1), title=row.filename,
        filename=row.filename, category='user_material', provenance='本人上传的原件',
        review=Review(), verification='user_supplied', note='个人材料，内容与法律效力待核对。')
    return Document(entry, [SourceSpan.model_validate(s) for s in row.spans])


async def own_upload(session, user, upload_id):
    row = await session.scalar(select(ResearchUpload).where(ResearchUpload.id == upload_id,
                                                           ResearchUpload.owner_id == user.id))
    if row is None:
        raise ApiFailure('NOT_FOUND', 404, '未找到可访问的原件。')
    return row


async def import_upload(session, user, key, file):
    name = PureWindowsPath(file.filename or '').name
    if not name or len(name) > 255 or any(ord(c) < 32 for c in name):
        raise ApiFailure('INVALID_FILENAME', 422, '文件名无效。')
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ApiFailure('FILE_TOO_LARGE', 413, '单份材料最多 8 MiB。')
    checksum = sha256(data).hexdigest()
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                          {'key': f'upload:{user.id}:{key}'})
    row = await session.scalar(select(ResearchUpload).where(ResearchUpload.owner_id == user.id,
                                                          ResearchUpload.request_key == key))
    if row is not None:
        if (row.checksum, row.filename) != (checksum, name):
            raise ApiFailure('IDEMPOTENCY_CONFLICT', 409, '相同请求键对应了不同材料。')
        return upload_result(row)
    identifier = uuid4()
    ref = VersionRef(id=str(identifier), version=1)
    status, message, spans = await run_in_threadpool(extract, name, data, ref)
    row = ResearchUpload(id=identifier, owner_id=user.id, request_key=key, filename=name,
                         checksum=checksum, original=data, status=status, message=message,
                         spans=[s.model_dump(mode='json') for s in spans])
    session.add(row)
    await session.flush()
    return upload_result(row)
