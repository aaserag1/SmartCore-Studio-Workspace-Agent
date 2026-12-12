"""Screen capture and desktop mouse and keyboard operations."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import subprocess
from typing import Any
import uuid

from computer_paths import _resolve_powershell_exe


VK_CODES: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "super": 0x5B,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}


def _enable_windows_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def capture_screen(media_root: Path) -> dict[str, Any]:
    """Capture desktop display PNG under media_root/computer and return URL + dimensions."""
    out_dir = media_root / "computer"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"screen_{stamp}_{uuid.uuid4().hex[:6]}.png"
    target = out_dir / filename

    width = 0
    height = 0
    origin_x = 0
    origin_y = 0

    if os.name == "nt":
        target_ps = str(target).replace("'", "''")
        ps_script = (
            "Add-Type -TypeDefinition 'using System.Runtime.InteropServices; "
            "public class ScDpi { [DllImport(\"user32.dll\")] public static extern bool SetProcessDPIAware(); }' -ErrorAction SilentlyContinue; "
            "try { [void][ScDpi]::SetProcessDPIAware() } catch {}; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "Add-Type -AssemblyName System.Drawing; "
            "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
            "if ($b.Width -le 0 -or $b.Height -le 0) { $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds }; "
            "$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height); "
            "$g = [System.Drawing.Graphics]::FromImage($bmp); "
            "$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size); "
            f"$bmp.Save('{target_ps}', [System.Drawing.Imaging.ImageFormat]::Png); "
            "$g.Dispose(); $bmp.Dispose(); "
            "Write-Output ($b.Left.ToString() + ',' + $b.Top.ToString() + ',' + $b.Width.ToString() + ',' + $b.Height.ToString())"
        )
        proc = subprocess.run(
            [_resolve_powershell_exe(), "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        if proc.returncode == 0 and target.is_file():
            last_line = (proc.stdout.strip().splitlines() or [""])[-1]
            parts = last_line.split(",")
            if len(parts) == 4:
                try:
                    origin_x, origin_y, width, height = (int(p) for p in parts)
                except ValueError:
                    pass

    if not target.is_file():
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=True)
            img.save(target, format="PNG")
            width, height = img.size
        except Exception as exc:
            raise RuntimeError(
                "Desktop screen capture requires an active graphical display session."
            ) from exc

    return {
        "file_name": filename,
        "file_url": f"/api/media/files/computer/{filename}",
        "width": width,
        "height": height,
        "origin_x": origin_x,
        "origin_y": origin_y,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def _screenshot_data_url(media_root: Path, file_name: str) -> str:
    directory = (media_root / "computer").resolve()
    path = (directory / file_name).resolve()
    if path.parent != directory or not re.fullmatch(r"screen_[\w-]+\.png", path.name):
        raise ValueError("Unexpected screen capture path.")
    with path.open("rb") as image:
        data = image.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("Screen capture exceeds the 8 MiB image limit.")
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Screen capture is not a PNG image.")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def perform_mouse_action(
    *,
    action: str = "click",
    x: int = 0,
    y: int = 0,
    button: str = "left",
    scroll_delta: int = 0,
) -> dict[str, Any]:
    """Perform user-approved Windows pointer action at screen coordinates (x, y)."""
    if os.name != "nt":
        raise RuntimeError("Native pointer control is currently implemented for Windows hosts.")
    import ctypes

    _enable_windows_dpi_awareness()
    user32 = ctypes.windll.user32
    vx = int(user32.GetSystemMetrics(76))
    vy = int(user32.GetSystemMetrics(77))
    vw = int(user32.GetSystemMetrics(78)) or int(user32.GetSystemMetrics(0))
    vh = int(user32.GetSystemMetrics(79)) or int(user32.GetSystemMetrics(1))

    clamped_x = max(vx, min(int(x), vx + max(1, vw) - 1))
    clamped_y = max(vy, min(int(y), vy + max(1, vh) - 1))
    user32.SetCursorPos(clamped_x, clamped_y)

    act = action.strip().lower()
    btn = button.strip().lower()

    if act == "move":
        pass
    elif act == "scroll":
        user32.mouse_event(0x0800, 0, 0, int(scroll_delta or -3) * 120, 0)
    elif act in ("click", "double_click", "right_click"):
        if act == "right_click" or btn == "right":
            down_flag, up_flag = 0x0008, 0x0010
        elif btn == "middle":
            down_flag, up_flag = 0x0020, 0x0040
        else:
            down_flag, up_flag = 0x0002, 0x0004
        repeats = 2 if act == "double_click" else 1
        for _ in range(repeats):
            user32.mouse_event(down_flag, 0, 0, 0, 0)
            user32.mouse_event(up_flag, 0, 0, 0, 0)
    else:
        raise ValueError(f"Unsupported mouse action: {action!r}")

    return {"action": act, "x": clamped_x, "y": clamped_y, "button": btn}


def _send_windows_vk_chord(combo: str) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    parts = [p.strip().lower() for p in re.split(r"[+\s]+", combo) if p.strip()]
    vks: list[int] = []
    for part in parts:
        if part in VK_CODES:
            vks.append(VK_CODES[part])
        elif len(part) == 1 and part.isalnum():
            vks.append(ord(part.upper()))
        else:
            raise ValueError(f"Unknown key token in shortcut: {part!r}")
    if not vks:
        raise ValueError("Empty key sequence.")

    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, 0x0002, 0)


def _send_windows_unicode_text(text: str) -> None:
    import ctypes
    from ctypes import wintypes

    INPUT_KEYBOARD = 1
    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", INPUT_UNION)]

    raw_units = text.encode("utf-16-le")
    code_units = [
        int.from_bytes(raw_units[i : i + 2], "little")
        for i in range(0, len(raw_units), 2)
    ]
    if not code_units:
        return

    arr = (INPUT * (len(code_units) * 2))()
    idx = 0
    for unit in code_units:
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].u.ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE, 0, 0)
        idx += 1
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].u.ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
        idx += 1

    ctypes.windll.user32.SendInput(len(arr), ctypes.byref(arr), ctypes.sizeof(INPUT))


def perform_keyboard_action(
    *,
    text: str | None = None,
    keys: str | None = None,
) -> dict[str, Any]:
    """Perform user-approved Windows keyboard typing or hotkey chord."""
    if os.name != "nt":
        raise RuntimeError("Native keyboard input is currently implemented for Windows hosts.")
    clean_text = str(text) if text is not None else ""
    clean_keys = str(keys or "").strip()
    if not clean_text and not clean_keys:
        raise ValueError("Provide text to type or keys/hotkey combination to press.")
    if clean_text:
        _send_windows_unicode_text(clean_text)
    if clean_keys:
        _send_windows_vk_chord(clean_keys)
    return {"typed_chars": len(clean_text), "keys": clean_keys}
