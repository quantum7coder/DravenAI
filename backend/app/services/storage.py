import os
from pathlib import Path
import uuid
import aiofiles
from fastapi import HTTPException, UploadFile, status

from app.config import settings


class StorageService:
    def __init__(self, storage_dir: Path | None = None) -> None:
        self.storage_dir = storage_dir or settings.DOCUMENTS_STORAGE_DIR
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def validate_file(self, file: UploadFile) -> None:
        if file.content_type not in settings.ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Unsupported file type '{file.content_type}'. Allowed types: {', '.join(settings.ALLOWED_MIME_TYPES)}",
            )

    async def save_upload_file(self, file: UploadFile, document_id: uuid.UUID) -> tuple[Path, int]:
        """Stream an uploaded file to storage under storage/documents/<uuid>.<ext>."""
        self.validate_file(file)

        # Extract extension safely
        original_ext = Path(file.filename or "").suffix.lower()
        if not original_ext:
            # Fallback extension from content type
            ext_map = {
                "application/pdf": ".pdf",
                "image/png": ".png",
                "image/jpeg": ".jpg",
                "text/plain": ".txt",
                "application/json": ".json",
            }
            original_ext = ext_map.get(file.content_type, ".bin")

        stored_filename = f"{document_id}{original_ext}"
        destination = self.storage_dir / stored_filename

        total_bytes = 0
        chunk_size = 1024 * 1024  # 1MB buffer

        async with aiofiles.open(destination, "wb") as out_file:
            while chunk := await file.read(chunk_size):
                total_bytes += len(chunk)
                if total_bytes > settings.MAX_UPLOAD_SIZE_BYTES:
                    # Clean up partial file
                    await out_file.close()
                    if destination.exists():
                        destination.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_BYTES / (1024 * 1024):.1f} MB",
                    )
                await out_file.write(chunk)

        return destination, total_bytes

    def delete_file(self, stored_path: str | Path) -> bool:
        p = Path(stored_path)
        if p.exists():
            p.unlink(missing_ok=True)
            return True
        return False


storage_service = StorageService()
