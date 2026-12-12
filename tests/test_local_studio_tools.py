import os
import json
import zipfile
import hashlib
import time
import pytest
from fastapi.testclient import TestClient

from core.db import _BASE_SCHEMA, db_conn, get_db
from core.config import DATA_DIR, OUTPUTS_DIR


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path, monkeypatch):
    """Provide an isolated SQLite database and output directories for testing."""
    test_db = tmp_path / "test_studio.db"
    test_outputs = tmp_path / "outputs"
    test_outputs.mkdir(parents=True, exist_ok=True)
    test_data = tmp_path / "data"
    test_data.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr("core.config.DB_PATH", str(test_db))
    monkeypatch.setattr("core.config.OUTPUTS_DIR", str(test_outputs))
    monkeypatch.setattr("core.config.DATA_DIR", str(test_data))
    monkeypatch.setattr("api.routers.projects.OUTPUTS_DIR", str(test_outputs))
    monkeypatch.setattr("api.routers.projects.DATA_DIR", str(test_data))

    with get_db() as conn:
        conn.executescript(_BASE_SCHEMA)
        conn.commit()


@pytest.fixture
def client():
    from main import app
    return TestClient(app)


def test_batch_presets_crud(client):
    # 1. Initial list should be empty
    res = client.get("/batch/presets")
    assert res.status_code == 200
    assert res.json() == []

    # 2. Create a new preset
    payload = {
        "name": "E-Learning Spanish Preset",
        "voice_id": "profile_esp_1",
        "langs": ["es", "fr"],
        "preserve_bg": True,
        "translation_provider": "argos",
        "settings": {"sample_rate": 24000, "denoise": True},
    }
    create_res = client.post("/batch/presets", json=payload)
    assert create_res.status_code == 200
    created = create_res.json()
    preset_id = created["id"]
    assert created["name"] == "E-Learning Spanish Preset"
    assert created["langs"] == ["es", "fr"]
    assert created["preserve_bg"] is True
    assert created["settings"] == {"sample_rate": 24000, "denoise": True}

    # 3. List presets
    list_res = client.get("/batch/presets")
    assert list_res.status_code == 200
    presets = list_res.json()
    assert len(presets) == 1
    assert presets[0]["id"] == preset_id

    # 4. Delete preset
    del_res = client.delete(f"/batch/presets/{preset_id}")
    assert del_res.status_code == 200
    assert del_res.json() == {"deleted": preset_id}

    # Verify empty again
    assert client.get("/batch/presets").json() == []


def test_batch_last_settings_memory(client):
    # Default settings before any job or save
    get_res = client.get("/batch/last-settings")
    assert get_res.status_code == 200
    default_settings = get_res.json()
    assert "langs" in default_settings
    assert "preserve_bg" in default_settings

    # Update last settings
    new_settings = {
        "voice_id": "narrator_v2",
        "langs": ["de", "ja"],
        "preserve_bg": False,
        "translation_provider": "argos",
    }
    post_res = client.post("/batch/last-settings", json=new_settings)
    assert post_res.status_code == 200
    assert post_res.json() == new_settings

    # Verify retrieval
    verify_res = client.get("/batch/last-settings")
    assert verify_res.status_code == 200
    assert verify_res.json() == new_settings


def test_project_versions_and_diff(client, tmp_path):
    # Setup dummy audio file
    audio_file = tmp_path / "outputs" / "take_v1.wav"
    audio_file.write_bytes(b"RIFF dummy wav audio data")

    # Create project
    proj_req = {
        "name": "Audiobook Chapter 1",
        "video_path": "",
        "audio_path": str(audio_file),
        "duration": 4.5,
        "state": {
            "segments": [
                {"id": "s1", "start": 0.0, "end": 2.0, "text": "Once upon a time in a faraway forest."},
                {"id": "s2", "start": 2.2, "end": 4.5, "text": "There lived an owl named Archimedes."},
            ]
        },
    }
    create_proj = client.post("/projects", json=proj_req)
    assert create_proj.status_code == 200
    proj_id = create_proj.json()["id"]

    # Snapshot v1
    v1_res = client.post(
        f"/projects/{proj_id}/versions",
        json={"label": "Rough Cut v1", "note": "Initial narration approved by editor"},
    )
    assert v1_res.status_code == 200
    v1_data = v1_res.json()
    v1_id = v1_data["id"]
    assert v1_data["version_number"] == 1
    assert v1_data["label"] == "Rough Cut v1"

    # Update project with new text
    audio_v2 = tmp_path / "outputs" / "take_v2.wav"
    audio_v2.write_bytes(b"RIFF modified dummy wav")

    client.put(
        f"/projects/{proj_id}",
        json={
            "name": "Audiobook Chapter 1",
            "video_path": "",
            "audio_path": str(audio_v2),
            "duration": 5.0,
            "state": {
                "segments": [
                    {"id": "s1", "start": 0.0, "end": 2.0, "text": "Once upon a time in an ancient forest."},
                    {"id": "s2", "start": 2.2, "end": 4.5, "text": "There lived an owl named Archimedes."},
                    {"id": "s3", "start": 4.6, "end": 5.0, "text": "He was very wise."},
                ]
            },
        },
    )

    # Snapshot v2
    v2_res = client.post(
        f"/projects/{proj_id}/versions",
        json={"label": "Polished v2", "note": "Added third segment"},
    )
    assert v2_res.status_code == 200
    v2_id = v2_res.json()["id"]
    assert v2_res.json()["version_number"] == 2

    # List versions
    versions_list = client.get(f"/projects/{proj_id}/versions").json()
    assert len(versions_list) == 2
    assert versions_list[0]["version_number"] == 2
    assert versions_list[1]["version_number"] == 1

    # Compare v1 vs v2
    compare_res = client.get(f"/projects/{proj_id}/versions/compare?v1={v1_id}&v2={v2_id}")
    assert compare_res.status_code == 200
    cmp_data = compare_res.json()
    assert cmp_data["audio_changed"] is True
    assert cmp_data["segments_count_v1"] == 2
    assert cmp_data["segments_count_v2"] == 3
    assert cmp_data["changed_segments_count"] == 2  # s1 modified, s3 added

    # Restore v1
    restore_res = client.post(f"/projects/{proj_id}/versions/{v1_id}/restore")
    assert restore_res.status_code == 200
    assert restore_res.json()["restored"] is True

    # Verify project restored
    proj_restored = client.get(f"/projects/{proj_id}").json()
    assert proj_restored["audio_path"] == str(audio_file)
    assert len(proj_restored["state"]["segments"]) == 2
    assert proj_restored["state"]["segments"][0]["text"] == "Once upon a time in a faraway forest."


