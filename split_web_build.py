#!/usr/bin/env python3
"""Compress, deduplicate, and package ULTRAKILL WebGL builds for web, dual-file .ukpak, or single-file HTML."""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import hashlib
import json
import lzma
import os
import pathlib
import shutil
import struct
import tempfile
import zlib

# 24.5 MiB stays 512 KiB safely below Cloudflare Pages' 25 MiB (26,214,400 byte) per-file cap
# while minimizing total HTTP chunk requests.
DEFAULT_CHUNK_BYTES = int(24.5 * 1024 * 1024)
CFP_HARD_LIMIT_BYTES = 25 * 1024 * 1024
REPO_ROOT = pathlib.Path(__file__).resolve().parent
WEB_BUILD_DIR = REPO_ROOT / "web-build"
DIST_OFFLINE_DIR = REPO_ROOT / "dist-offline"
LAUNCHER_TEMPLATE = REPO_ROOT / "offline_templates" / "launcher_shell.html"
IO_BUF_BYTES = 4 * 1024 * 1024
SINGLE_SLICE_RAW = 2 * 1024 * 1024

ALL_CHAPTERS = ["prelude", "act1", "act2", "act3", "secrets"]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(IO_BUF_BYTES)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def find_single(build_dir: pathlib.Path, chapter: str, ext: str) -> pathlib.Path | None:
    preferred = build_dir / f"{chapter}{ext}"
    if preferred.exists():
        return preferred
    matches = [p for p in build_dir.glob(f"*{ext}") if ".part" not in p.name]
    return matches[0] if matches else None


class ChunkedWriter:
    """Streams compressed bytes into fixed-max-size part files."""

    def __init__(self, out_dir: pathlib.Path, base_name: str, chunk_bytes: int, single_name_if_fits: bool = False):
        self.out_dir = out_dir
        self.base_name = base_name
        self.chunk_bytes = chunk_bytes
        self.single_name_if_fits = single_name_if_fits
        self.parts: list[pathlib.Path] = []
        self.total_written = 0
        self._fp = None
        self._cur_size = 0

    def _open_next(self) -> None:
        if self._fp is not None:
            self._fp.close()
        idx = len(self.parts)
        part_path = self.out_dir / f"{self.base_name}.part{idx}"
        self._fp = part_path.open("wb")
        self.parts.append(part_path)
        self._cur_size = 0

    def write(self, data: bytes) -> None:
        mv = memoryview(data)
        offset = 0
        while offset < len(mv):
            if self._fp is None or self._cur_size >= self.chunk_bytes:
                self._open_next()
            avail = self.chunk_bytes - self._cur_size
            take = min(avail, len(mv) - offset)
            self._fp.write(mv[offset : offset + take])
            self._cur_size += take
            self.total_written += take
            offset += take

    def close(self) -> list[str]:
        if self._fp is not None:
            self._fp.close()
            self._fp = None
        if self.single_name_if_fits and len(self.parts) == 1:
            single_path = self.out_dir / self.base_name
            if single_path.exists():
                single_path.unlink()
            self.parts[0].rename(single_path)
            self.parts = [single_path]
        return [p.name for p in self.parts]


def compress_file_to_chunks(src: pathlib.Path, out_dir: pathlib.Path, out_base: str, chunk_bytes: int, level: int) -> dict:
    for old_part in out_dir.glob(src.name + ".part*"):
        old_part.unlink()
    for old_part in out_dir.glob(out_base + ".part*"):
        old_part.unlink()

    raw_size = src.stat().st_size
    sha = hashlib.sha256()
    comp = zlib.compressobj(level=level, wbits=31)
    writer = ChunkedWriter(out_dir, out_base, chunk_bytes)

    with src.open("rb") as f:
        while True:
            buf = f.read(IO_BUF_BYTES)
            if not buf:
                break
            sha.update(buf)
            z = comp.compress(buf)
            if z:
                writer.write(z)

    tail = comp.flush(zlib.Z_FINISH)
    if tail:
        writer.write(tail)

    part_names = writer.close()
    return {
        "file": src.name,
        "size": raw_size,
        "compressedSize": writer.total_written,
        "hash": sha.hexdigest()[:24],
        "compression": "gzip",
        "parts": part_names,
    }


