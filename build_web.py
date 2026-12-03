#!/usr/bin/env python3
"""Fast parallel/incremental WebGL builder & packer for ULTRAKILL Web."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parent
UNITY_PROJECT = REPO_ROOT / "unity-web-port"
WEB_BUILD_DIR = REPO_ROOT / "web-build"
WORKERS_DIR = REPO_ROOT / ".build-workers"
UNITY_EXE = pathlib.Path(r"C:\Program Files\Unity\Hub\Editor\2022.3.60f1\Editor\Unity.exe")
TEMPLATE_DIR = UNITY_PROJECT / "Assets" / "WebGLTemplates" / "ULTRAKILL"
SCENES_DIR = UNITY_PROJECT / "Assets" / "Scenes"

ALL_CHAPTERS = ["prelude", "act1", "act2", "act3", "secrets"]

SHARED_SCENES = ["Bootstrap", "Main Menu"]
CHAPTER_SCENES = {
    "prelude": ["Intro", "Tutorial", "Level 0-1", "Level 0-2", "Level 0-3", "Level 0-4", "Level 0-5", "Endless", "uk_construct"],
    "act1": ["Level 1-1", "Level 1-2", "Level 1-3", "Level 1-4", "Level 2-1", "Level 2-2", "Level 2-3", "Level 2-4", "Level 3-1", "Level 3-2"],
    "act2": ["Intermission1", "Level 4-1", "Level 4-2", "Level 4-3", "Level 4-4", "Level 5-1", "Level 5-2", "Level 5-3", "Level 5-4", "Level 6-1", "Level 6-2"],
    "act3": ["Intermission2", "Level 7-1", "Level 7-2", "Level 7-3", "Level 7-4", "Level 8-1", "Level 8-2", "Level 8-3", "Level 8-4"],
    "secrets": ["Level P-1", "Level P-2", "Level 0-S", "Level 1-S", "Level 2-S", "Level 4-S", "Level 5-S", "Level 7-S", "Level 0-E", "Level 1-E", "CreditsMuseum2", "EarlyAccessEnd"],
}

GUID_RE = re.compile(r"guid:\s*([0-9a-fA-F]{32})")


def read_scene_guid(scene_name: str) -> str:
    meta = SCENES_DIR / f"{scene_name}.unity.meta"
    if not meta.is_file():
        raise FileNotFoundError(f"Missing scene meta: {meta}")
    for line in meta.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = GUID_RE.search(line)
        if m:
            return m.group(1).lower()
    raise RuntimeError(f"Could not find GUID in {meta}")


def render_editor_build_settings(chapter: str | None = None, custom_scenes: list[str] | None = None) -> str:
    if custom_scenes is not None:
        scene_names = list(custom_scenes)
    elif chapter is not None:
        scene_names = SHARED_SCENES + CHAPTER_SCENES[chapter]
    else:
        raise ValueError("Either chapter or custom_scenes must be provided.")
    lines = [
        "%YAML 1.1",
        "%TAG !u! tag:unity3d.com,2011:",
        "--- !u!1045 &1",
        "EditorBuildSettings:",
        "  serializedVersion: 2",
        "  m_ObjectHideFlags: 0",
        "  m_Scenes:",
    ]
    for name in scene_names:
        guid = read_scene_guid(name)
        lines.extend(["  - enabled: 1", f"    path: Assets/Scenes/{name}.unity", f"    guid: {guid}"])
    lines.append("  m_configObjects: {}")
    return "\n".join(lines) + "\n"


def write_if_changed(path: pathlib.Path, content: str) -> None:
    if path.is_file():
        try:
            if path.read_text(encoding="utf-8") == content:
                return
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def read_project_metadata() -> dict[str, str]:
    ps = (UNITY_PROJECT / "ProjectSettings" / "ProjectSettings.asset").read_text(encoding="utf-8", errors="ignore")
    def extract(key: str, default: str) -> str:
        m = re.search(rf"^\s*{re.escape(key)}:\s*(.+)$", ps, re.M)
        return m.group(1).strip() if m else default

    bg_hex = "#231F20"
    m_bg = re.search(r"m_SplashScreenBackgroundColor:\s*\{r:\s*([0-9.]+),\s*g:\s*([0-9.]+),\s*b:\s*([0-9.]+)", ps)
    if m_bg:
        r, g, b = (max(0, min(255, round(float(m_bg.group(i)) * 255))) for i in (1, 2, 3))
        bg_hex = f"#{r:02X}{g:02X}{b:02X}"

    return {
        "COMPANY_NAME": extract("companyName", "Hakita"),
        "PRODUCT_NAME": extract("productName", "ULTRAKILL"),
        "PRODUCT_VERSION": extract("bundleVersion", "1.0"),
        "BACKGROUND_COLOR": bg_hex,
    }


def render_template_for_chapter(template_html: str, chapter: str, meta: dict[str, str]) -> str:
    tokens = {
        "BACKGROUND_COLOR": meta["BACKGROUND_COLOR"],
        "COMPANY_NAME": meta["COMPANY_NAME"],
        "PRODUCT_NAME": meta["PRODUCT_NAME"],
        "PRODUCT_VERSION": meta["PRODUCT_VERSION"],
        "LOADER_FILENAME": f"{chapter}.loader.js",
        "DATA_FILENAME": f"{chapter}.data",
        "FRAMEWORK_FILENAME": f"{chapter}.framework.js",
        "CODE_FILENAME": f"{chapter}.wasm",
        "MEMORY_FILENAME": "",
        "SYMBOLS_FILENAME": "",
        "WORKER_FILENAME": "",
        "JSON.stringify(COMPANY_NAME)": json.dumps(meta["COMPANY_NAME"]),
        "JSON.stringify(PRODUCT_NAME)": json.dumps(meta["PRODUCT_NAME"]),
        "JSON.stringify(PRODUCT_VERSION)": json.dumps(meta["PRODUCT_VERSION"]),
    }

    flags = {"USE_THREADS": False, "USE_WASM": True, "MEMORY_FILENAME": False, "SYMBOLS_FILENAME": False}
    out_lines: list[str] = []
    skip_stack: list[bool] = []
    for line in template_html.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("#if "):
            cond = stripped[4:].strip()
            skip_stack.append(not flags.get(cond, False))
            continue
        if stripped == "#endif":
            if skip_stack:
                skip_stack.pop()
            continue
        if any(skip_stack):
            continue
        out_lines.append(line)

    rendered = "".join(out_lines)
    for k, v in tokens.items():
        rendered = rendered.replace("{{{ " + k + " }}}", v)
    return rendered


def sync_web_templates(chapters: list[str]) -> None:
    t0 = time.time()
    meta = read_project_metadata()
    tpl_html = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
    for ch in chapters:
        ch_dir = WEB_BUILD_DIR / ch
        if not ch_dir.is_dir():
            print(f"[web-only] skipping missing {ch_dir}")
            continue
        html = render_template_for_chapter(tpl_html, ch, meta)
        write_if_changed(ch_dir / "index.html", html)
        for item in TEMPLATE_DIR.iterdir():
            if item.name == "index.html" or item.suffix == ".meta":
                continue
            dst = ch_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.meta"))
            else:
                shutil.copy2(item, dst)
    print(f"Synced WebGLTemplates/ULTRAKILL -> {len(chapters)} chapters in {time.time() - t0:.2f}s")


def ensure_junction(link_path: pathlib.Path, target_path: pathlib.Path) -> None:
    if link_path.exists():
        # Verify reparse point or recreate
        if os.path.realpath(link_path) == os.path.realpath(target_path):
            return
        if link_path.is_symlink() or os.path.isdir(link_path):
            subprocess.run(["cmd", "/c", "rmdir", str(link_path)], check=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link_path), str(target_path)], check=True, stdout=subprocess.DEVNULL)


def sync_project_settings_to(worker_dir: pathlib.Path, chapter: str, custom_scenes: list[str] | None = None) -> None:
    src_ps = UNITY_PROJECT / "ProjectSettings"
    dst_ps = worker_dir / "ProjectSettings"
    dst_ps.mkdir(parents=True, exist_ok=True)
    for item in src_ps.iterdir():
        if item.name == "EditorBuildSettings.asset" or item.is_dir():
            continue
        dst = dst_ps / item.name
        src_stat = item.stat()
        if not dst.exists() or dst.stat().st_size != src_stat.st_size or int(dst.stat().st_mtime) != int(src_stat.st_mtime):
            shutil.copy2(item, dst)
    write_if_changed(dst_ps / "EditorBuildSettings.asset", render_editor_build_settings(chapter, custom_scenes=custom_scenes))


def prepare_worker_project(chapter: str, refresh_library: bool = False, custom_scenes: list[str] | None = None) -> pathlib.Path:
    worker = WORKERS_DIR / chapter
    worker.mkdir(parents=True, exist_ok=True)
    ensure_junction(worker / "Assets", UNITY_PROJECT / "Assets")
    ensure_junction(worker / "Packages", UNITY_PROJECT / "Packages")
    sync_project_settings_to(worker, chapter, custom_scenes=custom_scenes)

    worker_lib = worker / "Library"
    if refresh_library or not (worker_lib / "ArtifactDB").exists():
        t0 = time.time()
        print(f"[{chapter}] Seeding warm Library cache (one-time)...", flush=True)
        src_lib = UNITY_PROJECT / "Library"
        res = subprocess.run(
            [
                "robocopy",
                str(src_lib),
                str(worker_lib),
                "/MIR",
                "/MT:16",
                "/NP",
                "/R:1",
                "/W:1",
                "/NFL",
                "/NDL",
                "/NJH",
                "/NJS",
                "/XD",
                "Temp",
                "TempArtifacts",
                "Logs",
            ]
        )
        # robocopy exit codes 0..7 mean success
        if res.returncode > 7:
            raise RuntimeError(f"robocopy failed for {chapter} with code {res.returncode}")
        print(f"[{chapter}] Library seeded in {time.time() - t0:.1f}s", flush=True)
    return worker


def run_unity_method(
    project_path: pathlib.Path,
    method: str,
    log_path: pathlib.Path,
    env_extra: dict[str, str] | None = None,
) -> tuple[int, float]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    t0 = time.time()
    res = subprocess.run(
        [
            str(UNITY_EXE),
            "-batchmode",
            "-nographics",
            "-quit",
            "-projectPath",
            str(project_path),
            "-executeMethod",
            method,
            "-logFile",
            str(log_path),
        ],
        env=env,
        cwd=REPO_ROOT,
    )
    return res.returncode, time.time() - t0


def build_single_chapter(
    chapter: str,
    project_path: pathlib.Path,
    fast: bool,
    dev: bool,
    lzma: bool,
    skip_fallback: bool,
    log_dir: pathlib.Path,
    code_opt: str | None = None,
    output_dir: pathlib.Path | None = None,
) -> tuple[str, float]:
    log_path = log_dir / f"build_{chapter}.log"
    env_extra = {
        "UK_CHAPTER": chapter,
        "UK_SKIP_CSHARP_SPLIT": "1",
        "UK_FAST_BUILD": "1" if fast else "0",
        "UK_DEVBUILD": "1" if dev else "0",
        "UK_BUILD_LZMA": "1" if lzma else "0",
        "UK_SKIP_FALLBACK_REBUILD": "1" if skip_fallback else "0",
    }
    if output_dir is not None:
        env_extra["UK_OUTPUT_DIR"] = str(output_dir)
    if code_opt:
        env_extra["UK_CODE_OPT"] = code_opt
    print(f"[{chapter}] Starting Unity WebGL build (opt={code_opt or 'BuildTimes'}, {'LZMA' if lzma else 'LZ4'}) -> {log_path}", flush=True)
    code, dt = run_unity_method(project_path, "WebPortBuildTools.BuildWebGL", log_path, env_extra)
    if code != 0:
        raise RuntimeError(f"[{chapter}] Unity build failed (exit {code}) after {dt:.1f}s. See {log_path}")
    print(f"[{chapter}] Finished cleanly in {dt:.1f}s", flush=True)
    return chapter, dt


def resolve_custom_selection(chapters_arg: list[str] | None, scenes_arg: list[str] | None) -> tuple[list[str], dict[str, list[str]], list[str]]:
    """Expand --chapters + --scenes into deduplicated Unity scene list, active chapters, and chapter->scenes map."""
    selected_set: list[str] = []
    seen: set[str] = set()

    def add_scene(name: str) -> None:
        if name not in seen:
            read_scene_guid(name)
            seen.add(name)
            selected_set.append(name)

    for s in SHARED_SCENES:
        add_scene(s)
    if chapters_arg:
        for ch in chapters_arg:
            for s in CHAPTER_SCENES[ch]:
                add_scene(s)
    if scenes_arg:
        for s in scenes_arg:
            add_scene(s)

    selected_map: dict[str, list[str]] = {}
    active_chapters: list[str] = []
    for ch, ch_scenes in CHAPTER_SCENES.items():
        matched = [s for s in ch_scenes if s in seen]
        if matched:
            selected_map[ch] = matched
            active_chapters.append(ch)
    if not active_chapters:
        active_chapters = list(chapters_arg or ["prelude"])
    return selected_set, selected_map, active_chapters


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="Build all 5 chapters (default if --chapters/--web-only omitted).")
    group.add_argument("--chapters", nargs="+", choices=ALL_CHAPTERS, help="Specific chapters to build.")
    parser.add_argument("--target", choices=["web", "launcher", "dual-pak", "single-html"], default="web", help="Output package target (default: web).")
    parser.add_argument("--scenes", nargs="+", default=None, help="Extra individual Unity scene names (e.g. 'Level 8-4') for custom offline builds.")
    parser.add_argument("--pak-level", type=int, default=None, choices=range(0, 11), help="Offline compression level (0=store, 1..9=deflate/gzip, 10=lzma).")
    parser.add_argument("--out", type=pathlib.Path, default=None, help="Output file path for launcher, dual-pak, or single-html targets.")
    parser.add_argument("--web-only", action="store_true", help="Instant template sync / repack from existing web-build without running Unity.")
    parser.add_argument("--fast", action="store_true", help="Fast iteration mode (WasmCodeOptimization.BuildTimes + gzip level 4).")
    parser.add_argument("--opt", choices=["BuildTimes", "RuntimeSpeed", "DiskSize", "RuntimeSpeedLTO", "DiskSizeLTO"], default=None, help="Override WebGL WasmCodeOptimization.")
    parser.add_argument("--sync-fallback", action="store_true", help="Force SyncFallbackMapOnly before parallel build.")
    parser.add_argument("--dev", action="store_true", help="Enable Unity Development build flag.")
    parser.add_argument("--lzma", action="store_true", help="Use slower Unity LZMA player compression instead of LZ4.")
    parser.add_argument("--parallel", type=int, default=None, help="Max concurrent Unity chapter workers (default: min(chapters, 2) when building multiple chapters, 1 if single).")
    parser.add_argument("--no-parallel", action="store_true", help="Run chapter builds sequentially (jobs=1) using warm worker caches.")
    parser.add_argument("--in-place", action="store_true", help="Build sequentially inside unity-web-port instead of isolated chapter workers.")
    parser.add_argument("--clean-unsplit", action="store_true", help="Pass --clean-unsplit to split_web_build.py.")
    parser.add_argument("--refresh-worker-libs", action="store_true", help="Re-seed worker Library directories from unity-web-port/Library.")
    parser.add_argument("--skip-pack", action="store_true", help="Skip split_web_build.py packing.")
    args = parser.parse_args()

    chapters = list(args.chapters) if args.chapters else list(ALL_CHAPTERS)
    t_total0 = time.time()

    if args.target == "launcher":
        cmd = [sys.executable, "split_web_build.py", "--target", "launcher"]
        if args.out:
            cmd.extend(["--out", str(args.out)])
        subprocess.run(cmd, check=True, cwd=REPO_ROOT)
        return

    if args.web_only:
        sync_web_templates(chapters)
        if not args.skip_pack:
            pack_cmd = [sys.executable, "split_web_build.py", "--target", args.target]
            if args.target in ("dual-pak", "single-html"):
                pack_cmd.extend(["--chapters", *chapters])
                if args.pak_level is not None:
                    pack_cmd.extend(["--pak-level", str(args.pak_level)])
                if args.out:
                    pack_cmd.extend(["--out", str(args.out)])
            if args.scenes:
                _, selected_map, active_chapters = resolve_custom_selection(args.chapters, args.scenes)
                pack_cmd = [sys.executable, "split_web_build.py", "--target", "dual-pak" if args.target == "web" else args.target, "--chapters", *active_chapters, "--selected-scenes-json", json.dumps(selected_map)]
                if args.pak_level is not None:
                    pack_cmd.extend(["--pak-level", str(args.pak_level)])
                if args.out:
                    pack_cmd.extend(["--out", str(args.out)])
            if args.clean_unsplit and args.target == "web":
                pack_cmd.append("--clean-unsplit")
            subprocess.run(pack_cmd, check=True, cwd=REPO_ROOT)
        print(f"Done (--web-only) in {time.time() - t_total0:.2f}s")
        return

    log_dir = WORKERS_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # Custom mixed scene selection (e.g. --chapters prelude act2 --scenes "Level 8-4") compiles a single trimmed data.unity3d
    if args.scenes:
        offline_target = "dual-pak" if args.target == "web" else args.target
        scene_list, selected_map, active_chapters = resolve_custom_selection(args.chapters, args.scenes)
        custom_out = REPO_ROOT / "dist-offline" / "_unity-custom"
        if custom_out.exists():
            shutil.rmtree(custom_out)
        custom_out.mkdir(parents=True, exist_ok=True)
        print(f"[custom] Building {len(scene_list)} scenes ({', '.join(active_chapters)}) -> {offline_target}", flush=True)
        if args.in_place:
            ebs_path = UNITY_PROJECT / "ProjectSettings" / "EditorBuildSettings.asset"
            orig_ebs = ebs_path.read_text(encoding="utf-8") if ebs_path.exists() else None
            try:
                write_if_changed(ebs_path, render_editor_build_settings(custom_scenes=scene_list))
                build_single_chapter("custom", UNITY_PROJECT, args.fast, args.dev, args.lzma, skip_fallback=False, log_dir=log_dir, code_opt=args.opt, output_dir=custom_out)
            finally:
                if orig_ebs is not None:
                    write_if_changed(ebs_path, orig_ebs)
        else:
            worker = prepare_worker_project("custom", args.refresh_worker_libs, custom_scenes=scene_list)
            build_single_chapter("custom", worker, args.fast, args.dev, args.lzma, skip_fallback=True, log_dir=log_dir, code_opt=args.opt, output_dir=custom_out)

        pack_cmd = [
            sys.executable,
            "split_web_build.py",
            "--target",
            offline_target,
            "--chapters",
            *active_chapters,
            "--custom-build-dir",
            str(custom_out / "Build"),
            "--selected-scenes-json",
            json.dumps(selected_map),
        ]
        if args.pak_level is not None:
            pack_cmd.extend(["--pak-level", str(args.pak_level)])
        if args.out:
            pack_cmd.extend(["--out", str(args.out)])
        subprocess.run(pack_cmd, check=True, cwd=REPO_ROOT)
        print(f"=== COMPLETE (custom -> {offline_target}) in {time.time() - t_total0:.1f}s ===", flush=True)
        return

    jobs = 1 if (args.no_parallel or len(chapters) == 1) else (args.parallel or min(len(chapters), 2))

    if args.in_place:
        ebs_path = UNITY_PROJECT / "ProjectSettings" / "EditorBuildSettings.asset"
        orig_ebs = ebs_path.read_text(encoding="utf-8") if ebs_path.exists() else None
        try:
            for ch in chapters:
                write_if_changed(ebs_path, render_editor_build_settings(ch))
                build_single_chapter(ch, UNITY_PROJECT, args.fast, args.dev, args.lzma, skip_fallback=False, log_dir=log_dir, code_opt=args.opt)
        finally:
            if orig_ebs is not None:
                write_if_changed(ebs_path, orig_ebs)
    else:
        fallback_asset = UNITY_PROJECT / "Assets" / "Resources" / "AddressableFallbackMap.asset"
        video_manifest = UNITY_PROJECT / "Assets" / "Resources" / "WebAvailableVideos.txt"
        if args.sync_fallback or not fallback_asset.exists() or not video_manifest.exists():
            print("[prep] Syncing AddressableFallbackMap once before worker fan-out...", flush=True)
            code, dt = run_unity_method(UNITY_PROJECT, "WebPortBuildTools.SyncFallbackMapOnly", log_dir / "sync_fallback.log")
            if code != 0:
                raise RuntimeError(f"SyncFallbackMapOnly failed (exit {code}). See {log_dir / 'sync_fallback.log'}")
            print(f"[prep] Fallback map ready in {dt:.1f}s", flush=True)

        # Prepare worker workspaces in parallel (junction Assets/Packages, isolated ProjectSettings/Library)
        worker_dirs: dict[str, pathlib.Path] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(chapters)) as prep_pool:
            futs = {prep_pool.submit(prepare_worker_project, ch, args.refresh_worker_libs): ch for ch in chapters}
            for fut in concurrent.futures.as_completed(futs):
                ch = futs[fut]
                worker_dirs[ch] = fut.result()

        # Clean stale Temp/UnityLockfile from any previously interrupted worker build
        for wd in worker_dirs.values():
            lock_file = wd / "Temp" / "UnityLockfile"
            if lock_file.exists():
                try:
                    lock_file.unlink()
                except OSError:
                    pass

        # Build requested chapters across worker pool
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as build_pool:
            futs = [
                build_pool.submit(
                    build_single_chapter,
                    ch,
                    worker_dirs[ch],
                    args.fast,
                    args.dev,
                    args.lzma,
                    True,
                    log_dir,
                    args.opt,
                )
                for ch in chapters
            ]
            for fut in concurrent.futures.as_completed(futs):
                fut.result()

    if not args.skip_pack:
        level = "4" if args.fast else "6"
        if args.target in ("dual-pak", "single-html"):
            pack_cmd = [sys.executable, "split_web_build.py", "--target", args.target, "--chapters", *chapters]
            if args.pak_level is not None:
                pack_cmd.extend(["--pak-level", str(args.pak_level)])
            if args.out:
                pack_cmd.extend(["--out", str(args.out)])
        else:
            pack_cmd = [sys.executable, "split_web_build.py", "--level", level]
            if args.clean_unsplit:
                pack_cmd.append("--clean-unsplit")
        print(f"=== Running {' '.join(pack_cmd)} ===", flush=True)
        t_pack0 = time.time()
        subprocess.run(pack_cmd, check=True, cwd=REPO_ROOT)
        print(f"Packed in {time.time() - t_pack0:.1f}s", flush=True)

    print(f"=== COMPLETE ({', '.join(chapters)}) in {time.time() - t_total0:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