def test_preflight_checks(client, tmp_path):
    audio_path = tmp_path / "outputs" / "preflight_audio.wav"
    audio_path.write_bytes(b"RIFF wave test content")

    # 1. Project with valid segments and audio
    proj_req = {
        "name": "Commercial Ad 30s",
        "video_path": "",
        "audio_path": str(audio_path),
        "duration": 5.0,
        "state": {
            "segments": [
                {"id": "1", "start": 0.0, "end": 2.5, "text": "Discover our new product today."},
                {"id": "2", "start": 2.6, "end": 5.0, "text": "Available at your nearest store."},
            ]
        },
    }
    proj_id = client.post("/projects", json=proj_req).json()["id"]

    pf_res = client.post(f"/projects/{proj_id}/preflight")
    assert pf_res.status_code == 200
    pf_data = pf_res.json()
    assert pf_data["ready"] is True
    assert pf_data["errors"] == 0

    # 2. Project with invalid timing monotonicity (start >= end) and non-existent audio
    bad_proj_req = {
        "name": "Faulty Project",
        "video_path": "",
        "audio_path": "non_existent_file.wav",
        "duration": 5.0,
        "state": {
            "segments": [
                {"id": "1", "start": 4.0, "end": 2.0, "text": "Reversed timestamps"},
            ]
        },
    }
    bad_proj_id = client.post("/projects", json=bad_proj_req).json()["id"]

    bad_pf_res = client.post(f"/projects/{bad_proj_id}/preflight")
    assert bad_pf_res.status_code == 200
    bad_pf_data = bad_pf_res.json()
    assert bad_pf_data["ready"] is False
    assert bad_pf_data["errors"] > 0
    check_names = {c["name"]: c["status"] for c in bad_pf_data["checks"]}
    assert check_names.get("Timing Monotonicity") == "fail"
    assert check_names.get("Master Audio Asset") == "fail"


def test_delivery_packaging(client, tmp_path):
    audio_path = tmp_path / "outputs" / "final_mix.wav"
    audio_content = b"RIFF 1234567890 MASTER AUDIO WAV"
    audio_path.write_bytes(audio_content)

    proj_req = {
        "name": "Documentary Ep1",
        "video_path": "",
        "audio_path": str(audio_path),
        "duration": 7.2,
        "state": {
            "segments": [
                {"id": "1", "start": 0.5, "end": 3.2, "text": "Deep beneath the ocean surface."},
                {"id": "2", "start": 3.5, "end": 7.0, "text": "Mysteries remain undiscovered."},
            ]
        },
    }
    proj_id = client.post("/projects", json=proj_req).json()["id"]

    pkg_res = client.post(
        f"/projects/{proj_id}/delivery-package",
        json={
            "include_audio": True,
            "include_subtitles_srt": True,
            "include_subtitles_vtt": True,
            "include_metadata": True,
        },
    )
    assert pkg_res.status_code == 200
    pkg_data = pkg_res.json()
    assert pkg_data["success"] is True
    zip_path = pkg_data["path"]
    assert os.path.isfile(zip_path)

    # Inspect zip contents
    with zipfile.ZipFile(zip_path, "r") as zf:
        namelist = zf.namelist()
        assert "master_audio.wav" in namelist
        assert "subtitles.srt" in namelist
        assert "subtitles.vtt" in namelist
        assert "metadata.json" in namelist
        assert "manifest.json" in namelist

        # Verify SRT format
        srt_text = zf.read("subtitles.srt").decode("utf-8")
        assert "00:00:00,500 --> 00:00:03,200" in srt_text
        assert "Deep beneath the ocean surface." in srt_text

        # Verify VTT format
        vtt_text = zf.read("subtitles.vtt").decode("utf-8")
        assert vtt_text.startswith("WEBVTT")
        assert "00:00:00.500 --> 00:00:03.200" in vtt_text

        # Verify Manifest hashes
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert "master_audio.wav" in manifest["files"]
        expected_audio_hash = hashlib.sha256(audio_content).hexdigest()
        assert manifest["files"]["master_audio.wav"] == expected_audio_hash