def build_shared_runtime_pack(
    assets_dir: pathlib.Path,
    framework_path: pathlib.Path,
    wasm_path: pathlib.Path,
    chunk_bytes: int,
    level: int,
    force: bool,
) -> dict:
    h = hashlib.sha256()
    fw_bytes = framework_path.read_bytes()
    h.update(fw_bytes)
    with wasm_path.open("rb") as wf:
        while True:
            buf = wf.read(IO_BUF_BYTES)
            if not buf:
                break
            h.update(buf)
    runtime_hash = h.hexdigest()[:16]

    out_base = f"runtime-{runtime_hash}.pak.gz"
    meta_path = assets_dir / f"runtime-{runtime_hash}.json"
    entries = [
        {"kind": "framework", "name": "framework.js", "size": len(fw_bytes), "mime": "application/javascript"},
        {"kind": "wasm", "name": "runtime.wasm", "size": wasm_path.stat().st_size, "mime": "application/wasm"},
    ]
    raw_total = len(fw_bytes) + wasm_path.stat().st_size

    if not force and meta_path.exists():
        try:
            cached = json.loads(meta_path.read_text(encoding="utf-8"))
            part_rels = cached.get("parts", [])
            if (
                cached.get("hash") == runtime_hash
                and cached.get("rawSize") == raw_total
                and part_rels
                and all((assets_dir / pathlib.Path(r).name).exists() for r in part_rels)
            ):
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    for old in assets_dir.glob(out_base + "*"):
        old.unlink()

    comp = zlib.compressobj(level=level, wbits=31)
    writer = ChunkedWriter(assets_dir, out_base, chunk_bytes, single_name_if_fits=True)
    z = comp.compress(fw_bytes)
    if z:
        writer.write(z)
    with wasm_path.open("rb") as wf:
        while True:
            buf = wf.read(IO_BUF_BYTES)
            if not buf:
                break
            z = comp.compress(buf)
            if z:
                writer.write(z)
    tail = comp.flush(zlib.Z_FINISH)
    if tail:
        writer.write(tail)

    part_names = writer.close()
    descriptor = {
        "hash": runtime_hash,
        "rawSize": raw_total,
        "compressedSize": writer.total_written,
        "compression": "gzip",
        "parts": [f"../assets/{name}" for name in part_names],
        "entries": entries,
    }
    meta_path.write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
    return descriptor


def deduplicate_streaming_assets(root: pathlib.Path, assets_dir: pathlib.Path, chapter_dirs: list[pathlib.Path]) -> str | None:
    splash_sources = [ch / "StreamingAssets" / "splashscreen.webm" for ch in chapter_dirs if (ch / "StreamingAssets" / "splashscreen.webm").exists()]
    shared_splash = assets_dir / "splashscreen.webm"
    if splash_sources:
        hashes = {sha256_file(p) for p in splash_sources}
        if len(hashes) == 1:
            if not shared_splash.exists() or sha256_file(shared_splash) != next(iter(hashes)):
                shutil.copy2(splash_sources[0], shared_splash)
            return "../assets"
    elif shared_splash.exists():
        return "../assets"
    return None


def data_manifest_is_current(build_dir: pathlib.Path, data_path: pathlib.Path, chunk_bytes: int) -> dict | None:
    manifest_path = build_dir / "chunks.json"
    if not manifest_path.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if manifest.get("format") != "ukpack-v1" or manifest.get("chunkBytes") != chunk_bytes:
        return None
    data_info = manifest.get("data")
    if not data_info or data_info.get("compression") != "gzip":
        return None
    if data_info.get("size") != data_path.stat().st_size:
        return None
    if data_info.get("hash") != sha256_file(data_path)[:24]:
        return None
    parts = data_info.get("parts") or []
    if not parts or not all((build_dir / p).exists() for p in parts):
        return None
    return data_info


def process_chapter_data(ch_dir: pathlib.Path, chunk_bytes: int, level: int, force: bool) -> tuple[str, dict | None]:
    build_dir = ch_dir / "Build"
    data_path = find_single(build_dir, ch_dir.name, ".data")
    if not data_path:
        return ch_dir.name, None

    if not force:
        existing = data_manifest_is_current(build_dir, data_path, chunk_bytes)
        if existing is not None:
            return ch_dir.name, existing

    out_base = f"{data_path.name}.gz"
    info = compress_file_to_chunks(data_path, build_dir, out_base, chunk_bytes, level)
    return ch_dir.name, info


def clean_unneeded_chapter_files(chapter_dirs: list[pathlib.Path], streaming_assets_url: str | None) -> None:
    for ch_dir in chapter_dirs:
        build_dir = ch_dir / "Build"
        if not build_dir.is_dir():
            continue
        for ext in (".data", ".wasm", ".framework.js"):
            p = find_single(build_dir, ch_dir.name, ext)
            if p and p.exists():
                p.unlink()
        if streaming_assets_url:
            sa_dir = ch_dir / "StreamingAssets"
            if sa_dir.is_dir():
                shutil.rmtree(sa_dir)


