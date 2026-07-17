"""
Meeting Mode - Run avatars with virtual camera and microphone for meeting platforms.

This script starts the avatar system with meeting integration enabled.
"""

import sys
import time
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.voice_interaction import multi_avatar_voice_loop, check_ollama_running
from src.avatar_window import run_with_multiple_avatars, PYQT5_AVAILABLE
from src.meeting_integration import setup_meeting_integration, VirtualCamera, VirtualMicrophone
import requests


def meeting_mode_voice_loop(avatar_windows):
    """
    Voice loop for meeting mode - includes virtual camera/microphone setup.
    """
    # Set up meeting integration
    print("\n" + "=" * 70)
    print("🎥 MEETING MODE - Setting up virtual camera and microphone")
    print("=" * 70)
    
    # Check if multiple avatars should be combined
    show_multiple = len(avatar_windows) > 1
    if show_multiple:
        print(f"📹 Detected {len(avatar_windows)} avatars - will combine in camera feed")
        print("   Note: OBS can also capture them separately if you prefer")
    
    virtual_camera, virtual_microphone = setup_meeting_integration(avatar_windows, show_multiple=show_multiple)
    
    # Start virtual camera
    print("\n📹 Starting virtual camera...")
    virtual_camera.start_streaming()
    
    # Start virtual microphone
    print("🎤 Starting virtual microphone...")
    virtual_microphone.start_streaming()
    
    if virtual_camera.is_streaming or virtual_microphone.is_streaming:
        print("\n✅ Meeting integration ready!")
        print("\n📋 Next steps:")
        print("   1. Open OBS Studio and start Virtual Camera (if using OBS method)")
        print("   2. Join your meeting (Zoom/Google Meet/Teams)")
        print("   3. Select 'OBS Virtual Camera' as your camera")
        print("   4. Select 'BlackHole 2ch' as your microphone")
        print("   5. Say 'Hey Alexis' or 'Hey Kant' to activate avatar")
        print("\n💡 See README.md for detailed instructions")
    else:
        print("\n⚠️  Virtual camera/microphone not available")
        print("   See README.md for setup instructions")
        print("   Continuing with regular avatar mode...")
    
    # Hook into TTS to route audio to virtual microphone
    # We'll modify the avatar window's TTS to also send to virtual mic
    original_speak = None
    for av in avatar_windows:
        window = av['window']
        if hasattr(window, '_on_speak_text'):
            # Store original method
            if original_speak is None:
                original_speak = window._on_speak_text
            
            # Wrap TTS to also send to virtual microphone
            def make_wrapped_speak(original_method, vmic):
                def wrapped_speak(text, voice_id):
                    # Call original TTS
                    result = original_method(text, voice_id)
                    
                    # Also send audio to virtual microphone if available
                    # Note: This requires capturing the audio from TTS
                    # For now, we'll rely on system audio routing via BlackHole
                    return result
                return wrapped_speak
            
            # Note: Audio routing is handled via BlackHole system-level routing
            # The avatar's TTS will play through system audio, which BlackHole captures
    
    # Run the normal voice loop
    print("\n" + "=" * 70)
    print("🎭 Starting voice interaction loop...")
    print("=" * 70)
    
    try:
        multi_avatar_voice_loop(avatar_windows)
    except KeyboardInterrupt:
        print("\n👋 Shutting down meeting mode...")
    finally:
        # Clean up
        virtual_camera.stop_streaming()
        virtual_microphone.stop_streaming()
        print("✅ Meeting integration stopped")


def main():
    """Main entry point for meeting mode."""
    print("=" * 70)
    print("🎥 Philosophy Avatar - Meeting Mode")
    print("=" * 70)
    print("This mode enables avatars to join Zoom, Google Meet, and Teams meetings")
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
        print("❌ PyQt5 not available. Meeting mode requires avatar windows.")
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
    
    print("\n🎭 Starting avatar windows with meeting integration...")
    run_with_multiple_avatars(avatar_configs, meeting_mode_voice_loop)


if __name__ == "__main__":
    main()

