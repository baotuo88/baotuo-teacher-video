"""Projects: list, create, read, update, delete, export / import; materials and the user's pictures and music."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import auth, config, engine, examples, film, materials, store, styles, thumbs, vector_assets, voice, zh
from .jobs import manager

router = APIRouter(prefix="/api/projects")

EDITABLE = {"title", "topic", "audience", "notes", "duration", "style", "lang", "kind", "repo", "voice", "cover"}


def _card(p: dict) -> dict:
    d = config.PROJECTS_DIR / p["id"]
    tv = p.get("thumbs") or {}
    first = p.get("cover") if p.get("cover") in tv else (sorted(tv)[0] if tv else "")
    thumb = f"out/thumbs/{first}.jpg?v={tv[first]}" if first else ""
    films = [f for f in film.outputs(d) if f["name"].endswith(".mp4")] if d.exists() else []
    job = manager.current(p["id"])
    return {"id": p["id"], "title": p["title"], "style": p["style"], "style_name": styles.name(p["style"]),
            "duration": p["duration"], "updated": p["updated"], "created": p["created"], "thumb": thumb,
            "pages": len(p.get("pages") or {}), "film": films[0]["name"] if films else "",
            "storyboard_status": p.get("storyboard_status"), "job": job.summary() if job else None}


@router.get("")
def list_projects() -> list[dict]:
    return [_card(p) for p in store.list_projects()]


@router.post("")
async def create(payload: dict = Body(...)) -> dict:
    if payload.get("example"):
        p = examples.create_from(str(payload["example"]))
        d = store.pdir(p["id"])
        await film.apply_meta(d, p["id"])
        thumbs.kick_film(d, p["id"])
        return p
    style = payload.get("style") or "whiteboard"
    if not styles.exists(style):
        raise HTTPException(400, f"没有这个风格：{style}")
    fields = {k: payload[k] for k in EDITABLE if k in payload}
    fields["duration"] = max(20, min(600, int(payload.get("duration") or 90)))
    p = store.create(fields)
    d = store.pdir(p["id"])
    # material that came with the request
    if (payload.get("text") or "").strip():
        materials.save_text(d / "materials", payload.get("text_title") or "素材", payload["text"])
    url = (payload.get("url") or "").strip()
    if url:
        try:
            title, text = await materials.fetch_url(url)
            materials.save_text(d / "materials", title, text)
        except Exception as e:  # noqa: BLE001 - the project stays; the user can add the material again
            store.update(p["id"], {"notes": (p.get("notes") or "") + f"\n（素材网址没能读取：{e}）"})
    return store.get(p["id"])


IMPORT_MAX_FILES = 5000


def _zip_layout(z: zipfile.ZipFile) -> tuple[str, list[zipfile.ZipInfo]]:
    """The episode's folder inside the zip and the files to unpack from it, within the size limits."""
    names = z.namelist()
    root = ""
    if "script.js" not in names:
        tops = {n.split("/", 1)[0] for n in names if "/" in n}
        root = next((t + "/" for t in tops if f"{t}/script.js" in names), "")
        if not root:
            raise HTTPException(400, "zip 里没有 script.js")
    files = []
    for info in z.infolist():
        rel = info.filename[len(root):] if info.filename.startswith(root) else ""
        # engine links, render output and this app's state are the server's own; index.html is written at create
        if not rel or info.is_dir() or rel.startswith((".studio/", "engine", "out/")) or rel in ("index.html", ".gitignore"):
            continue
        if ".." in Path(rel).parts or rel.startswith("/") or "\\" in rel or "\x00" in rel:
            continue
        files.append(info)
    if len(files) > IMPORT_MAX_FILES:
        raise HTTPException(400, f"zip 里文件太多（超过 {IMPORT_MAX_FILES} 个）")
    # what it unpacks to, not what it weighs: a small zip can expand to fill the disk
    if sum(i.file_size for i in files) > config.MAX_UPLOAD_MB * 2 * 1024 * 1024:
        raise HTTPException(400, f"zip 解压后太大（超过 {config.MAX_UPLOAD_MB * 2}MB）")
    return root, files


def _unpack(z: zipfile.ZipFile, root: str, files: list[zipfile.ZipInfo], d: Path) -> None:
    for info in files:
        target = d / info.filename[len(root):]
        target.parent.mkdir(parents=True, exist_ok=True)
        with z.open(info) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)