def build_launcher_html(web_root: pathlib.Path = WEB_BUILD_DIR, out_path: pathlib.Path | None = None) -> pathlib.Path:
    """Compile offline_templates/launcher_shell.html into self-contained launcher.html (<150 KiB)."""
    if not LAUNCHER_TEMPLATE.is_file():
        raise FileNotFoundError(f"Missing launcher template: {LAUNCHER_TEMPLATE}")
    assets_dir = web_root / "assets"
    replacements = {
        "<!--INLINE_CHAPTERS-->": assets_dir / "chapters.js",
        "<!--INLINE_FFLATE-->": assets_dir / "fflate.min.js",
        "<!--INLINE_LZMA-->": assets_dir / "lzma_worker.min.js",
    }
    html = LAUNCHER_TEMPLATE.read_text(encoding="utf-8")
    for marker, src_path in replacements.items():
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing inline script asset for launcher: {src_path}")
        js_text = src_path.read_text(encoding="utf-8")
        if "</script" in js_text.lower():
            raise ValueError(f"Asset {src_path} contains unsafe '</script' tag that cannot be inlined raw.")
        html = html.replace(marker, js_text.strip(), 1)

    target = out_path or (web_root / "launcher.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8", newline="\n")
    return target


def _describe_pak_level(level: int) -> tuple[str, str]:
    if level <= 0:
        return "store", "LEVEL 0 — NO COMPRESSION (STORE)"
    if level <= 3:
        return "deflate", f"LEVEL {level} — FAST DEFLATE"
    if level <= 6:
        return "deflate", f"LEVEL {level} — BALANCED DEFLATE"
    if level <= 9:
        return "deflate", f"LEVEL {level} — HIGH DEFLATE"
    return "lzma", "LEVEL 10 — SUPER DUPER COMPRESSED (LZMA)"


def _iter_gzip_parts_raw(part_paths: list[pathlib.Path]):
    dec = zlib.decompressobj(wbits=31)
    for p in part_paths:
        with p.open("rb") as f:
            while True:
                buf = f.read(IO_BUF_BYTES)
                if not buf:
                    break
                out = dec.decompress(buf)
                if out:
                    yield out
    tail = dec.flush()
    if tail:
        yield tail


def _iter_bytes_blocks(byte_iter, block_size: int):
    buf = bytearray()
    for chunk in byte_iter:
        buf.extend(chunk)
        while len(buf) >= block_size:
            yield bytes(buf[:block_size])
            del buf[:block_size]
    if buf:
        yield bytes(buf)


def _iter_file_chunks(path: pathlib.Path, chunk_size: int = IO_BUF_BYTES):
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            yield buf


def _resolve_chapter_sources(web_root: pathlib.Path, ch_name: str, custom_build_dir: pathlib.Path | None = None) -> dict:
    """Resolve raw or chunked gzip sources for runtime and data of a chapter."""
    assets_dir = web_root / "assets"
    ch_dir = custom_build_dir.parent if custom_build_dir is not None else (web_root / ch_name)
    build_dir = custom_build_dir if custom_build_dir is not None else (ch_dir / "Build")
    if not build_dir.is_dir():
        raise FileNotFoundError(f"Missing Build directory for '{ch_name}': {build_dir}")

    man_path = build_dir / "chunks.json"
    manifest = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {}

    fw_path = find_single(build_dir, ch_name, ".framework.js")
    wasm_path = find_single(build_dir, ch_name, ".wasm")
    data_path = find_single(build_dir, ch_name, ".data")
    loader_path = find_single(build_dir, ch_name, ".loader.js")

    if fw_path and wasm_path:
        h = hashlib.sha256()
        fw_bytes = fw_path.read_bytes()
        h.update(fw_bytes)
        with wasm_path.open("rb") as wf:
            for chunk in iter(lambda: wf.read(IO_BUF_BYTES), b""):
                h.update(chunk)
        rt_hash = h.hexdigest()[:16]
        rt_entries = [
            {"kind": "framework", "name": "framework.js", "size": len(fw_bytes), "mime": "application/javascript"},
            {"kind": "wasm", "name": "runtime.wasm", "size": wasm_path.stat().st_size, "mime": "application/wasm"},
        ]
        rt_raw_size = len(fw_bytes) + wasm_path.stat().st_size

        def iter_rt_raw():
            yield fw_bytes
            yield from _iter_file_chunks(wasm_path)

        rt_gz_parts = None
    elif manifest.get("runtime"):
        rt = manifest["runtime"]
        rt_hash = rt["hash"]
        rt_entries = rt["entries"]
        rt_raw_size = rt["rawSize"]
        rt_gz_parts = [assets_dir / pathlib.Path(rel).name for rel in rt["parts"]]

        def iter_rt_raw():
            return _iter_gzip_parts_raw(rt_gz_parts)
    else:
        raise FileNotFoundError(f"Neither raw .framework.js/.wasm nor chunks.json runtime found in {build_dir}")

    if data_path:
        data_name = data_path.name
        data_raw_size = data_path.stat().st_size

        def iter_data_raw():
            return _iter_file_chunks(data_path)

        data_gz_parts = None
    elif manifest.get("data"):
        di = manifest["data"]
        data_name = di["file"]
        data_raw_size = di["size"]
        data_gz_parts = [build_dir / p for p in di["parts"]]

        def iter_data_raw():
            return _iter_gzip_parts_raw(data_gz_parts)
    else:
        raise FileNotFoundError(f"Neither raw .data nor chunks.json data found in {build_dir}")

    return {
        "chapter": ch_name,
        "build_dir": build_dir,
        "loader_path": loader_path,
        "rt_hash": rt_hash,
        "rt_entries": rt_entries,
        "rt_raw_size": rt_raw_size,
        "iter_rt_raw": iter_rt_raw,
        "rt_gz_parts": rt_gz_parts,
        "data_name": data_name,
        "data_raw_size": data_raw_size,
        "iter_data_raw": iter_data_raw,
        "data_gz_parts": data_gz_parts,
    }


