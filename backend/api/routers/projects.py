import os
import uuid
import time
import json
import zipfile
import hashlib
import tempfile
import shutil
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from core.db import db_conn
from core.config import DATA_DIR, OUTPUTS_DIR
from core.version import APP_VERSION
from core import event_bus
from schemas.requests import ProjectSaveRequest

router = APIRouter()


class ProjectRenameRequest(BaseModel):
    name: str


class ProjectVersionCreate(BaseModel):
    label: Optional[str] = ""
    note: Optional[str] = ""
    metadata: Optional[Dict[str, Any]] = None


class DeliveryPackageRequest(BaseModel):
    include_audio: bool = True
    include_subtitles_srt: bool = True
    include_subtitles_vtt: bool = True
    include_metadata: bool = True


def _format_srt_time(seconds: float) -> str:
    secs = max(0.0, float(seconds))
    hrs = int(secs // 3600)
    mins = int((secs % 3600) // 60)
    s = int(secs % 60)
    ms = int(round((secs - int(secs)) * 1000))
    return f"{hrs:02d}:{mins:02d}:{s:02d},{ms:03d}"


def _format_vtt_time(seconds: float) -> str:
    secs = max(0.0, float(seconds))
    hrs = int(secs // 3600)
    mins = int((secs % 3600) // 60)
    s = int(secs % 60)
    ms = int(round((secs - int(secs)) * 1000))
    return f"{hrs:02d}:{mins:02d}:{s:02d}.{ms:03d}"


@router.get("/projects")
async def list_projects():
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT id, name, video_path, duration, created_at, updated_at FROM studio_projects ORDER BY updated_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/projects/{project_id}")
async def get_project(project_id: str):
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM studio_projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    result = dict(row)
    if result.get("state_json"):
        try:
            result["state"] = json.loads(result["state_json"])
        except Exception:
            result["state"] = {}
    else:
        result["state"] = {}
    return result


@router.post("/projects")
async def create_project(req: ProjectSaveRequest):
    project_id = str(uuid.uuid4())[:8]
    now = time.time()
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO studio_projects (id, name, video_path, audio_path, duration, state_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (project_id, req.name, req.video_path, req.audio_path, req.duration, json.dumps(req.state), now, now),
        )
    event_bus.emit("projects", {"action": "created", "id": project_id})
    return {"id": project_id, "name": req.name, "created_at": now}


@router.put("/projects/{project_id}")
async def update_project(project_id: str, req: ProjectSaveRequest):
    with db_conn() as conn:
        row = conn.execute("SELECT id FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")
        now = time.time()
        conn.execute(
            "UPDATE studio_projects SET name=?, video_path=?, audio_path=?, duration=?, state_json=?, updated_at=? WHERE id=?",
            (req.name, req.video_path, req.audio_path, req.duration, json.dumps(req.state), now, project_id),
        )
    event_bus.emit("projects", {"action": "updated", "id": project_id})
    return {"id": project_id, "name": req.name, "updated_at": now}


@router.patch("/projects/{project_id}")
async def rename_project(project_id: str, req: ProjectRenameRequest):
    """Lightweight rename — updates only the project name (and updated_at),
    without re-serialising the whole state blob like PUT does."""
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name cannot be empty")
    now = time.time()
    with db_conn() as conn:
        row = conn.execute("SELECT id FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")
        conn.execute(
            "UPDATE studio_projects SET name=?, updated_at=? WHERE id=?",
            (name, now, project_id),
        )
    event_bus.emit("projects", {"action": "renamed", "id": project_id})
    return {"id": project_id, "name": name, "updated_at": now}


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str):
    with db_conn() as conn:
        conn.execute("DELETE FROM studio_projects WHERE id=?", (project_id,))
    event_bus.emit("projects", {"action": "deleted", "id": project_id})
    return {"deleted": project_id}


# ── Approved Version History ──────────────────────────────────────────

@router.get("/projects/{project_id}/versions")
async def list_project_versions(project_id: str):
    """List all approved snapshot versions for a project."""
    with db_conn() as conn:
        proj = conn.execute("SELECT id FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        rows = conn.execute(
            "SELECT id, project_id, version_number, label, note, audio_path, video_path, metadata_json, approved_at "
            "FROM project_versions WHERE project_id=? ORDER BY version_number DESC",
            (project_id,),
        ).fetchall()
    versions = []
    for r in rows:
        d = dict(r)
        try:
            d["metadata"] = json.loads(d["metadata_json"]) if d.get("metadata_json") else {}
        except Exception:
            d["metadata"] = {}
        versions.append(d)
    return versions


@router.post("/projects/{project_id}/versions")
async def create_project_version(project_id: str, req: ProjectVersionCreate):
    """Snapshot the current project state and audio into an approved version."""
    now = time.time()
    with db_conn() as conn:
        proj = conn.execute("SELECT * FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")

        last_ver_row = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) FROM project_versions WHERE project_id=?",
            (project_id,),
        ).fetchone()
        next_ver = (last_ver_row[0] if last_ver_row else 0) + 1
        version_id = str(uuid.uuid4())[:12]
        meta_json = json.dumps(req.metadata or {})
        label = (req.label or "").strip() or f"v{next_ver}"
        note = (req.note or "").strip()

        conn.execute(
            "INSERT INTO project_versions "
            "(id, project_id, version_number, label, note, audio_path, video_path, state_json, metadata_json, approved_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                version_id,
                project_id,
                next_ver,
                label,
                note,
                proj["audio_path"],
                proj["video_path"],
                proj["state_json"],
                meta_json,
                now,
            ),
        )
    event_bus.emit("project_versions", {"action": "created", "project_id": project_id, "version_id": version_id, "version_number": next_ver})
    return {
        "id": version_id,
        "project_id": project_id,
        "version_number": next_ver,
        "label": label,
        "note": note,
        "audio_path": proj["audio_path"],
        "video_path": proj["video_path"],
        "metadata": req.metadata or {},
        "approved_at": now,
    }


