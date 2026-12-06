import io
import uuid
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_upload_document_success(client: AsyncClient):
    file_content = b"Electricity Bill for October 2026. Account: 987654. Total Due: $142.50. Due Date: Nov 15, 2026."
    files = {"file": ("electricity_bill.txt", io.BytesIO(file_content), "text/plain")}

    user_id = str(uuid.uuid4())
    headers = {"X-User-ID": user_id}

    response = await client.post("/api/v1/documents/upload", files=files, headers=headers)
    assert response.status_code == 202

    data = response.json()
    assert data["filename"] == "electricity_bill.txt"
    assert data["mime_type"] == "text/plain"
    assert data["file_size"] == len(file_content)
    assert data["status"] == "uploaded"
    assert data["user_id"] == user_id
    assert "id" in data


@pytest.mark.asyncio
async def test_upload_unsupported_media_type(client: AsyncClient):
    files = {"file": ("script.exe", io.BytesIO(b"MZ...executable"), "application/x-msdownload")}
    response = await client.post("/api/v1/documents/upload", files=files)
    assert response.status_code == 415


@pytest.mark.asyncio
async def test_get_document_status_not_found(client: AsyncClient):
    random_id = str(uuid.uuid4())
    response = await client.get(f"/api/v1/documents/{random_id}/status")
    assert response.status_code == 404