def _compress_block(raw_block: bytes, codec: str, level: int) -> bytes:
    if codec == "store":
        return raw_block
    if codec == "deflate":
        return zlib.compress(raw_block, level=min(9, max(1, level)))
    if codec == "gzip":
        return zlib.compress(raw_block, level=min(9, max(1, level)), wbits=31)
    if codec == "lzma":
        return lzma.compress(raw_block, format=lzma.FORMAT_ALONE, preset=6)
    raise ValueError(f"Unsupported codec: {codec}")


def _write_blocks_parallel(payload_fp, raw_block_iter, codec: str, level: int, raw_total: int, pool: concurrent.futures.ThreadPoolExecutor | None) -> dict:
    """Compress blocks in parallel (bounded window) and append to payload_fp, returning relative offsets."""
    blocks: list[dict] = []
    if codec == "store":
        start_off = payload_fp.tell()
        written = 0
        for blk in raw_block_iter:
            payload_fp.write(blk)
            written += len(blk)
        blocks.append({"offset": start_off, "compSize": written, "rawSize": raw_total, "codec": "store"})
        return {"rawSize": raw_total, "blocks": blocks}

    if pool is None:
        for blk in raw_block_iter:
            comp = _compress_block(blk, codec, level)
            off = payload_fp.tell()
            payload_fp.write(comp)
            blocks.append({"offset": off, "compSize": len(comp), "rawSize": len(blk), "codec": codec})
        return {"rawSize": raw_total, "blocks": blocks}

    # Bounded sliding window of futures preserves memory while saturating CPU cores for LZMA/Deflate
    max_inflight = min(8, (os.cpu_count() or 4))
    inflight: list[tuple[int, concurrent.futures.Future]] = []

    def drain_one():
        raw_sz, fut = inflight.pop(0)
        comp = fut.result()
        off = payload_fp.tell()
        payload_fp.write(comp)
        blocks.append({"offset": off, "compSize": len(comp), "rawSize": raw_sz, "codec": codec})

    for blk in raw_block_iter:
        inflight.append((len(blk), pool.submit(_compress_block, blk, codec, level)))
        if len(inflight) >= max_inflight:
            drain_one()
    while inflight:
        drain_one()

    return {"rawSize": raw_total, "blocks": blocks}


