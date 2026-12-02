"""Headless executable entrypoints, intentionally independent of Qt."""
from __future__ import annotations
import io
import os
from pathlib import Path
import sys
import traceback


def restore_worker_streams(fallback: Path | None = None) -> None:
    """Recover Windows inherited pipes even with a windowed bootloader.

    Each stream owns a duplicate handle, never the parent's original handle.
    If no pipe exists, keep diagnostics in the case instead of devnull.
    """
    for name, number in (('stdout', -11), ('stderr', -12)):
        if getattr(sys, name) is not None:
            continue
        stream = None
        if sys.platform == 'win32':
            import ctypes
            from ctypes import wintypes
            import msvcrt
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.GetStdHandle.argtypes = [wintypes.DWORD]
            kernel.GetStdHandle.restype = wintypes.HANDLE
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            kernel.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE,
                wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                wintypes.BOOL, wintypes.DWORD]
            handle = kernel.GetStdHandle(number & 0xffffffff)
            duplicate = wintypes.HANDLE()
            current = kernel.GetCurrentProcess()
            if handle not in (None, 0, wintypes.HANDLE(-1).value) and kernel.DuplicateHandle(
                    current, handle, current, ctypes.byref(duplicate), 0, False, 2):
                fd = msvcrt.open_osfhandle(duplicate.value, os.O_WRONLY | os.O_BINARY)
                stream = io.TextIOWrapper(io.FileIO(fd, mode='w', closefd=True),
                                         encoding='utf-8', errors='replace', write_through=True)
        if stream is None:
            if fallback is None:
                raise RuntimeError('No hay canal de salida ni registro para el trabajador CFD')
            fallback.parent.mkdir(parents=True, exist_ok=True)
            stream = fallback.open('a', encoding='utf-8', buffering=1)
        setattr(sys, name, stream)


def dispatch(argv: list[str]) -> int | None:
    if not argv:
        return None
    mode, rest = argv[0], argv[1:]
    if mode not in ('--su2-mesh', '--su2-live', '--su2-postprocess', '--package-check'):
        if mode.startswith('--su2-'):
            raise SystemExit(2)
        return None
    case_arg = rest[1] if mode == '--su2-postprocess' and len(rest) > 1 else rest[0] if rest else None
    fallback = Path(case_arg)/'worker.log' if case_arg else None
    # Package diagnostics owns its fresh directory; create stream fallback
    # only after main() has established ownership, never in an old report.
    if mode != '--package-check':
        restore_worker_streams(fallback)
    try:
        if mode == '--su2-mesh':
            from app.services.su2_mesh import main
        elif mode == '--su2-live':
            from app.services.su2_live import main
        elif mode == '--su2-postprocess':
            from app.services.su2_case import main
        else:
            from app.package_check import main
        return main(rest)
    except Exception:
        traceback.print_exc()
        if mode != '--package-check' and fallback is not None and fallback.parent.is_dir():
            with fallback.open('a', encoding='utf-8') as log:
                traceback.print_exc(file=log)
        return 1