async def _adopt_episode(d: Path, pid: str) -> None:
    """An imported script.js and voice.js are someone else's JavaScript: read them as data (confined) and write them
    again as this app writes them, so from here on only data is ever run on the server side."""
    try:
        data = await engine.read_script(d)
    except engine.ToolError as e:
        raise HTTPException(400, f"zip 里的 script.js 读不出来：{str(e)[:300]}")
    pages = data.get("PAGES")
    if not isinstance(data.get("META"), dict) or not isinstance(pages, list) \
            or not all(isinstance(pg, dict) and isinstance(pg.get("id"), str) for pg in pages):
        raise HTTPException(400, "zip 里的 script.js 格式不对（META / PAGES）")
    if (d / "voice.js").exists():
        v = voice.read_voice_js(d)
        if v is None:
            (d / "voice.js").unlink()
        else:
            voice.write_voice_js(d, v)
    try:
        names = store.get(pid).get("vector_assets") or []
        vector_assets.prepare(d, names)
        for name in names:
            f = d / "assets" / name
            f.write_text(vector_assets.sanitize(f.read_bytes()), "utf-8")
    except (ValueError, TypeError) as e:
        raise HTTPException(400, f"SVG 素材无效：{e}")
    await film.apply_meta(d, pid)


@router.post("/import")
async def import_zip(file: UploadFile = File(...)) -> dict:
    if file.size is not None and file.size > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"文件太大（超过 {config.MAX_UPLOAD_MB}MB）")
    try:
        z = zipfile.ZipFile(file.file)
    except zipfile.BadZipFile:
        raise HTTPException(400, "不是 zip 文件")
    root, files = _zip_layout(z)
    pj = {}
    if f"{root}.studio/project.json" in z.namelist():
        try:
            pj = json.loads(z.read(f"{root}.studio/project.json"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            pj = {}
    if not isinstance(pj, dict):
        pj = {}
    fields = {k: pj[k] for k in store.DEFAULT_PROJECT if k in pj and k not in ("id", "jobs", "created", "updated")}
    if not styles.exists(str(fields.get("style") or "")):
        fields["style"] = "whiteboard"
    p = store.create(fields)
    d = store.pdir(p["id"])
    try:
        await asyncio.to_thread(_unpack, z, root, files, d)
        store.update(p["id"], lambda x: x.update({"jobs": [], "id": p["id"]}))
        await _adopt_episode(d, p["id"])
    except BaseException:
        store.delete(p["id"])
        raise
    return store.get(p["id"])


@router.get("/{pid}")
async def get_project(pid: str) -> dict:
    d = store.pdir(pid)
    store.link_engine(d)
    p = store.get(pid)
    try:
        data = await engine.read_script(d)
    except engine.ToolError:
        data = {"META": {}, "PAGES": []}
    job = manager.current(pid)
    return {
        **p,
        # the checkers write English for the model; the interface shows `zh`
        "storyboard_issues": zh.add(p.get("storyboard_issues"), "storyboard"),
        "pages": {k: {**v, "issues": zh.add(v.get("issues"), "page")} for k, v in (p.get("pages") or {}).items()},
        "film_check": {**p["film_check"], "issues": zh.add(p["film_check"].get("issues"), "page")} if p.get("film_check") else None,
        "style_name": styles.name(p["style"]),
        "webgl": styles.is_webgl(p["style"]),
        "overview": await film.overview(d, p),
        "storyboard": film.read_storyboard(d),
        "script": data,
        "materials": materials.listing(d),
        "assets_files": sorted(f.name for f in (d / "assets").glob("*") if f.is_file()) if (d / "assets").exists() else [],
        "outputs": film.outputs(d),
        "job": job.summary() if job else None,
        "tts": film.tts_cfg(p) | {"openai_api_key": ""},
        "preview": f"/preview/{pid}/{auth.preview_token(pid)}/index.html",
    }


@router.patch("/{pid}")
async def patch(pid: str, payload: dict = Body(...)) -> dict:
    with manager.edit(pid):
        d = store.pdir(pid)
        fields = {k: v for k, v in payload.items() if k in EDITABLE}
        if "style" in fields and not styles.exists(fields["style"]):
            raise HTTPException(400, "没有这个风格")
        if "duration" in fields:
            fields["duration"] = max(20, min(600, int(fields["duration"] or 90)))
        if "voice" in fields:
            fields["voice"] = {k: v for k, v in (fields["voice"] or {}).items()
                               if k in ("provider", "voice", "speed", "openai_model", "openai_voice")}
        store.update(pid, fields)
        if (d / "script.js").exists() and ({"style", "lang", "title", "voice"} & fields.keys()):
            await film.apply_meta(d, pid, title=fields.get("title"))
        if "cover" in fields:
            cover = d / "cover.json"
            if fields["cover"]:
                cover.write_text(json.dumps({"page": fields["cover"]}), "utf-8")
            else:
                cover.unlink(missing_ok=True)
        return store.get(pid)


@router.delete("/{pid}")
def delete(pid: str) -> dict:
    if manager.current(pid) or pid in manager.edits:
        raise HTTPException(409, "项目正在制作、保存或恢复版本，请等待结束后再删除")
    store.delete(pid)
    return {"ok": True}


@router.get("/{pid}/export")
def export(pid: str) -> FileResponse:
    d = store.pdir(pid)
    p = store.get(pid)
    tmp = Path(tempfile.mkstemp(suffix=".zip")[1])
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in d.rglob("*"):
            rel = f.relative_to(d)
            top = rel.parts[0]
            if top in ("engine", "engine_modules") or (top == "out" and len(rel.parts) > 1 and rel.parts[1] in ("chunks", "subs", "sound", "snap")):
                continue
            if top == ".studio" and rel.as_posix() != ".studio/project.json":
                continue
            if f.is_file() and not f.is_symlink():
                z.write(f, rel.as_posix())
    name = film.file_name(p["title"]) + ".zip"
    return FileResponse(tmp, filename=name, media_type="application/zip", background=BackgroundTask(tmp.unlink))


# ── materials ──

@router.post("/{pid}/materials/text")
def add_text(pid: str, payload: dict = Body(...)) -> dict:
    d = store.pdir(pid)
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "内容是空的")
    f = materials.save_text(d / "materials", payload.get("title") or "素材", text)
    return {"name": f.name}


@router.post("/{pid}/materials/url")
async def add_url(pid: str, payload: dict = Body(...)) -> dict:
    d = store.pdir(pid)
    try:
        title, text = await materials.fetch_url(str(payload.get("url") or ""))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"读取失败：{e}")
    f = materials.save_text(d / "materials", title, text)
    return {"name": f.name, "chars": len(text)}