def build_dual_pak(
    web_root: pathlib.Path,
    chapters: list[str],
    pak_level: int,
    out_path: pathlib.Path | None = None,
    custom_build_dir: pathlib.Path | None = None,
    selected_scenes: dict[str, list[str]] | None = None,
) -> pathlib.Path:
    """Build a standalone UKPAK2 .ukpak bundle + companion ULTRAKILL-Launcher.html."""
    assets_dir = web_root / "assets"
    codec, label = _describe_pak_level(pak_level)
    block_raw = 2 * 1024 * 1024 if codec == "lzma" else 8 * 1024 * 1024

    if out_path is None:
        DIST_OFFLINE_DIR.mkdir(parents=True, exist_ok=True)
        tag = "all" if len(chapters) == len(ALL_CHAPTERS) and not custom_build_dir else ("-".join(chapters) if not custom_build_dir else "custom")
        out_path = DIST_OFFLINE_DIR / f"ultrakill-{tag}.ukpak"
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    launcher_copy = out_path.parent / "ULTRAKILL-Launcher.html"
    build_launcher_html(web_root, launcher_copy)

    sources = {}
    if custom_build_dir is not None:
        custom_src = _resolve_chapter_sources(web_root, "custom", custom_build_dir=custom_build_dir)
    else:
        custom_src = None
        for ch in chapters:
            sources[ch] = _resolve_chapter_sources(web_root, ch)

    loader_path = custom_src["loader_path"] if custom_src else next((s["loader_path"] for s in sources.values() if s["loader_path"]), None)
    if not loader_path:
        raise FileNotFoundError("Could not find Unity .loader.js for selected chapters.")
    font_path = assets_dir / "VCR_OSD_MONO.ttf"
    splash_path = assets_dir / "splashscreen.webm"

    manifest: dict = {
        "format": "ukpak-v2",
        "compression": {"level": pak_level, "codec": codec, "label": label},
        "selectedChapters": list(chapters),
        "shared": {},
        "runtimes": {},
        "chapters": {},
    }
    if selected_scenes:
        manifest["selectedScenes"] = selected_scenes

    workers = min(8, max(1, os.cpu_count() or 4))
    tmp_fp = tempfile.NamedTemporaryFile(dir=out_path.parent, prefix=".ukpak-payload-", delete=False)
    tmp_path = pathlib.Path(tmp_fp.name)
    try:
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                for key, src_p in [("loaderJs", loader_path), ("fontTtf", font_path), ("splashWebm", splash_path)]:
                    if src_p.is_file():
                        raw = src_p.read_bytes()
                        off = tmp_fp.tell()
                        tmp_fp.write(raw)
                        manifest["shared"][key] = {
                            "rawSize": len(raw),
                            "blocks": [{"offset": off, "compSize": len(raw), "rawSize": len(raw), "codec": "store"}],
                        }

                pack_items = [("custom", custom_src)] if custom_src else list(sources.items())
                for _, s in pack_items:
                    rt_hash = s["rt_hash"]
                    if rt_hash not in manifest["runtimes"]:
                        print(f"[ukpak] Packing runtime {rt_hash} ({label})...", flush=True)
                        rt_iter = s["iter_rt_raw"]() if codec == "store" else _iter_bytes_blocks(s["iter_rt_raw"](), block_raw)
                        rt_packed = _write_blocks_parallel(tmp_fp, rt_iter, codec, pak_level, s["rt_raw_size"], pool)
                        rt_packed["entries"] = s["rt_entries"]
                        manifest["runtimes"][rt_hash] = rt_packed

                if custom_src:
                    print(f"[ukpak] Packing custom scene bundle ({custom_src['data_raw_size'] / 1048576:.1f} MiB raw, {label})...", flush=True)
                    d_iter = custom_src["iter_data_raw"]() if codec == "store" else _iter_bytes_blocks(custom_src["iter_data_raw"](), block_raw)
                    d_packed = _write_blocks_parallel(tmp_fp, d_iter, codec, pak_level, custom_src["data_raw_size"], pool)
                    for ch in chapters:
                        entry = {
                            "rawSize": d_packed["rawSize"],
                            "blocks": [dict(b) for b in d_packed["blocks"]],
                            "runtimeHash": custom_src["rt_hash"],
                            "dataName": custom_src["data_name"],
                        }
                        manifest["chapters"][ch] = entry
                else:
                    for ch, s in sources.items():
                        print(f"[ukpak] Packing chapter {ch} ({s['data_raw_size'] / 1048576:.1f} MiB raw, {label})...", flush=True)
                        d_iter = s["iter_data_raw"]() if codec == "store" else _iter_bytes_blocks(s["iter_data_raw"](), block_raw)
                        d_packed = _write_blocks_parallel(tmp_fp, d_iter, codec, pak_level, s["data_raw_size"], pool)
                        d_packed["runtimeHash"] = s["rt_hash"]
                        d_packed["dataName"] = s["data_name"]
                        manifest["chapters"][ch] = d_packed
        finally:
            tmp_fp.close()

        # Two-pass fixed-size padded header so shifting offsets never invalidates headerLen
        probe_len = len(json.dumps(manifest, separators=(",", ":")).encode("utf-8"))
        slot_size = probe_len + 1024
        data_start = 12 + slot_size

        for spec in manifest["shared"].values():
            for blk in spec["blocks"]:
                blk["offset"] += data_start
        for spec in manifest["runtimes"].values():
            for blk in spec["blocks"]:
                blk["offset"] += data_start
        for spec in manifest["chapters"].values():
            for blk in spec["blocks"]:
                blk["offset"] += data_start

        header_json = json.dumps(manifest, separators=(",", ":")).encode("utf-8")
        if len(header_json) > slot_size:
            slot_size = len(header_json) + 1024
            delta = 12 + slot_size - data_start
            for grp in (manifest["shared"], manifest["runtimes"], manifest["chapters"]):
                for spec in grp.values():
                    for blk in spec["blocks"]:
                        blk["offset"] += delta
            header_json = json.dumps(manifest, separators=(",", ":")).encode("utf-8")

        padded_header = header_json + b" " * (slot_size - len(header_json))
        with out_path.open("wb") as out_fp:
            out_fp.write(b"UKPAK2\x00\x00")
            out_fp.write(struct.pack("<I", slot_size))
            out_fp.write(padded_header)
            with tmp_path.open("rb") as payload_r:
                shutil.copyfileobj(payload_r, out_fp, length=IO_BUF_BYTES)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    print(f"[ukpak] Wrote {out_path} ({out_path.stat().st_size / 1048576:.2f} MiB) + {launcher_copy}", flush=True)
    return out_path


