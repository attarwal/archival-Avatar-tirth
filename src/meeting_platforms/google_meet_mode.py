"""
Google Meet Mode - Join avatars to Google Meet meetings as participants.
"""

import sys
from typing import Optional
from pathlib import Path
import requests

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from src.meeting_platforms.google_meet_api import join_multiple_avatars_to_google_meet
from src.voice_interaction import multi_avatar_voice_loop, check_ollama_running
from src.avatar_window import run_with_multiple_avatars, PYQT5_AVAILABLE


def google_meet_voice_loop(avatar_windows, meeting_code: str, use_virtual_camera: bool = True):
    print("\n" + "=" * 70)
    print("🎥 GOOGLE MEET MODE - Joining avatars to meeting")
    print("=" * 70)

    print(f"\n📹 Joining avatars to Google Meet {meeting_code}...")
    participants = []
    try:
        participants = join_multiple_avatars_to_google_meet(
            avatar_windows=avatar_windows,
            meeting_code=meeting_code,
            use_virtual_camera=use_virtual_camera,
        )
        if participants:
            print(f"\n✅ {len(participants)} avatars ready to join Google Meet")
            print("\n📋 Next steps:")
            print("   1. Open Google Meet and join the meeting")
            print("   2. Select 'OBS Virtual Camera' as your camera")
            print("   3. Select 'BlackHole 2ch' as your microphone")
            print("   4. Say 'Hey Alexis' or 'Hey Kant' to activate avatars")
    except Exception as exc:
        print(f"\n⚠️  Google Meet integration error: {exc}")
        print("   Continuing with regular avatar mode...")

    print("\n" + "=" * 70)
    print("🎭 Starting voice interaction loop...")
    print("=" * 70)

    try:
        multi_avatar_voice_loop(avatar_windows)
    except KeyboardInterrupt:
        print("\n👋 Shutting down Google Meet mode...")
    finally:
        for participant in participants:
            try:
                participant.leave_meeting()
            except Exception:
                pass
        print("✅ Google Meet integration stopped")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Join avatars to Google Meet")
    parser.add_argument("meeting_code", help="Google Meet code (e.g., abc-defg-hij)")
    parser.add_argument(
        "--media-api",
        action="store_true",
        help="Use Google Meet Media API (requires credentials)",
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
            use_virtual_camera=not args.media_api,
        )

    run_with_multiple_avatars(avatar_configs, meet_voice_loop)


if __name__ == "__main__":
    main()