@router.post("/{pid}/materials/file")
async def add_file(pid: str, file: UploadFile = File(...)) -> dict:
    d = store.pdir(pid)
    data = await store.read_upload(file, 50)
    name = file.filename or "file"
    if Path(name).suffix.lower() in materials.IMAGE_EXT | {".svg"}:
        return await _save_asset(d, pid, name, data, "")
    try:
        text = materials.file_text(name, data)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    if not text.strip():
        raise HTTPException(400, "没有读出文字（扫描版 PDF？）")
    f = materials.save_text(d / "materials", Path(name).stem, text)
    return {"name": f.name, "chars": len(text)}


@router.put("/{pid}/materials/{name}")
def edit_material(pid: str, name: str, payload: dict = Body(...)) -> dict:
    d = store.pdir(pid)
    f = store.safe_path(d / "materials", name)
    f.write_text(str(payload.get("text") or ""), "utf-8")
    return {"ok": True}


@router.get("/{pid}/materials/{name}")
def read_material(pid: str, name: str) -> dict:
    d = store.pdir(pid)
    return {"name": name, "text": store.safe_path(d / "materials", name).read_text("utf-8", "replace")}


@router.delete("/{pid}/materials/{name}")
def del_material(pid: str, name: str) -> dict:
    d = store.pdir(pid)
    store.safe_path(d / "materials", name).unlink()
    return {"ok": True}


# ── the user's pictures and background music ──

def _asset_name(name: str) -> str:
    stem = re.sub(r"[^\w-]+", "-", Path(name).stem).strip("-")[:40] or "image"
    return stem + Path(name).suffix.lower()