def _write_b64_chunk_tags(out_fp, bundle_id: str, byte_iter) -> int:
    idx = 0
    acc = bytearray()
    for chunk in byte_iter:
        acc.extend(chunk)
        while len(acc) >= SINGLE_SLICE_RAW:
            b64 = base64.b64encode(memoryview(acc)[:SINGLE_SLICE_RAW]).decode("ascii")
            out_fp.write(f'<script type="text/plain" class="uk-chunk" data-bundle="{bundle_id}" data-idx="{idx}">\n{b64}\n</script>\n')
            del acc[:SINGLE_SLICE_RAW]
            idx += 1
    if acc:
        b64 = base64.b64encode(bytes(acc)).decode("ascii")
        out_fp.write(f'<script type="text/plain" class="uk-chunk" data-bundle="{bundle_id}" data-idx="{idx}">\n{b64}\n</script>\n')
        idx += 1
    return idx


def _iter_stream_compressed(raw_iter, codec: str, level: int):
    if codec == "store":
        yield from raw_iter
        return
    if codec == "gzip":
        comp = zlib.compressobj(level=min(9, max(1, level)), wbits=31)
        for chunk in raw_iter:
            z = comp.compress(chunk)
            if z:
                yield z
        tail = comp.flush(zlib.Z_FINISH)
        if tail:
            yield tail
        return
    if codec == "lzma":
        # Single LZMA_ALONE stream when user explicitly asks for pak-level 10
        comp = lzma.LZMACompressor(format=lzma.FORMAT_ALONE, preset=6)
        for chunk in raw_iter:
            z = comp.compress(chunk)
            if z:
                yield z
        tail = comp.flush()
        if tail:
            yield tail
        return
    raise ValueError(f"Unsupported single-html codec: {codec}")


def build_single_html(
    web_root: pathlib.Path,
    chapters: list[str],
    pak_level: int = 9,
    out_path: pathlib.Path | None = None,
    custom_build_dir: pathlib.Path | None = None,
    selected_scenes: dict[str, list[str]] | None = None,
) -> pathlib.Path:
    """Compile a standalone self-contained HTML file with Base64 <script class='uk-chunk'> tags."""
    launcher_path = build_launcher_html(web_root)
    shell_html = launcher_path.read_text(encoding="utf-8")
    body_idx = shell_html.rfind("</body>")
    if body_idx == -1:
        raise RuntimeError("Invalid launcher.html template (missing </body>).")
    head_part = shell_html[:body_idx]
    tail_part = shell_html[body_idx:]

    if out_path is None:
        DIST_OFFLINE_DIR.mkdir(parents=True, exist_ok=True)
        tag = "all" if len(chapters) == len(ALL_CHAPTERS) and not custom_build_dir else ("-".join(chapters) if not custom_build_dir else "custom")
        out_path = DIST_OFFLINE_DIR / f"ULTRAKILL-offline-{tag}.html"
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    codec = "store" if pak_level <= 0 else ("lzma" if pak_level >= 10 else "gzip")
    label = "UNCOMPRESSED BASE64 CHUNKS" if codec == "store" else ("LZMA BASE64 CHUNKS" if codec == "lzma" else f"GZIP LVL {pak_level} BASE64 CHUNKS")

    assets_dir = web_root / "assets"
    custom_src = _resolve_chapter_sources(web_root, "custom", custom_build_dir=custom_build_dir) if custom_build_dir is not None else None
    sources = {} if custom_src else {ch: _resolve_chapter_sources(web_root, ch) for ch in chapters}
    loader_path = custom_src["loader_path"] if custom_src else next((s["loader_path"] for s in sources.values() if s["loader_path"]), None)
    if not loader_path:
        raise FileNotFoundError("Could not find Unity .loader.js for selected chapters.")

    manifest: dict = {
        "format": "uk-single-v1",
        "compression": {"level": pak_level, "codec": codec, "label": label},
        "selectedChapters": list(chapters),
        "bundles": {},
        "chapters": {},
    }
    if selected_scenes:
        manifest["selectedScenes"] = selected_scenes

    with out_path.open("w", encoding="utf-8", newline="\n") as out_fp:
        out_fp.write(head_part)

        for key, src_p, mime in [
            ("loaderJs", loader_path, "application/javascript"),
            ("fontTtf", assets_dir / "VCR_OSD_MONO.ttf", "font/ttf"),
            ("splashWebm", assets_dir / "splashscreen.webm", "video/webm"),
        ]:
            if src_p.is_file():
                sz = src_p.stat().st_size
                cnt = _write_b64_chunk_tags(out_fp, key, _iter_file_chunks(src_p))
                manifest["bundles"][key] = {"codec": "store", "rawSize": sz, "partsCount": cnt, "mime": mime}

        pack_items = [("custom", custom_src)] if custom_src else list(sources.items())
        for _, s in pack_items:
            rt_key = f"runtime-{s['rt_hash']}"
            if rt_key not in manifest["bundles"]:
                print(f"[single-html] Embedding {rt_key} ({label})...", flush=True)
                if codec == "gzip" and s["rt_gz_parts"] and pak_level == 9 and all(p.is_file() for p in s["rt_gz_parts"]):
                    comp_iter = (chunk for p in s["rt_gz_parts"] for chunk in _iter_file_chunks(p))
                else:
                    comp_iter = _iter_stream_compressed(s["iter_rt_raw"](), codec, pak_level)
                cnt = _write_b64_chunk_tags(out_fp, rt_key, comp_iter)
                manifest["bundles"][rt_key] = {
                    "codec": codec,
                    "rawSize": s["rt_raw_size"],
                    "partsCount": cnt,
                    "entries": s["rt_entries"],
                }

        if custom_src:
            d_key = "data-custom"
            print(f"[single-html] Embedding custom bundle ({custom_src['data_raw_size'] / 1048576:.1f} MiB raw, {label})...", flush=True)
            comp_iter = _iter_stream_compressed(custom_src["iter_data_raw"](), codec, pak_level)
            cnt = _write_b64_chunk_tags(out_fp, d_key, comp_iter)
            desc = {
                "codec": codec,
                "rawSize": custom_src["data_raw_size"],
                "partsCount": cnt,
                "mime": "application/octet-stream",
            }
            manifest["bundles"][d_key] = desc
            for ch in chapters:
                manifest["chapters"][ch] = {
                    "bundleId": d_key,
                    "runtimeHash": custom_src["rt_hash"],
                    "dataName": custom_src["data_name"],
                    **desc,
                }
        else:
            for ch, s in sources.items():
                d_key = f"data-{ch}"
                print(f"[single-html] Embedding {ch} ({s['data_raw_size'] / 1048576:.1f} MiB raw, {label})...", flush=True)
                if codec == "gzip" and s["data_gz_parts"] and pak_level == 9 and all(p.is_file() for p in s["data_gz_parts"]):
                    comp_iter = (chunk for p in s["data_gz_parts"] for chunk in _iter_file_chunks(p))
                else:
                    comp_iter = _iter_stream_compressed(s["iter_data_raw"](), codec, pak_level)
                cnt = _write_b64_chunk_tags(out_fp, d_key, comp_iter)
                desc = {
                    "codec": codec,
                    "rawSize": s["data_raw_size"],
                    "partsCount": cnt,
                    "mime": "application/octet-stream",
                }
                manifest["bundles"][d_key] = desc
                manifest["chapters"][ch] = {
                    "runtimeHash": s["rt_hash"],
                    "dataName": s["data_name"],
                    **desc,
                }

        out_fp.write('<script type="application/json" id="uk-manifest">' + json.dumps(manifest, separators=(",", ":")) + "</script>\n")
        out_fp.write(tail_part)

    print(f"[single-html] Wrote {out_path} ({out_path.stat().st_size / 1048576:.2f} MiB)", flush=True)
    return out_path


