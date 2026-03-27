"""
Google Meet Mode - Join avatars to Google Meet meetings as participants.

Modes:
- With OBS: you manually use OBS Virtual Camera + BlackHole (default).
- No OBS: browser opens Meet automatically; avatar video via pyvirtualcam, audio via BlackHole.
"""

import sys
from typing import Optional, List
from pathlib import Path
import requests

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from src.meeting_platforms.google_meet_api import join_multiple_avatars_to_google_meet
from src.meeting_platforms.google_meet_browser_join import (
    join_google_meet_in_browser,
    close_browser_meet,
    VirtualCameraFeed,
)
from src.voice_interaction import multi_avatar_voice_loop, check_ollama_running
from src.avatar_window import run_with_multiple_avatars, PYQT5_AVAILABLE


def google_meet_voice_loop(
    avatar_windows,
    meeting_code: str,
    use_virtual_camera: bool = True,
    use_browser_no_obs: bool = False,
    meet_display_name: str = "Philosophy Avatar",
):
    print("\n" + "=" * 70)
    print("GOOGLE MEET MODE - Joining avatars to meeting")
    print("=" * 70)

    participants = []
    browser_handle = None
    virtual_cam = None

    if use_browser_no_obs:
        print(f"\n[No-OBS] Opening browser and joining Meet {meeting_code}...")
        try:
            browser_handle = join_google_meet_in_browser(
                meeting_code=meeting_code,
                display_name=meet_display_name,
                headless=False,
            )
            if browser_handle:
                print("Browser joined (or on join page). In Meet: choose camera/mic when prompted.")
                # Start virtual camera so Meet can use it (no OBS)
                def _get_avatar_window():
                    if avatar_windows:
                        return avatar_windows[0].get("window")
                    return None
                feed = VirtualCameraFeed(_get_avatar_window, fps=15, width=1280, height=720)
                if feed.start():
                    virtual_cam = feed
                    print("Virtual camera (no-OBS) started. In Meet select it as your camera.")
                print("For audio: select BlackHole (or your mic) in Meet.")
        except Exception as exc:
            print(f"No-OBS join error: {exc}")
    else:
        print(f"\nJoining avatars to Google Meet {meeting_code}...")
        try:
            participants = join_multiple_avatars_to_google_meet(
                avatar_windows=avatar_windows,
                meeting_code=meeting_code,
                use_virtual_camera=use_virtual_camera,
            )
            if participants:
                print(f"\n{len(participants)} avatars ready to join Google Meet")
                print("\nNext steps:")
                print("   1. Open Google Meet and join the meeting")
                print("   2. Select 'OBS Virtual Camera' as your camera")
                print("   3. Select 'BlackHole 2ch' as your microphone")
                print("   4. Say 'Hey Alexis' or 'Hey Kant' to activate avatars")
        except Exception as exc:
            print(f"Google Meet integration error: {exc}")

    print("\n" + "=" * 70)
    print("Starting voice interaction loop...")
    print("=" * 70)

    try:
        multi_avatar_voice_loop(avatar_windows)
    except KeyboardInterrupt:
        print("\nShutting down Google Meet mode...")
    finally:
        for participant in participants:
            try:
                participant.leave_meeting()
            except Exception:
                pass
        if virtual_cam:
            try:
                virtual_cam.stop()
            except Exception:
                pass
        if browser_handle:
            close_browser_meet(browser_handle)
        print("Google Meet integration stopped")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Join avatars to Google Meet")
    parser.add_argument("meeting_code", help="Google Meet code (e.g., abc-defg-hij)")
    parser.add_argument(
        "--media-api",
        action="store_true",
        help="Use Google Meet Media API (requires credentials)",
    )
    parser.add_argument(
        "--no-obs",
        action="store_true",
        help="Join via browser + virtual camera (no OBS). Install: pip install playwright && playwright install chromium",
    )
    parser.add_argument(
        "--name",
        default="Philosophy Avatar",
        help="Display name in the meeting (default: Philosophy Avatar)",
    )
    args = parser.parse_args()

    print("=" * 70)
    print("🎥 Philosophy Avatar - Google Meet Mode")
    print("=" * 70)

    print("\n🚀 Pre-initializing components...")
    from src.rag.retriever import initialize_vector_db

    initialize_vector_db()

    if not check_ollama_running():
        print("❌ Ollama is NOT running!")
        print("   Start it with: ollama serve")
        return
    print("✅ Ollama is running")

    try:
        requests.get("http://localhost:8000/", timeout=2)
        print("✅ Server is running")
    except Exception:
        print("❌ Server is NOT running! Start it with: uvicorn src.server.main:app --reload")
        return

    if not PYQT5_AVAILABLE:
        print("❌ PyQt5 not available. Google Meet mode requires avatar windows.")
        return

    avatar_configs = [
        {
            "persona_key": "tocqueville",
            "frames_folder": "avatar/frames/tocqueville",
            "fps": 10,
            "window_position": (100, 100),
        },
        {
            "persona_key": "kant",
            "frames_folder": "avatar/frames/kant",
            "fps": 10,
            "window_position": (450, 100),
        },
    ]

    def meet_voice_loop(avatar_windows):
        google_meet_voice_loop(
            avatar_windows,
            args.meeting_code,
            use_virtual_camera=not args.media_api and not args.no_obs,
            use_browser_no_obs=args.no_obs,
            meet_display_name=args.name,
        )

    run_with_multiple_avatars(avatar_configs, meet_voice_loop)


if __name__ == "__main__":
    main()

