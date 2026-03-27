"""
Google Meet join via browser automation (no OBS).

Opens a Chrome window, navigates to the meeting, and guides through guest join.
Avatar video is sent via a virtual camera (pyvirtualcam) so Meet shows it
without OBS. Audio: use BlackHole (or default mic) and select it in Meet.

Automation: installs Playwright/Chromium if missing; uses a persistent browser
profile so camera/mic choices are remembered after the first time.
"""

from __future__ import annotations

import sys
import time
import subprocess
import threading
from pathlib import Path
from typing import Optional, Callable, Any

project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Playwright is optional; we may auto-install below
PLAYWRIGHT_AVAILABLE = False
Browser = None
BrowserContext = None
Page = None

def _ensure_playwright():
    global PLAYWRIGHT_AVAILABLE, Browser, BrowserContext, Page
    try:
        from playwright.sync_api import sync_playwright, Browser as B, BrowserContext as BC, Page as P
        PLAYWRIGHT_AVAILABLE = True
        Browser, BrowserContext, Page = B, BC, P
        return True
    except ImportError:
        return False

_ensure_playwright()


def _auto_install_playwright() -> bool:
    """Install playwright and chromium if missing. Returns True if ready to use."""
    import subprocess
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "playwright", "-q"],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError:
        print("Failed to install playwright. Run: pip install playwright")
        return False
    _ensure_playwright()
    if not PLAYWRIGHT_AVAILABLE:
        return False
    try:
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
            capture_output=False,
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Run manually: playwright install chromium")
        return False


MEET_BASE = "https://meet.google.com"

# Persistent profile dir so Meet remembers camera/mic after first time
_USER_DATA_DIR = project_root / ".meet_browser_profile"


def join_google_meet_in_browser(
    meeting_code: str,
    display_name: str = "Philosophy Avatar",
    headless: bool = False,
    timeout_ms: int = 60_000,
    auto_install: bool = True,
) -> Optional[Any]:
    """
    Open a browser, go to the Meet link, and join as guest with the given name.
    Uses a persistent profile so camera/mic choices are remembered.
    Caller is responsible for closing the browser when done.

    Args:
        meeting_code: Meet code (e.g. abc-defg-hij).
        display_name: Name shown in the meeting.
        headless: If True, run browser in background (not recommended for Meet).
        timeout_ms: Navigation/timeout in milliseconds.
        auto_install: If True, install Playwright/Chromium when missing.
    """
    if not PLAYWRIGHT_AVAILABLE and auto_install:
        print("Playwright not found. Installing (one-time)...")
        if _auto_install_playwright():
            print("Playwright ready.")
        else:
            return None
    if not PLAYWRIGHT_AVAILABLE:
        print("Install Playwright: pip install playwright && playwright install chromium")
        return None

    url = f"{MEET_BASE}/{meeting_code}"
    print(f"Opening browser and joining: {url}")
    print(f"Display name: {display_name}")

    _USER_DATA_DIR.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        # Persistent context: same profile every time so Meet remembers devices
        context = pw.chromium.launch_persistent_context(
            str(_USER_DATA_DIR),
            headless=headless,
            permissions=["camera", "microphone"],
            ignore_https_errors=True,
        )
    except Exception as e:
        try:
            context = pw.chromium.launch_persistent_context(
                str(_USER_DATA_DIR),
                headless=headless,
                permissions=["camera", "microphone"],
                ignore_https_errors=True,
            )
        except Exception as e2:
            print(f"Could not launch Chromium: {e2}")
            print("Run: playwright install chromium")
            pw.stop()
            return None

    context.set_default_timeout(timeout_ms)
    page = context.pages[0] if context.pages else context.new_page()

    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    except Exception as e:
        print(f"Navigation failed: {e}")
        context.close()
        pw.stop()
        return None

    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        pass

    name_selector = "input[type=text], input[aria-label*='name' i], input[placeholder*='name' i], input[name='name']"
    join_selector = "button:has-text('Ask to join'), button:has-text('Join now'), button:has-text('Join'), span:has-text('Ask to join'), span:has-text('Join now')"
    try:
        name_el = page.locator(name_selector).first
        if name_el.count() > 0:
            name_el.fill(display_name)
            time.sleep(0.5)
    except Exception:
        pass

    try:
        join_el = page.locator(join_selector).first
        if join_el.count() > 0:
            join_el.click()
    except Exception:
        pass

    return {"playwright": pw, "browser": None, "context": context, "page": page}