def pack_web_target(args: argparse.Namespace) -> None:
    chunk_bytes = int(args.chunk_mb * 1024 * 1024)
    if chunk_bytes >= CFP_HARD_LIMIT_BYTES:
        raise SystemExit(f"Chunk size {chunk_bytes} must be strictly < {CFP_HARD_LIMIT_BYTES} bytes.")

    assets_dir = args.root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    build_launcher_html(args.root)

    chapter_dirs = sorted(p for p in args.root.iterdir() if p.is_dir() and (p / "Build").is_dir())
    streaming_assets_url = deduplicate_streaming_assets(args.root, assets_dir, chapter_dirs)

    runtime_by_chapter: dict[str, dict] = {}
    used_runtime_files: set[str] = set()
    for ch_dir in chapter_dirs:
        build_dir = ch_dir / "Build"
        fw_path = find_single(build_dir, ch_dir.name, ".framework.js")
        wasm_path = find_single(build_dir, ch_dir.name, ".wasm")
        if fw_path and wasm_path:
            rt = build_shared_runtime_pack(assets_dir, fw_path, wasm_path, chunk_bytes, args.level, args.force)
            runtime_by_chapter[ch_dir.name] = rt
            used_runtime_files.add(f"runtime-{rt['hash']}.json")
            for rel in rt["parts"]:
                used_runtime_files.add(pathlib.Path(rel).name)
        else:
            manifest_path = build_dir / "chunks.json"
            if manifest_path.exists():
                old = json.loads(manifest_path.read_text(encoding="utf-8"))
                if old.get("runtime"):
                    rt = old["runtime"]
                    runtime_by_chapter[ch_dir.name] = rt
                    used_runtime_files.add(f"runtime-{rt['hash']}.json")
                    for rel in rt.get("parts", []):
                        used_runtime_files.add(pathlib.Path(rel).name)

    for stale_rt in assets_dir.glob("runtime-*"):
        if stale_rt.name not in used_runtime_files:
            stale_rt.unlink()

    data_by_chapter: dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(chapter_dirs)))) as pool:
        futures = [pool.submit(process_chapter_data, ch_dir, chunk_bytes, args.level, args.force) for ch_dir in chapter_dirs]
        for fut in concurrent.futures.as_completed(futures):
            ch_name, data_info = fut.result()
            if data_info is not None:
                data_by_chapter[ch_name] = data_info

    for ch_dir in chapter_dirs:
        build_dir = ch_dir / "Build"
        for old_wasm_part in build_dir.glob("*.wasm.part*"):
            old_wasm_part.unlink()
        for old_data_part in build_dir.glob("*.data.part*"):
            old_data_part.unlink()

        manifest = {
            "format": "ukpack-v1",
            "chunkBytes": chunk_bytes,
            "compression": "gzip",
        }
        if streaming_assets_url:
            manifest["streamingAssetsUrl"] = streaming_assets_url
        if ch_dir.name in runtime_by_chapter:
            manifest["runtime"] = runtime_by_chapter[ch_dir.name]
        if ch_dir.name in data_by_chapter:
            manifest["data"] = data_by_chapter[ch_dir.name]

        if "runtime" in manifest:
            rt = dict(manifest["runtime"])
            rt["entries"] = [dict(e) for e in rt["entries"]]
            manifest["runtime"] = rt

        (build_dir / "chunks.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        d_info = manifest.get("data", {})
        r_info = manifest.get("runtime", {})
        d_parts = len(d_info.get("parts", []))
        r_parts = len(r_info.get("parts", []))
        d_mb = d_info.get("compressedSize", 0) / 1048576
        r_mb = r_info.get("compressedSize", 0) / 1048576
        print(f"[{ch_dir.name}] data={d_mb:.2f} MiB ({d_parts} parts) | runtime={r_mb:.2f} MiB ({r_parts} parts, shared)")

    if args.clean_unsplit:
        clean_unneeded_chapter_files(chapter_dirs, streaming_assets_url)

    oversized = []
    for p in args.root.rglob("*"):
        if not p.is_file():
            continue
        if p.parent.name == "Build" and p.suffix in (".data", ".wasm"):
            continue
        if p.stat().st_size >= CFP_HARD_LIMIT_BYTES:
            oversized.append((p, p.stat().st_size))
    if oversized:
        msg = "\n".join(f"  {p}: {sz / 1048576:.2f} MiB" for p, sz in oversized)
        raise SystemExit(f"ERROR: Files exceed Cloudflare Pages 25 MiB limit:\n{msg}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=["web", "launcher", "dual-pak", "single-html"], default="web")
    parser.add_argument("--root", type=pathlib.Path, default=WEB_BUILD_DIR)
    parser.add_argument("--chapters", nargs="+", choices=ALL_CHAPTERS, default=list(ALL_CHAPTERS), help="Chapters to package for dual-pak or single-html.")
    parser.add_argument("--chunk-mb", type=float, default=24.5)
    parser.add_argument("--level", type=int, default=9, choices=range(1, 10), help="Web chunk gzip level (1..9).")
    parser.add_argument("--pak-level", type=int, default=None, choices=range(0, 11), help="Offline compression level: 0=store, 1..9=deflate/gzip, 10=lzma.")
    parser.add_argument("--out", type=pathlib.Path, default=None, help="Output file path for launcher, dual-pak, or single-html.")
    parser.add_argument("--custom-build-dir", type=pathlib.Path, default=None, help="Optional single custom Build dir (e.g. from --scenes Unity build).")
    parser.add_argument("--selected-scenes-json", type=str, default=None, help="Optional JSON mapping of chapter->scene names for manifest.")
    parser.add_argument("--force", action="store_true", help="Recompress even if existing chunks match.")
    parser.add_argument(
        "--clean-unsplit",
        action="store_true",
        help="Remove raw .data/.wasm/duplicate .framework.js and duplicate StreamingAssets (for wrangler pages deploy).",
    )
    args = parser.parse_args()

    selected_scenes = json.loads(args.selected_scenes_json) if args.selected_scenes_json else None

    if args.target == "launcher":
        out = build_launcher_html(args.root, args.out)
        print(f"[launcher] Wrote {out} ({out.stat().st_size / 1024:.1f} KiB)")
        return

    if args.target == "dual-pak":
        lvl = 6 if args.pak_level is None else args.pak_level
        build_dual_pak(args.root, list(args.chapters), lvl, args.out, custom_build_dir=args.custom_build_dir, selected_scenes=selected_scenes)
        return

    if args.target == "single-html":
        lvl = 9 if args.pak_level is None else args.pak_level
        build_single_html(args.root, list(args.chapters), lvl, args.out, custom_build_dir=args.custom_build_dir, selected_scenes=selected_scenes)
        return

    pack_web_target(args)


if __name__ == "__main__":
    main()
