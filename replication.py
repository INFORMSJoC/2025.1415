#!/usr/bin/env python3
"""RouteOpt replication helper.

This script:
  1) builds dependencies (build.py)
  2) configures CVRP/VRPTW via inspect_code.py templates
  3) runs selected instances and writes per-instance logs

It is intentionally conservative: you can limit or skip steps via CLI flags.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parent
DEFAULT_INSTANCE_ROOT = ROOT / "instance"
CODE = ROOT / "code" / "RouteOpt"
CVRP_APP = CODE / "packages" / "application" / "cvrp"
INSPECT = CVRP_APP / "inspect_code.py"
BUILD_PY = CODE / "build.py"
BIN_DIR = CVRP_APP / "bin"
CMAKE_PATH = CVRP_APP / "CMakeLists.txt"
DEFAULT_UB_CVRP = ROOT / "data" / "ub_cvrp.txt"
DEFAULT_UB_VRPTW = ROOT / "data" / "ub_vrptw.txt"

CVRP_INSTANCES = [
    "A-n62-k8", "A-n63-k10", "A-n63-k9", "A-n64-k9", "A-n65-k9", "A-n69-k9", "A-n80-k10",
    "B-n63-k10", "B-n64-k9", "B-n66-k9", "B-n67-k10", "B-n68-k9", "B-n78-k10",
    "E-n76-k10", "E-n76-k14", "E-n76-k7", "E-n76-k8", "E-n101-k14", "E-n101-k8",
    "F-n72-k4", "F-n135-k7",
    "M-n101-k10", "M-n121-k7", "M-n151-k12", "M-n200-k16",
    "P-n65-k10", "P-n70-k10", "P-n76-k4", "P-n76-k5", "P-n101-k4",
    "X-n101-k25", "X-n106-k14", "X-n110-k13", "X-n115-k10", "X-n120-k6", "X-n125-k30",
    "X-n129-k18", "X-n134-k13", "X-n139-k10", "X-n143-k7", "X-n148-k46", "X-n153-k22",
    "X-n157-k13", "X-n162-k11", "X-n167-k10", "X-n172-k51", "X-n176-k26", "X-n181-k23",
    "X-n186-k15", "X-n190-k8", "X-n195-k51", "X-n200-k36",
    "X-n313-k71", "X-n359-k29", "X-n384-k52",
]

OPEN_CVRP = {"X-n313-k71", "X-n359-k29", "X-n384-k52"}

VRPTW_INSTANCES = [
    "C204", "R204", "R208", "R209", "R210", "R211", "RC204", "RC208",
    "C1_2_3", "C1_2_4", "C2_2_1", "C2_2_2", "C2_2_3", "C2_2_4", "C2_2_5", "C2_2_6",
    "C2_2_7", "C2_2_8", "C2_2_9", "C2_2_10",
    "R1_2_1", "R1_2_3", "R1_2_4", "R1_2_5", "R1_2_6", "R1_2_7", "R1_2_8", "R1_2_9", "R1_2_10",
    "R2_2_2", "R2_2_3", "R2_2_4", "R2_2_5", "R2_2_6", "R2_2_7", "R2_2_8", "R2_2_9", "R2_2_10",
    "RC1_2_1", "RC1_2_2", "RC1_2_3", "RC1_2_4", "RC1_2_5", "RC1_2_6", "RC1_2_7", "RC1_2_8", "RC1_2_9", "RC1_2_10",
    "RC2_2_1", "RC2_2_2", "RC2_2_3", "RC2_2_4", "RC2_2_5", "RC2_2_6", "RC2_2_7", "RC2_2_8", "RC2_2_9", "RC2_2_10",
]


def run_cmd(
    cmd: List[str],
    cwd: Path,
    log_path: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
    input_text: Optional[str] = None,
) -> int:
    print(f"[RUN] {' '.join(cmd)} (cwd={cwd})")
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as f:
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(cwd),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.PIPE if input_text is not None else None,
                    env=env,
                    text=True,
                )
            except OSError as exc:
                msg = f"[ERROR] Failed to run {cmd[0]}: {exc}"
                print(msg)
                f.write(msg + "\n")
                return 1
            if input_text is not None:
                assert proc.stdin is not None
                proc.stdin.write(input_text)
                proc.stdin.close()
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                f.write(line)
                f.flush()
            return proc.wait()
    else:
        try:
            if input_text is None:
                return subprocess.call(cmd, cwd=str(cwd), env=env)
            result = subprocess.run(cmd, cwd=str(cwd), env=env, input=input_text, text=True)
            return result.returncode
        except OSError as exc:
            print(f"[ERROR] Failed to run {cmd[0]}: {exc}")
            return 1


def ensure_nproc_on_macos(env: Dict[str, str]) -> Dict[str, str]:
    if platform.system() != "Darwin":
        return env
    if shutil.which("nproc"):
        return env
    temp_bin = ROOT / ".replication_tmp_bin"
    temp_bin.mkdir(exist_ok=True)
    nproc_path = temp_bin / "nproc"
    nproc_path.write_text("#!/bin/sh\nsysctl -n hw.ncpu\n", encoding="utf-8")
    nproc_path.chmod(0o755)
    env = env.copy()
    env["PATH"] = str(temp_bin) + os.pathsep + env.get("PATH", "")
    return env


def load_ub_map(path: Optional[Path]) -> Dict[str, str]:
    if not path:
        return {}
    ub_map: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            ub_map[parts[0]] = parts[1]
    return ub_map


def parse_project_name(cmake_path: Path) -> Optional[str]:
    if not cmake_path.exists():
        return None
    for line in cmake_path.read_text(encoding="utf-8").splitlines():
        match = re.search(r"^\s*project\(([^)]+)\)", line, re.IGNORECASE)
        if match:
            return match.group(1).strip().split()[0]
    return None


def resolve_binary(bin_dir: Path, cmake_path: Path) -> Optional[Path]:
    exe_suffix = ".exe" if platform.system() == "Windows" else ""
    candidates: List[Path] = []
    project_name = parse_project_name(cmake_path)
    if project_name:
        candidates.append(bin_dir / f"{project_name}{exe_suffix}")
    candidates.append(bin_dir / f"cvrp{exe_suffix}")
    if bin_dir.is_dir():
        for path in sorted(bin_dir.iterdir()):
            if not path.is_file():
                continue
            if exe_suffix and path.suffix.lower() != exe_suffix:
                continue
            if os.access(path, os.X_OK):
                candidates.append(path)
    seen = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.exists():
            return path
    return None


def resolve_instance_dir(
    preferred: Path,
    fallback: Path,
    suffix: str,
    names: Iterable[str],
) -> Path:
    for candidate in (preferred, fallback):
        if candidate.is_dir():
            if any((candidate / f"{name}.{suffix}").exists() for name in names):
                return candidate
    for candidate in (preferred, fallback):
        if candidate.is_dir():
            return candidate
    return preferred


def run_instances(
    names: Iterable[str],
    suffix: str,
    ub_map: Dict[str, str],
    log_dir: Path,
    prefix: str,
    instance_dir: Path,
    bin_path: Path,
    env: Dict[str, str],
) -> List[str]:
    missing = []
    for name in names:
        inst_path = instance_dir / f"{name}.{suffix}"
        if not inst_path.exists():
            missing.append(str(inst_path))
            continue
        cmd = [str(bin_path), str(inst_path)]
        if name in ub_map:
            cmd += ["-u", ub_map[name]]
        log_path = log_dir / f"{prefix}_{name}.log"
        rc = run_cmd(cmd, cwd=CVRP_APP, log_path=log_path, env=env)
        if rc != 0:
            print(f"[WARN] {name} exited with code {rc}")
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description="Replication helper for RouteOpt 2025.1415")
    parser.add_argument("--gurobi-root", help="Gurobi installation path for build.py")
    parser.add_argument("--skip-build-deps", action="store_true")
    parser.add_argument("--skip-cvrp", action="store_true")
    parser.add_argument("--skip-vrptw", action="store_true")
    parser.add_argument("--log-dir", type=Path, default=ROOT / "logs")
    parser.add_argument(
        "--instance-root",
        type=Path,
        default=DEFAULT_INSTANCE_ROOT,
        help="Root directory containing cvrp/ and vrptw/ instance folders",
    )
    parser.add_argument("--cvrp-instance-dir", type=Path, help="Override CVRP instance directory")
    parser.add_argument("--vrptw-instance-dir", type=Path, help="Override VRPTW instance directory")
    parser.add_argument(
        "--cvrp-template",
        default="benchmarks_cvrp.txt",
        help="Template file under templates/ for CVRP runs",
    )
    parser.add_argument(
        "--vrptw-template",
        default="benchmarks_tw_single.txt",
        help="Template file under templates/ for VRPTW runs",
    )
    parser.add_argument(
        "--include-open-cvrp",
        action="store_true",
        help="Include open CVRP instances (computationally intensive)",
    )
    parser.add_argument(
        "--max-instances",
        type=int,
        default=0,
        help="Run at most N instances per problem (0 means all)",
    )
    args = parser.parse_args()

    args.log_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = args.log_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env = ensure_nproc_on_macos(env)
    instance_root = args.instance_root
    cvrp_instance_dir = args.cvrp_instance_dir or (instance_root / "cvrp")
    vrptw_instance_dir = args.vrptw_instance_dir or (instance_root / "vrptw")
    cvrp_instance_dir = resolve_instance_dir(
        cvrp_instance_dir,
        CVRP_APP / "instance",
        "vrp",
        CVRP_INSTANCES,
    )
    vrptw_instance_dir = resolve_instance_dir(
        vrptw_instance_dir,
        CVRP_APP / "instance",
        "txt",
        VRPTW_INSTANCES,
    )

    if not args.skip_build_deps:
        gurobi_root = args.gurobi_root or os.environ.get("GUROBI_ROOT") or os.environ.get("GUROBI_HOME")
        if not gurobi_root:
            if sys.stdin.isatty():
                gurobi_root = input("Enter Gurobi installation path: ").strip()
            else:
                print("Gurobi path is required. Pass --gurobi-root or set GUROBI_ROOT/GUROBI_HOME.")
                return 1
        if not gurobi_root:
            print("Gurobi path is required for build.py.")
            return 1
        print("[STEP] build.py dependencies")
        build_env = env.copy()
        build_env["PYTHONUNBUFFERED"] = "1"
        build_env["GUROBI_ROOT"] = gurobi_root
        rc = run_cmd(
            [sys.executable, str(BUILD_PY)],
            cwd=CODE,
            log_path=run_dir / "build_deps.log",
            env=build_env,
            input_text=f"{gurobi_root}\n",
        )
        if rc != 0:
            print("[ERROR] build.py failed.")
            return rc

    missing = []
    if not args.skip_cvrp:
        if not cvrp_instance_dir.is_dir():
            print(f"[ERROR] CVRP instance directory not found: {cvrp_instance_dir}")
            return 1
        print("[STEP] Configure CVRP via template")
        rc = run_cmd(
            [sys.executable, str(INSPECT), args.cvrp_template],
            cwd=CVRP_APP,
            log_path=run_dir / "inspect_cvrp.log",
            env=env,
        )
        if rc != 0:
            print("[ERROR] inspect_code.py (CVRP) failed.")
            return rc
        bin_path = resolve_binary(BIN_DIR, CMAKE_PATH)
        if not bin_path:
            print(f"[ERROR] Solver binary not found under {BIN_DIR}")
            return 1
        print(f"[INFO] CVRP instances: {cvrp_instance_dir}")
        print(f"[INFO] Using solver binary: {bin_path}")
        ub_map = load_ub_map(DEFAULT_UB_CVRP if DEFAULT_UB_CVRP.exists() else None)
        names = CVRP_INSTANCES if args.include_open_cvrp else [n for n in CVRP_INSTANCES if n not in OPEN_CVRP]
        if args.max_instances > 0:
            names = names[: args.max_instances]
        missing += run_instances(
            names,
            "vrp",
            ub_map,
            run_dir,
            "cvrp",
            cvrp_instance_dir,
            bin_path,
            env,
        )

    if not args.skip_vrptw:
        if not vrptw_instance_dir.is_dir():
            print(f"[ERROR] VRPTW instance directory not found: {vrptw_instance_dir}")
            return 1
        print("[STEP] Configure VRPTW via template")
        rc = run_cmd(
            [sys.executable, str(INSPECT), args.vrptw_template],
            cwd=CVRP_APP,
            log_path=run_dir / "inspect_vrptw.log",
            env=env,
        )
        if rc != 0:
            print("[ERROR] inspect_code.py (VRPTW) failed.")
            return rc
        bin_path = resolve_binary(BIN_DIR, CMAKE_PATH)
        if not bin_path:
            print(f"[ERROR] Solver binary not found under {BIN_DIR}")
            return 1
        print(f"[INFO] VRPTW instances: {vrptw_instance_dir}")
        print(f"[INFO] Using solver binary: {bin_path}")
        ub_map = load_ub_map(DEFAULT_UB_VRPTW if DEFAULT_UB_VRPTW.exists() else None)
        names = VRPTW_INSTANCES
        if args.max_instances > 0:
            names = names[: args.max_instances]
        missing += run_instances(
            names,
            "txt",
            ub_map,
            run_dir,
            "vrptw",
            vrptw_instance_dir,
            bin_path,
            env,
        )

    manifest = {
        "run_id": run_id,
        "timestamp": datetime.now().isoformat(),
        "logs": str(run_dir),
        "missing_instances": missing,
        "settings": {
            "skip_build_deps": args.skip_build_deps,
            "skip_cvrp": args.skip_cvrp,
            "skip_vrptw": args.skip_vrptw,
            "cvrp_template": args.cvrp_template,
            "vrptw_template": args.vrptw_template,
            "include_open_cvrp": args.include_open_cvrp,
            "max_instances": args.max_instances,
            "cvrp_instance_dir": str(cvrp_instance_dir),
            "vrptw_instance_dir": str(vrptw_instance_dir),
        },
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"[DONE] Logs written to {run_dir}")
    if missing:
        print("[WARN] Missing instance files:")
        for m in missing:
            print(" -", m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