def close_browser_meet(handle: Optional[dict]) -> None:
    """Close browser and Playwright from a handle returned by join_google_meet_in_browser."""
    if not handle:
        return
    try:
        context = handle.get("context")
        pw = handle.get("playwright")
        if context:
            context.close()
        if pw:
            pw.stop()
    except Exception:
        pass


class VirtualCameraFeed:
    """Starts a thread that feeds avatar window frames to pyvirtualcam. Call stop() when done."""

    def __init__(
        self,
        avatar_window_getter: Callable[[], Any],
        fps: int = 15,
        width: int = 1280,
        height: int = 720,
    ):
        self._stop = threading.Event()
        self._thread = None
        self._getter = avatar_window_getter
        self._fps = fps
        self._width = width
        self._height = height

    def start(self) -> bool:
        try:
            import pyvirtualcam
            import numpy as np
        except ImportError:
            print("pyvirtualcam not installed; virtual camera (no-OBS) video disabled.")
            return False

        def _feed():
            try:
                import numpy as np
                from PyQt5.QtGui import QImage
                with pyvirtualcam.Camera(width=self._width, height=self._height, fps=self._fps) as cam:
                    frame_interval = 1.0 / self._fps
                    dark = np.zeros((self._height, self._width, 3), dtype=np.uint8)
                    while not self._stop.is_set():
                        start = time.time()
                        w = self._getter() if self._getter else None
                        if w is not None and hasattr(w, "grab"):
                            try:
                                qimg = w.grab().toImage()
                                if not qimg.isNull():
                                    qimg = qimg.convertToFormat(QImage.Format_RGB888)
                                    img_h, img_w = qimg.height(), qimg.width()
                                    try:
                                        ptr = qimg.constBits()
                                        size = qimg.byteCount()
                                        if ptr is not None and size >= img_h * img_w * 3:
                                            try:
                                                from ctypes import string_at
                                                buf = string_at(int(ptr), size)
                                            except Exception:
                                                buf = bytes(ptr) if hasattr(ptr, "__bytes__") else None
                                            if buf:
                                                arr = np.frombuffer(buf, dtype=np.uint8).reshape((img_h, img_w, 3)).copy()
                                            else:
                                                arr = None
                                        else:
                                            arr = None
                                    except Exception:
                                        arr = None
                                    if arr is not None:
                                        if arr.shape[0] != self._height or arr.shape[1] != self._width:
                                            from PIL import Image
                                            pil = Image.fromarray(arr)
                                            pil = pil.resize((self._width, self._height))
                                            arr = np.array(pil)
                                        cam.send(arr)
                                    else:
                                        cam.send(dark)
                                else:
                                    cam.send(dark)
                            except Exception:
                                cam.send(dark)
                        else:
                            cam.send(dark)
                        elapsed = time.time() - start
                        time.sleep(max(0, frame_interval - elapsed))
            except Exception as e:
                print(f"Virtual camera error: {e}")

        self._thread = threading.Thread(target=_feed, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)


def start_virtual_camera_from_avatar(
    avatar_window_getter: Callable[[], Any],
    fps: int = 15,
    width: int = 1280,
    height: int = 720,
) -> Optional[VirtualCameraFeed]:
    """
    Start feeding the avatar window to a virtual camera (no OBS).
    Returns a VirtualCameraFeed; call .start() then .stop() when done.
    """
    feed = VirtualCameraFeed(avatar_window_getter, fps=fps, width=width, height=height)
    if feed.start():
        return feed
    return None
