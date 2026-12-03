"""Optional feature routes; share the application's single audio-operation lock."""
from pathlib import Path
from typing import Callable, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.responses import FileResponse

from voice_take.voice_cloning.reference_audio import MAX_UPLOAD_BYTES
from voice_take.voice_cloning.schemas import ApprovalRequest, PreviewRequest
from voice_take.voice_cloning.service import voice_cloning_service


def create_voice_cloning_router(root: Callable[[], Path], operation_lock) -> APIRouter:
    router = APIRouter(prefix='/api/local-voices', tags=['Local voice experiment'])

    def service():
        current = voice_cloning_service(root())
        if not current.engine.enabled:
            raise HTTPException(404, 'Local voice cloning is disabled.')
        return current

    def run(action):
        if not operation_lock.acquire(blocking=False):
            raise HTTPException(409, 'Another audio operation is running. Wait for it to finish.')
        try:
            return action()
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        finally:
            operation_lock.release()

    @router.get('')
    def profiles():
        current = voice_cloning_service(root())
        return {'engine': current.engine.status(), 'profiles': [current.public(p) for p in current.repository.list()] if current.engine.enabled else []}

    @router.post('', status_code=201)
    def upload_reference(name: str = Form(min_length=1, max_length=60),
                         language: Literal['hi','en','hinglish'] = Form(),
                         consent: bool = Form(), audio: UploadFile = File()):
        if not consent or not name.strip():
            raise HTTPException(422, 'Enter a voice name and confirm you have permission to clone this voice.')
        data = audio.file.read(MAX_UPLOAD_BYTES+1)
        return run(lambda: service().create(name.strip(), language, data, Path(audio.filename or '').suffix.lower()))

    @router.post('/{profile_id}/preview')
    def generate_preview(profile_id: UUID, body: PreviewRequest):
        return run(lambda: service().preview(profile_id.hex, body.text.strip(), body.language))

    @router.post('/{profile_id}/approve')
    def approve_profile(profile_id: UUID, body: ApprovalRequest):
        return run(lambda: service().approve(profile_id.hex, body.preview_id))

    @router.delete('/{profile_id}', status_code=204)
    def delete_profile(profile_id: UUID):
        run(lambda: service().repository.delete(profile_id.hex))

    @router.get('/{profile_id}/files/{filename}')
    def profile_audio(profile_id: UUID, filename: Literal['recording.wav','preview.wav']):
        current = service()
        try:
            profile = current.repository.read(profile_id.hex)
        except ValueError as error:
            raise HTTPException(404, str(error)) from None
        if filename == 'preview.wav' and profile['state'] not in ('previewed','ready'):
            raise HTTPException(404, 'No completed generated preview is available.')
        path = current.repository.folder(profile_id.hex) / filename
        if not path.is_file():
            raise HTTPException(404, 'This recording is unavailable.')
        return FileResponse(path, media_type='audio/wav')

    return router