async def _save_asset(d: Path, pid: str, name: str, data: bytes, desc: str) -> dict:
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(400, "图片太大（> 30MB）")
    ext = Path(name).suffix.lower()
    if ext not in materials.IMAGE_EXT | {".svg"}:
        raise HTTPException(400, "只支持 png / jpg / webp / gif / svg")
    if ext == ".svg":
        if manager.current(pid):
            raise HTTPException(409, "项目有任务在跑，请等待结束后再添加 SVG")
        if len(store.get(pid).get("vector_assets") or []) >= 50:
            raise HTTPException(400, "每个项目最多 50 个 SVG 素材")
        try:
            data = vector_assets.sanitize(data).encode("utf-8")
        except ValueError as e:
            raise HTTPException(400, str(e))
    (d / "assets").mkdir(exist_ok=True)
    f = materials.unique(d / "assets", _asset_name(name))
    f.write_bytes(data)
    store.update(pid, lambda x: x.setdefault("assets", {}).__setitem__(f.name, desc))
    if ext == ".svg":
        store.update(pid, lambda x: x.setdefault("vector_assets", []).append(f.name))
        if (d / "script.js").exists():
            await film.apply_meta(d, pid)
        else:
            vector_assets.prepare(d, store.get(pid)["vector_assets"])
    return {"name": f.name, "asset": True}


@router.post("/{pid}/assets")
async def add_asset(pid: str, file: UploadFile = File(...), desc: str = Form("")) -> dict:
    d = store.pdir(pid)
    return await _save_asset(d, pid, file.filename or "image.png", await store.read_upload(file, 30, "图片"),
                             desc.strip()[:300])


@router.patch("/{pid}/assets/{name}")
def describe_asset(pid: str, name: str, payload: dict = Body(...)) -> dict:
    store.safe_path(store.pdir(pid) / "assets", name)
    store.update(pid, lambda x: x.setdefault("assets", {}).__setitem__(name, str(payload.get("desc") or "")[:300]))
    return {"ok": True}


@router.delete("/{pid}/assets/{name}")
async def del_asset(pid: str, name: str) -> dict:
    d = store.pdir(pid)
    vectors = store.get(pid).get("vector_assets") or []
    if name in vectors:
        if manager.current(pid):
            raise HTTPException(409, "项目有任务在跑，请等待结束后再删除 SVG")
        if any(name in f.read_text("utf-8") for f in (d / "pages").glob("*.js")):
            raise HTTPException(400, "页面仍引用此 SVG，请先修改或移除对应页面中的素材引用")
        store.update(pid, {"vector_assets": [n for n in vectors if n != name]})
    store.safe_path(d / "assets", name).unlink()
    if name in vectors and (d / "script.js").exists():
        await film.apply_meta(d, pid)
    store.update(pid, lambda x: x.setdefault("assets", {}).pop(name, None))
    return {"ok": True}


@router.post("/{pid}/bgm")
async def set_bgm(pid: str, file: UploadFile = File(...), vol: float = Form(-20)) -> dict:
    d = store.pdir(pid)
    (d / "assets").mkdir(exist_ok=True)
    src = d / ".studio" / "uploads" / ("bgm" + Path(file.filename or "a.mp3").suffix.lower())
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(await store.read_upload(file, 200, "音乐文件"))
    dst = d / "assets" / "bgm.m4a"
    code, out, err = await engine.run([config.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn",
                                       "-ac", "2", "-ar", "48000", "-c:a", "aac", "-b:a", "160k", str(dst)], d, 300)
    src.unlink(missing_ok=True)
    if code:
        raise HTTPException(400, f"音乐文件读不了：{err[-300:]}")
    store.update(pid, {"bgm": {"file": "bgm.m4a", "vol": max(-40.0, min(0.0, float(vol))), "name": file.filename}})
    await film.apply_meta(d, pid)
    return {"ok": True}


@router.patch("/{pid}/bgm")
async def bgm_volume(pid: str, payload: dict = Body(...)) -> dict:
    d = store.pdir(pid)
    p = store.get(pid)
    if not p.get("bgm"):
        raise HTTPException(400, "还没有背景音乐")
    b = dict(p["bgm"])
    b["vol"] = max(-40.0, min(0.0, float(payload.get("vol", b.get("vol", -20)))))
    store.update(pid, {"bgm": b})
    await film.apply_meta(d, pid)
    return {"ok": True}


@router.delete("/{pid}/bgm")
async def del_bgm(pid: str) -> dict:
    d = store.pdir(pid)
    (d / "assets" / "bgm.m4a").unlink(missing_ok=True)
    store.update(pid, {"bgm": None})
    await film.apply_meta(d, pid)
    return {"ok": True}
