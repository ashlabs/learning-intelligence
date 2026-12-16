"""HTTP integration tests for curriculum document ingestion."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.curriculum_source import get_document_storage
from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.main import create_app
from app.services.document_processing import process_next_extraction
from app.storage.documents import LocalDocumentStorage

BASE_URL = "/api/v1/curricula"

DOCUMENT_CONTENT = b"# Mathematics\n\n## Fractions\nAdd and subtract fractions."


@pytest.fixture
def storage(tmp_path):
    return LocalDocumentStorage(str(tmp_path))


@pytest.fixture
def application(database_session, storage):
    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session

    application.dependency_overrides[get_document_storage] = lambda: storage

    yield application

    application.dependency_overrides.clear()


@pytest.fixture
def client(application):
    return TestClient(application)


@pytest.fixture
def account(application):
    account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: account

    return account


@pytest.fixture
def sources_url(client, account):
    response = client.post(
        BASE_URL,
        json={
            "title": "Grade 7 Mathematics",
            "subject": "Mathematics",
        },
    )

    assert response.status_code == 201

    curriculum_id = response.json()["curriculum_id"]

    return f"{BASE_URL}/{curriculum_id}/sources"


def upload_document(
    client,
    sources_url,
    revision=0,
    filename="syllabus.md",
    content=DOCUMENT_CONTENT,
):
    """Submit a multipart document upload."""
    return client.post(
        sources_url,
        files={
            "file": (filename, content, "text/markdown"),
        },
        data={"expected_revision": str(revision)},
    )


@pytest.fixture
def uploaded_source(client, sources_url):
    response = upload_document(client, sources_url)

    assert response.status_code == 201

    return response.json()


@pytest.fixture
def source_url(sources_url, uploaded_source):
    source_id = uploaded_source["source"]["source_id"]
    return f"{sources_url}/{source_id}"


def test_upload_document(uploaded_source):
    source = uploaded_source["source"]

    assert source["original_filename"] == "syllabus.md"
    assert source["media_type"] == "text/markdown"
    assert source["extraction_status"] == "pending"
    assert uploaded_source["draft_revision"] == 1
    assert "storage_key" not in source


def test_list_documents(client, sources_url, uploaded_source):
    response = client.get(sources_url)

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_retrieve_metadata(client, source_url):
    response = client.get(source_url)

    assert response.status_code == 200
    assert response.json()["extraction_status"] == "pending"


def test_download_original(client, source_url):
    response = client.get(f"{source_url}/content")

    assert response.status_code == 200
    assert response.content == DOCUMENT_CONTENT
    assert response.headers["content-disposition"] == "attachment"


def test_duplicate_upload(client, sources_url, uploaded_source):
    response = upload_document(client, sources_url, revision=1)

    assert response.status_code == 409


def test_stale_upload_revision(client, sources_url, uploaded_source):
    response = upload_document(
        client,
        sources_url,
        revision=0,
        content=b"Another syllabus",
    )

    assert response.status_code == 409


def test_unsupported_document_format(client, sources_url):
    response = upload_document(
        client,
        sources_url,
        filename="syllabus.docx",
    )

    assert response.status_code == 422


def test_empty_document(client, sources_url):
    response = upload_document(
        client,
        sources_url,
        content=b"",
    )

    assert response.status_code == 422


def test_unauthenticated_request(client):
    response = client.get(f"{BASE_URL}/{uuid4()}/sources")

    assert response.status_code == 401


def test_unauthorized_source_access(client, application, source_url):
    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    assert client.get(source_url).status_code == 404

    assert client.get(f"{source_url}/content").status_code == 404


def test_extracted_text_unavailable(client, source_url):
    response = client.get(f"{source_url}/extracted-text")

    assert response.status_code == 409


def test_schedule_extraction(client, source_url):
    response = client.post(
        f"{source_url}/extract",
        json={"expected_revision": 1},
    )

    assert response.status_code == 202
    assert response.json()["status"] == "pending"


def test_extraction_pipeline(client, database_session, storage, source_url):
    response = client.post(
        f"{source_url}/extract",
        json={"expected_revision": 1},
    )

    assert response.status_code == 202

    process_next_extraction(database_session, storage)

    response = client.get(f"{source_url}/extracted-text")

    assert response.status_code == 200

    result = response.json()

    assert "Add and subtract fractions." in result["extracted_text"]

    assert len(result["extraction_segments"]) == 3

    assert result["extraction_segments"][-1]["heading_path"] == [
        "Mathematics",
        "Fractions",
    ]

    response = client.get(f"{source_url}/jobs")

    assert response.status_code == 200

    job = response.json()[0]

    assert job["status"] == "succeeded"
    assert job["diagnostics"]["result_revision"] == 2


def test_unknown_source(client, sources_url):
    response = client.get(f"{sources_url}/{uuid4()}")

    assert response.status_code == 404


def test_delete_unprocessed_document(client, source_url, sources_url):
    response = client.delete(
        source_url,
        params={"expected_revision": 1},
    )

    assert response.status_code == 200
    assert response.json()["draft_revision"] == 2

    assert client.get(source_url).status_code == 404
    assert client.get(sources_url).json() == []


def test_reject_stale_source_deletion(client, source_url):
    response = client.delete(
        source_url,
        params={"expected_revision": 0},
    )

    assert response.status_code == 409
    assert client.get(source_url).status_code == 200


def test_reject_deletion_during_processing(client, source_url):
    response = client.post(
        f"{source_url}/extract",
        json={"expected_revision": 1},
    )

    assert response.status_code == 202

    response = client.delete(
        source_url,
        params={"expected_revision": 1},
    )

    assert response.status_code == 409


def test_delete_extracted_document(client, database_session, storage, source_url):
    response = client.post(
        f"{source_url}/extract",
        json={"expected_revision": 1},
    )

    assert response.status_code == 202

    process_next_extraction(database_session, storage)

    response = client.delete(
        source_url,
        params={"expected_revision": 2},
    )

    assert response.status_code == 200
    assert response.json()["draft_revision"] == 3

    assert client.get(source_url).status_code == 404

    assert not any(path.is_file() for path in storage.root.rglob("*"))


def test_reject_unauthorized_source_deletion(client, application, source_url):
    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    response = client.delete(
        source_url,
        params={"expected_revision": 1},
    )

    assert response.status_code == 404