@router.post("/projects/{project_id}/versions/{version_id}/restore")
async def restore_project_version(project_id: str, version_id: str):
    """Restore a previously approved version snapshot to the live project."""
    now = time.time()
    with db_conn() as conn:
        ver = conn.execute(
            "SELECT * FROM project_versions WHERE id=? AND project_id=?",
            (version_id, project_id),
        ).fetchone()
        if not ver:
            raise HTTPException(status_code=404, detail="Version not found")

        conn.execute(
            "UPDATE studio_projects SET audio_path=?, video_path=?, state_json=?, updated_at=? WHERE id=?",
            (ver["audio_path"], ver["video_path"], ver["state_json"], now, project_id),
        )
    event_bus.emit("projects", {"action": "restored", "id": project_id, "version_id": version_id})
    return {
        "restored": True,
        "project_id": project_id,
        "version_id": version_id,
        "version_number": ver["version_number"],
        "updated_at": now,
    }


@router.delete("/projects/{project_id}/versions/{version_id}")
async def delete_project_version(project_id: str, version_id: str):
    """Delete an approved version snapshot."""
    with db_conn() as conn:
        res = conn.execute(
            "DELETE FROM project_versions WHERE id=? AND project_id=?",
            (version_id, project_id),
        )
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Version not found")
    event_bus.emit("project_versions", {"action": "deleted", "project_id": project_id, "version_id": version_id})
    return {"deleted": version_id}


