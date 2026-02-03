"""
Zoom Meeting Mode - Join avatars to Zoom meetings as separate participants.

This module provides a convenient interface to join multiple avatars to Zoom meetings.
"""

import sys
from typing import Optional
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from src.meeting_platforms.zoom_sdk import join_multiple_avatars_to_zoom, ZoomAvatarParticipant
from src.voice_interaction import multi_avatar_voice_loop, check_ollama_running
from src.avatar_window import run_with_multiple_avatars, PYQT5_AVAILABLE
import requests


def zoom_meeting_voice_loop(avatar_windows, meeting_id: str, meeting_password: Optional[str] = None):
    """
    Voice loop for Zoom meeting mode - joins avatars to meeting.
    
    Args:
        avatar_windows: List of avatar window dicts
        meeting_id: Zoom meeting ID
        meeting_password: Optional meeting password
    """
    print("\n" + "=" * 70)
    print("🎥 ZOOM MEETING MODE - Joining avatars to meeting")
    print("=" * 70)
    
    # Join avatars to Zoom meeting
    print(f"\n📹 Joining avatars to Zoom meeting {meeting_id}...")
    
    try:
        participants = join_multiple_avatars_to_zoom(
            avatar_windows=avatar_windows,
            meeting_id=meeting_id,
            meeting_password=meeting_password
        )
        
        if participants:
            print(f"\n✅ {len(participants)} avatars ready to join meeting")
            print("\n📋 Next steps:")
            print("   1. Open Zoom and join the meeting")
            print("   2. Select 'OBS Virtual Camera' as your camera")
            print("   3. Select 'BlackHole 2ch' as your microphone")
            print("   4. Say 'Hey Alexis' or 'Hey Kant' to activate avatars")
        else:
            print("\n⚠️  No avatars joined. Check credentials and meeting ID.")
            print("   Continuing with regular avatar mode...")
    
    except Exception as e:
        print(f"\n⚠️  Zoom integration error: {e}")
        print("   Continuing with regular avatar mode...")
        participants = []
    
    # Run the normal voice loop
    print("\n" + "=" * 70)
    print("🎭 Starting voice interaction loop...")
    print("=" * 70)
    
    try:
        multi_avatar_voice_loop(avatar_windows)
    except KeyboardInterrupt:
        print("\n👋 Shutting down Zoom meeting mode...")
    finally:
        # Clean up - leave meetings
        for participant in participants:
            try:
                participant.leave_meeting()
            except:
                pass
        print("✅ Zoom meeting integration stopped")


def main():
    """Main entry point for Zoom meeting mode."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Join avatars to Zoom meeting")
    parser.add_argument("meeting_id", help="Zoom meeting ID (numeric or UUID)")
    parser.add_argument("--password", "-p", help="Meeting password (optional)")
    parser.add_argument("--use-sdk", action="store_true", help="Use Zoom Meeting SDK (requires SDK installation)")
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("🎥 Philosophy Avatar - Zoom Meeting Mode")
    print("=" * 70)
    print("This mode enables avatars to join Zoom meetings as participants")
    print("=" * 70)
    
    # Pre-initialize vector DB
    print("\n🚀 Pre-initializing components...")
    from src.rag.retriever import initialize_vector_db
    initialize_vector_db()
    
    # Check Ollama
    if not check_ollama_running():
        print("❌ Ollama is NOT running!")
        print("   Start it with: ollama serve")
        return
    
    print("✅ Ollama is running")
    
    # Check server
    try:
        response = requests.get("http://localhost:8000/", timeout=2)
        print("✅ Server is running")
    except:
        print("❌ Server is NOT running! Start it with: uvicorn src.server.main:app --reload")
        return
    
    if not PYQT5_AVAILABLE:
        print("❌ PyQt5 not available. Zoom meeting mode requires avatar windows.")
        return
    
    # Configure avatars
    avatar_configs = [
        {
            "persona_key": "tocqueville",
            "frames_folder": "avatar/frames/tocqueville",
            "fps": 10,
            "window_position": (100, 100)
        },
        {
            "persona_key": "kant",
            "frames_folder": "avatar/frames/kant",
            "fps": 10,
            "window_position": (450, 100)
        }
    ]
    
    print(f"\n🎭 Starting avatar windows for Zoom meeting {args.meeting_id}...")
    
    # Create wrapper function with meeting ID
    def zoom_voice_loop(avatar_windows):
        zoom_meeting_voice_loop(avatar_windows, args.meeting_id, args.password)
    
    run_with_multiple_avatars(avatar_configs, zoom_voice_loop)


if __name__ == "__main__":
    main()