@router.get("/projects/{project_id}/versions/compare")
async def compare_project_versions(project_id: str, v1: str, v2: Optional[str] = None):
    """Compare two versions or compare one version against current project state."""
    with db_conn() as conn:
        proj_row = conn.execute("SELECT * FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not proj_row:
            raise HTTPException(status_code=404, detail="Project not found")
        proj = dict(proj_row)

        r1 = conn.execute(
            "SELECT * FROM project_versions WHERE id=? AND project_id=?",
            (v1, project_id),
        ).fetchone()
        if not r1:
            raise HTTPException(status_code=404, detail=f"Version '{v1}' not found")
        row1 = dict(r1)

        if v2:
            r2 = conn.execute(
                "SELECT * FROM project_versions WHERE id=? AND project_id=?",
                (v2, project_id),
            ).fetchone()
            if not r2:
                raise HTTPException(status_code=404, detail=f"Version '{v2}' not found")
            row2 = dict(r2)
            state2 = json.loads(row2["state_json"]) if row2.get("state_json") else {}
            label2 = row2["label"] or f"v{row2['version_number']}"
            audio2 = row2["audio_path"]
            video2 = row2["video_path"]
            v2_info = {"id": row2["id"], "version_number": row2["version_number"], "label": label2, "approved_at": row2["approved_at"]}
        else:
            state2 = json.loads(proj["state_json"]) if proj.get("state_json") else {}
            label2 = "Current State"
            audio2 = proj["audio_path"]
            video2 = proj["video_path"]
            v2_info = {"id": "current", "version_number": None, "label": label2, "updated_at": proj["updated_at"]}

    state1 = json.loads(row1["state_json"]) if row1.get("state_json") else {}
    v1_info = {"id": row1["id"], "version_number": row1["version_number"], "label": row1["label"], "approved_at": row1["approved_at"]}

    def _extract_segments(state_dict):
        if not isinstance(state_dict, dict):
            return []
        if "segments" in state_dict and isinstance(state_dict["segments"], list):
            return state_dict["segments"]
        tracks = state_dict.get("tracks", [])
        if isinstance(tracks, list) and tracks:
            for t in tracks:
                if isinstance(t, dict) and "segments" in t and isinstance(t["segments"], list):
                    return t["segments"]
        return []

    segs1 = _extract_segments(state1)
    segs2 = _extract_segments(state2)

    segment_diffs = []
    max_len = max(len(segs1), len(segs2))
    for i in range(max_len):
        s1 = segs1[i] if i < len(segs1) else None
        s2 = segs2[i] if i < len(segs2) else None
        if s1 is not None and s2 is None:
            segment_diffs.append({
                "index": i,
                "status": "removed",
                "v1_text": s1.get("text", "") if isinstance(s1, dict) else str(s1),
                "v2_text": "",
                "v1_start": s1.get("start", 0) if isinstance(s1, dict) else 0,
                "v2_start": None,
            })
        elif s1 is None and s2 is not None:
            segment_diffs.append({
                "index": i,
                "status": "added",
                "v1_text": "",
                "v2_text": s2.get("text", "") if isinstance(s2, dict) else str(s2),
                "v1_start": None,
                "v2_start": s2.get("start", 0) if isinstance(s2, dict) else 0,
            })
        else:
            t1 = s1.get("text", "") if isinstance(s1, dict) else str(s1)
            t2 = s2.get("text", "") if isinstance(s2, dict) else str(s2)
            st1 = s1.get("start", 0) if isinstance(s1, dict) else 0
            st2 = s2.get("start", 0) if isinstance(s2, dict) else 0
            en1 = s1.get("end", 0) if isinstance(s1, dict) else 0
            en2 = s2.get("end", 0) if isinstance(s2, dict) else 0
            if t1 != t2 or abs(st1 - st2) > 0.01 or abs(en1 - en2) > 0.01:
                segment_diffs.append({
                    "index": i,
                    "status": "modified",
                    "v1_text": t1,
                    "v2_text": t2,
                    "v1_start": st1,
                    "v2_start": st2,
                    "v1_end": en1,
                    "v2_end": en2,
                })

    return {
        "project_id": project_id,
        "v1": v1_info,
        "v2": v2_info,
        "audio_changed": (row1["audio_path"] != audio2),
        "video_changed": (row1["video_path"] != video2),
        "segments_count_v1": len(segs1),
        "segments_count_v2": len(segs2),
        "changed_segments_count": len(segment_diffs),
        "segment_diffs": segment_diffs,
    }


# ── Preflight Checks ──────────────────────────────────────────────────

@router.post("/projects/{project_id}/preflight")
async def run_preflight_checks(project_id: str):
    """Run comprehensive local preflight checks on project assets, timings, and configuration."""
    with db_conn() as conn:
        proj_row = conn.execute("SELECT * FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not proj_row:
            raise HTTPException(status_code=404, detail="Project not found")
        proj = dict(proj_row)
        voices_rows = conn.execute("SELECT id, name FROM voice_profiles").fetchall()
        known_voice_ids = {r["id"] for r in voices_rows}

    checks = []
    errors = 0
    warnings = 0

    # 1. Project record
    checks.append({
        "name": "Project Metadata",
        "status": "pass",
        "message": f"Project '{proj['name']}' found and verified",
    })

    # 2. Parse State
    state = {}
    if proj.get("state_json"):
        try:
            state = json.loads(proj["state_json"])
            checks.append({
                "name": "Project State Schema",
                "status": "pass",
                "message": "Project state JSON is well-formed",
            })
        except Exception as exc:
            errors += 1
            checks.append({
                "name": "Project State Schema",
                "status": "fail",
                "message": f"Project state JSON is corrupted: {exc}",
            })
    else:
        warnings += 1
        checks.append({
            "name": "Project State Schema",
            "status": "warn",
            "message": "Project state is empty",
        })

    # 3. Master Audio Verification
    audio_path = proj.get("audio_path")
    if audio_path:
        candidate_paths = [audio_path]
        if not os.path.isabs(audio_path):
            candidate_paths.append(os.path.join(OUTPUTS_DIR, audio_path))
            candidate_paths.append(os.path.join(DATA_DIR, audio_path))

        resolved_audio = next((p for p in candidate_paths if os.path.isfile(p)), None)
        if resolved_audio:
            size_bytes = os.path.getsize(resolved_audio)
            if size_bytes > 0:
                checks.append({
                    "name": "Master Audio Asset",
                    "status": "pass",
                    "message": f"Audio file verified ({round(size_bytes / 1024, 1)} KB on disk)",
                })
            else:
                errors += 1
                checks.append({
                    "name": "Master Audio Asset",
                    "status": "fail",
                    "message": "Audio file on disk is 0 bytes (empty file)",
                })
        else:
            errors += 1
            checks.append({
                "name": "Master Audio Asset",
                "status": "fail",
                "message": f"Audio file not found on disk at {audio_path}",
            })
    else:
        warnings += 1
        checks.append({
            "name": "Master Audio Asset",
            "status": "warn",
            "message": "No master audio file attached to this project",
        })

    # 4. Source Video (if any)
    video_path = proj.get("video_path")
    if video_path:
        candidate_video_paths = [video_path]
        if not os.path.isabs(video_path):
            candidate_video_paths.append(os.path.join(DATA_DIR, "batch", video_path))
            candidate_video_paths.append(os.path.join(DATA_DIR, video_path))
        resolved_video = next((p for p in candidate_video_paths if os.path.isfile(p)), None)
        if resolved_video:
            checks.append({
                "name": "Source Video",
                "status": "pass",
                "message": "Source video file exists and is accessible",
            })
        else:
            warnings += 1
            checks.append({
                "name": "Source Video",
                "status": "warn",
                "message": f"Referenced source video not found at {video_path}",
            })

    # 5. Segments and Timing Monotonicity
    segments = []
    if isinstance(state, dict):
        if "segments" in state and isinstance(state["segments"], list):
            segments = state["segments"]
        elif "tracks" in state and isinstance(state["tracks"], list):
            for t in state["tracks"]:
                if isinstance(t, dict) and "segments" in t and isinstance(t["segments"], list):
                    segments.extend(t["segments"])

    if not segments:
        warnings += 1
        checks.append({
            "name": "Timeline Segments",
            "status": "warn",
            "message": "No timeline segments defined",
        })
    else:
        time_monotonic = True
        empty_texts = 0
        unknown_voices = 0
        prev_end = 0.0
        overlaps = 0

        for idx, seg in enumerate(segments):
            if not isinstance(seg, dict):
                continue
            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", 0.0))
            text = str(seg.get("text", "")).strip()
            voice_id = seg.get("voice_id")

            if start < 0 or end <= start:
                time_monotonic = False
            if not text:
                empty_texts += 1
            if voice_id and voice_id not in known_voice_ids and not str(voice_id).startswith("builtin:"):
                unknown_voices += 1
            if start < prev_end - 0.05 and idx > 0:
                overlaps += 1
            prev_end = max(prev_end, end)

        if not time_monotonic:
            errors += 1
            checks.append({
                "name": "Timing Monotonicity",
                "status": "fail",
                "message": "One or more segments have invalid start/end times (start >= end or negative)",
            })
        else:
            checks.append({
                "name": "Timing Monotonicity",
                "status": "pass",
                "message": f"All {len(segments)} segments have valid positive monotonic durations",
            })

        if empty_texts > 0:
            warnings += 1
            checks.append({
                "name": "Text Completeness",
                "status": "warn",
                "message": f"{empty_texts} segment(s) have empty text",
            })
        else:
            checks.append({
                "name": "Text Completeness",
                "status": "pass",
                "message": f"All {len(segments)} segments contain valid text",
            })

        if unknown_voices > 0:
            warnings += 1
            checks.append({
                "name": "Voice Binding",
                "status": "warn",
                "message": f"{unknown_voices} segment(s) reference uninstalled voice profiles",
            })
        else:
            checks.append({
                "name": "Voice Binding",
                "status": "pass",
                "message": "Voice bindings are valid",
            })

        if overlaps > 0:
            checks.append({
                "name": "Timeline Overlaps",
                "status": "warn",
                "message": f"Detected {overlaps} overlapping segments (voices will crossfade or overlap)",
            })

    ready = (errors == 0)
    return {
        "ready": ready,
        "project_id": project_id,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


# ── Delivery Package ──────────────────────────────────────────────────

@router.post("/projects/{project_id}/delivery-package")
async def create_delivery_package(project_id: str, req: DeliveryPackageRequest):
    """Package project assets into a clean, standalone delivery archive with checksums."""
    with db_conn() as conn:
        proj_row = conn.execute("SELECT * FROM studio_projects WHERE id=?", (project_id,)).fetchone()
        if not proj_row:
            raise HTTPException(status_code=404, detail="Project not found")
        proj = dict(proj_row)

    packages_dir = os.path.join(OUTPUTS_DIR, "packages")
    os.makedirs(packages_dir, exist_ok=True)

    proj_name = proj["name"].strip() or "project"
    safe_name = "".join(c for c in proj_name if c.isalnum() or c in ("-", "_")).strip() or "project"
    timestamp = int(time.time())
    zip_filename = f"{safe_name}_delivery_{timestamp}.zip"
    zip_path = os.path.join(packages_dir, zip_filename)

    state = {}
    if proj.get("state_json"):
        try:
            state = json.loads(proj["state_json"])
        except Exception:
            state = {}

    segments = []
    if isinstance(state, dict):
        if "segments" in state and isinstance(state["segments"], list):
            segments = state["segments"]
        elif "tracks" in state and isinstance(state["tracks"], list):
            for t in state["tracks"]:
                if isinstance(t, dict) and "segments" in t and isinstance(t["segments"], list):
                    segments.extend(t["segments"])

    staging_dir = tempfile.mkdtemp(prefix="vs_delivery_")
    manifest_hashes = {}
    try:
        # 1. Master Audio
        if req.include_audio and proj.get("audio_path"):
            src_audio = proj["audio_path"]
            candidate_paths = [src_audio]
            if not os.path.isabs(src_audio):
                candidate_paths.append(os.path.join(OUTPUTS_DIR, src_audio))
                candidate_paths.append(os.path.join(DATA_DIR, src_audio))
            resolved = next((p for p in candidate_paths if os.path.isfile(p)), None)
            if resolved:
                ext = os.path.splitext(resolved)[1] or ".wav"
                dest_audio_name = f"master_audio{ext}"
                dest_audio_path = os.path.join(staging_dir, dest_audio_name)
                shutil.copy2(resolved, dest_audio_path)
                with open(dest_audio_path, "rb") as f:
                    manifest_hashes[dest_audio_name] = hashlib.sha256(f.read()).hexdigest()

        # 2. Subtitles SRT
        if req.include_subtitles_srt and segments:
            srt_lines = []
            for i, seg in enumerate(segments, start=1):
                st = seg.get("start", 0.0)
                en = seg.get("end", 0.0)
                txt = seg.get("text", "")
                srt_lines.append(f"{i}\n{_format_srt_time(st)} --> {_format_srt_time(en)}\n{txt}\n")
            srt_content = "\n".join(srt_lines).encode("utf-8")
            srt_name = "subtitles.srt"
            srt_path = os.path.join(staging_dir, srt_name)
            with open(srt_path, "wb") as f:
                f.write(srt_content)
            manifest_hashes[srt_name] = hashlib.sha256(srt_content).hexdigest()

        # 3. Subtitles VTT
        if req.include_subtitles_vtt and segments:
            vtt_lines = ["WEBVTT\n"]
            for i, seg in enumerate(segments, start=1):
                st = seg.get("start", 0.0)
                en = seg.get("end", 0.0)
                txt = seg.get("text", "")
                vtt_lines.append(f"{i}\n{_format_vtt_time(st)} --> {_format_vtt_time(en)}\n{txt}\n")
            vtt_content = "\n".join(vtt_lines).encode("utf-8")
            vtt_name = "subtitles.vtt"
            vtt_path = os.path.join(staging_dir, vtt_name)
            with open(vtt_path, "wb") as f:
                f.write(vtt_content)
            manifest_hashes[vtt_name] = hashlib.sha256(vtt_content).hexdigest()

        # 4. Project Metadata JSON
        if req.include_metadata:
            meta = {
                "project_id": project_id,
                "project_name": proj["name"],
                "exported_at": timestamp,
                "duration_seconds": proj.get("duration"),
                "segments_count": len(segments),
                "app_version": APP_VERSION,
                "edition": "EkkoWaves Studio Edition",
            }
            meta_content = json.dumps(meta, indent=2).encode("utf-8")
            meta_name = "metadata.json"
            meta_path = os.path.join(staging_dir, meta_name)
            with open(meta_path, "wb") as f:
                f.write(meta_content)
            manifest_hashes[meta_name] = hashlib.sha256(meta_content).hexdigest()

        # 5. Manifest JSON
        manifest_payload = {
            "package": zip_filename,
            "created_at": timestamp,
            "files": manifest_hashes,
        }
        manifest_content = json.dumps(manifest_payload, indent=2).encode("utf-8")
        manifest_name = "manifest.json"
        manifest_path = os.path.join(staging_dir, manifest_name)
        with open(manifest_path, "wb") as f:
            f.write(manifest_content)

        # 6. Build ZIP
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname in os.listdir(staging_dir):
                fpath = os.path.join(staging_dir, fname)
                if os.path.isfile(fpath):
                    zf.write(fpath, arcname=fname)
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    export_id = str(uuid.uuid4())[:8]
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO export_history (id, filename, destination_path, mode, created_at) VALUES (?, ?, ?, ?, ?)",
            (export_id, zip_filename, zip_path, "delivery_package", timestamp),
        )
    event_bus.emit("export_history", {"action": "exported", "id": export_id})

    return {
        "success": True,
        "package_id": export_id,
        "filename": zip_filename,
        "path": zip_path,
        "download_url": f"/audio/packages/{zip_filename}",
        "size_bytes": os.path.getsize(zip_path),
        "manifest": manifest_payload,
    }

