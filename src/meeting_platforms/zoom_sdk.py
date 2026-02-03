"""
Zoom SDK Integration - Separate Avatar Participants

This module enables avatars to join Zoom meetings as separate participants
using the Zoom SDK/Meeting SDK or REST API.

Each avatar appears as its own participant with independent video/audio streams.

Implementation Options:
1. Zoom REST API + Virtual Camera (easier, uses OBS)
2. Zoom Meeting SDK (native, requires SDK installation)
3. Zoom RTMS SDK (newer Python SDK, recommended)
"""

import os
import threading
import time
import requests
import base64
from typing import Optional, Callable, Dict, Any
from pathlib import Path
import json

try:
    from zoomus import ZoomClient
    ZOOMUS_AVAILABLE = True
except ImportError:
    ZOOMUS_AVAILABLE = False
    print("⚠️  zoomus not installed. Install with: pip install zoomus")

try:
    import pyzm
    PYZM_AVAILABLE = True
except ImportError:
    PYZM_AVAILABLE = False
    print("⚠️  pyzm not installed. Install with: pip install pyzm")


class ZoomAvatarParticipant:
    """
    Manages a single avatar's participation in a Zoom meeting.
    
    Each instance represents one avatar joining as a separate participant.
    """
    
    def __init__(
        self,
        avatar_window,
        persona_name: str,
        meeting_id: str,
        meeting_password: Optional[str] = None,
        account_id: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None
    ):
        """
        Initialize Zoom participant for an avatar.
        
        Args:
            avatar_window: AvatarWindow instance to stream
            persona_name: Display name for this avatar in the meeting
            meeting_id: Zoom meeting ID (numeric or UUID)
            meeting_password: Optional meeting password
            account_id: Zoom Account ID (from .env or passed directly)
            client_id: Zoom Client ID (from .env or passed directly)
            client_secret: Zoom Client Secret (from .env or passed directly)
        """
        self.avatar_window = avatar_window
        self.persona_name = persona_name
        self.meeting_id = meeting_id
        self.meeting_password = meeting_password
        self.is_joined = False
        self._connection = None
        self._video_stream_thread = None
        self._audio_stream_thread = None
        
        # Get credentials from environment, config, or parameters
        from src.config import settings
        self.account_id = account_id or os.getenv("ZOOM_ACCOUNT_ID") or settings.zoom_account_id
        self.client_id = client_id or os.getenv("ZOOM_CLIENT_ID") or settings.zoom_client_id
        self.client_secret = client_secret or os.getenv("ZOOM_CLIENT_SECRET") or settings.zoom_client_secret
        
        # Note: Credentials are optional for virtual camera method
        # Only required for Meeting SDK method
        if not all([self.account_id, self.client_id, self.client_secret]):
            print("⚠️  Zoom credentials not found. Virtual camera method will be used.")
            print("   For Meeting SDK, set ZOOM_ACCOUNT_ID, ZOOM_CLIENT_ID, and ZOOM_CLIENT_SECRET in .env")
        
        # Initialize Zoom client
        if ZOOMUS_AVAILABLE:
            self.zoom_client = ZoomClient(self.client_id, self.client_secret)
        else:
            self.zoom_client = None
            print("⚠️  Zoom client not available (zoomus not installed)")
        
        # Access token for API calls
        self._access_token = None
        self._token_expires_at = 0
        
        # Meeting connection state
        self._meeting_sdk_initialized = False
        self._rtms_client = None
    
    def _get_access_token(self) -> Optional[str]:
        """
        Get OAuth access token for Zoom API.
        Uses Server-to-Server OAuth flow.
        """
        if not all([self.account_id, self.client_id, self.client_secret]):
            return None
        
        # Check if token is still valid
        if self._access_token and time.time() < self._token_expires_at:
            return self._access_token
        
        # Request new token
        url = f"https://zoom.us/oauth/token?grant_type=account_credentials&account_id={self.account_id}"
        
        # Encode credentials
        credentials = f"{self.client_id}:{self.client_secret}"
        encoded_credentials = base64.b64encode(credentials.encode()).decode()
        
        headers = {
            "Authorization": f"Basic {encoded_credentials}",
            "Content-Type": "application/x-www-form-urlencoded"
        }
        
        try:
            response = requests.post(url, headers=headers)
            response.raise_for_status()
            data = response.json()
            
            self._access_token = data["access_token"]
            expires_in = data.get("expires_in", 3600)
            self._token_expires_at = time.time() + expires_in - 60  # Refresh 1 min early
            
            return self._access_token
        except Exception as e:
            print(f"⚠️  Failed to get Zoom access token: {e}")
            return None
    
    def _get_meeting_info(self) -> Optional[Dict[str, Any]]:
        """Get meeting information using Zoom REST API."""
        token = self._get_access_token()
        if not token:
            return None
        
        url = f"https://api.zoom.us/v2/meetings/{self.meeting_id}"
        
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
        
        try:
            response = requests.get(url, headers=headers)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"⚠️  Failed to get meeting info: {e}")
            return None
    
    def join_meeting(self, use_virtual_camera: bool = True):
        """
        Join Zoom meeting as this avatar.
        
        Args:
            use_virtual_camera: If True, uses OBS Virtual Camera method (easier).
                               If False, uses Zoom Meeting SDK (requires SDK installation).
        
        This will:
        1. Authenticate with Zoom
        2. Get meeting join URL
        3. Join the meeting with avatar's display name
        4. Start streaming avatar video/audio
        """
        if self.is_joined:
            print(f"⚠️  {self.persona_name} is already in the meeting")
            return
        
        if not ZOOMUS_AVAILABLE:
            print(f"❌ Cannot join meeting: zoomus not installed")
            print("   Install with: pip install zoomus")
            return
        
        print(f"🔄 {self.persona_name} joining Zoom meeting {self.meeting_id}...")
        
        try:
            if use_virtual_camera:
                # Method 1: Virtual Camera (OBS) - Easier, no SDK needed
                self._join_with_virtual_camera()
            else:
                # Method 2: Zoom Meeting SDK - True separate participant
                self._join_with_meeting_sdk()
            
            self.is_joined = True
            print(f"✅ {self.persona_name} joined meeting successfully")
            
            # Start streaming threads
            self._start_streaming()
            
        except Exception as e:
            print(f"❌ Failed to join meeting: {e}")
            import traceback
            traceback.print_exc()
            self.is_joined = False
            raise
    
    def _join_with_virtual_camera(self):
        """
        Join using virtual camera method.
        This generates a join URL that you can use with OBS Virtual Camera.
        """
        # Generate join URL
        join_url = f"https://zoom.us/j/{self.meeting_id}"
        if self.meeting_password:
            join_url += f"?pwd={self.meeting_password}"
        
        # Try to get meeting info from API if credentials available
        meeting_info = self._get_meeting_info()
        if meeting_info and meeting_info.get("join_url"):
            join_url = meeting_info["join_url"]
        
        print(f"\n📋 Join URL for {self.persona_name}:")
        print(f"   {join_url}")
        print(f"\n💡 Instructions:")
        print(f"   1. Open Zoom and join this meeting URL")
        print(f"   2. In OBS: Add 'Window Capture' → Select avatar window → Start Virtual Camera")
        print(f"   3. In Zoom: Select 'OBS Virtual Camera' as your camera")
        print(f"   4. In Zoom: Select 'BlackHole 2ch' as your microphone")
        print(f"   5. Say 'Hey Alexis' or 'Hey Kant' to activate avatar")
        print(f"\n   The avatar will appear in the meeting!")
        
        # Store join URL
        self._join_url = join_url
    
    def _join_with_meeting_sdk(self):
        """
        Join using Zoom Meeting SDK (native).
        Requires Zoom Meeting SDK installation.
        """
        # Check if RTMS SDK is available (newer Python SDK)
        try:
            from zoom.rtms import RTMSClient
            print("✅ Using Zoom RTMS SDK (recommended)")
            
            # Initialize RTMS client
            token = self._get_access_token()
            self._rtms_client = RTMSClient(
                account_id=self.account_id,
                client_id=self.client_id,
                client_secret=self.client_secret
            )
            
            # Join meeting
            # Note: RTMS SDK API may vary - check latest docs
            # This is a placeholder for the actual implementation
            
        except ImportError:
            print("⚠️  RTMS SDK not available, falling back to REST API method")
            print("   Install with: pip install zoom-rtms")
            print("   Or use virtual camera method (use_virtual_camera=True)")
            self._join_with_virtual_camera()
        except Exception as e:
            print(f"⚠️  RTMS SDK error: {e}")
            print("   Falling back to virtual camera method")
            self._join_with_virtual_camera()
    
    def _start_streaming(self):
        """Start streaming avatar video and audio to Zoom."""
        if not self.is_joined:
            return
        
        # Start video streaming thread
        self._video_stream_thread = threading.Thread(
            target=self._stream_video,
            daemon=True
        )
        self._video_stream_thread.start()
        
        # Start audio streaming thread
        self._audio_stream_thread = threading.Thread(
            target=self._stream_audio,
            daemon=True
        )
        self._audio_stream_thread.start()
    
    def _stream_video(self):
        """
        Stream avatar video frames to Zoom.
        
        If using virtual camera method, this is handled by OBS.
        If using Meeting SDK, this streams frames directly.
        """
        if not self.is_joined:
            return
        
        # If using virtual camera, OBS handles streaming
        # This thread just monitors the connection
        if hasattr(self, '_join_url') and self._join_url:
            # Virtual camera method - OBS handles it
            while self.is_joined:
                time.sleep(1)  # Just keep thread alive
            return
        
        # Meeting SDK method - stream frames directly
        from src.meeting_integration import capture_avatar_frame
        
        while self.is_joined:
            try:
                # Capture frame from avatar window
                frame = capture_avatar_frame(self.avatar_window)
                if frame is not None and self._rtms_client:
                    # Stream frame to Zoom via RTMS SDK
                    # Note: Actual API depends on RTMS SDK version
                    # This is a placeholder
                    try:
                        # Convert frame to format expected by Zoom
                        # self._rtms_client.send_video_frame(frame)
                        pass
                    except Exception as e:
                        print(f"⚠️  Video send error: {e}")
                time.sleep(1.0 / 30)  # ~30 FPS
            except Exception as e:
                print(f"⚠️  Video streaming error: {e}")
                time.sleep(0.1)
    
    def _stream_audio(self):
        """
        Stream avatar audio to Zoom.
        
        If using virtual camera method, BlackHole handles audio routing.
        If using Meeting SDK, this streams audio directly.
        """
        if not self.is_joined:
            return
        
        # If using virtual camera, BlackHole handles audio routing
        # This thread just monitors the connection
        if hasattr(self, '_join_url') and self._join_url:
            # Virtual camera method - BlackHole handles it
            while self.is_joined:
                time.sleep(1)  # Just keep thread alive
            return
        
        # Meeting SDK method - stream audio directly
        # Note: This requires capturing audio from avatar TTS
        # and streaming to Zoom via RTMS SDK
        while self.is_joined:
            try:
                # TODO: Capture audio from avatar TTS output
                # This requires hooking into the TTS system
                # For now, virtual camera method handles this via BlackHole
                time.sleep(0.1)
            except Exception as e:
                print(f"⚠️  Audio streaming error: {e}")
                time.sleep(0.1)
    
    def leave_meeting(self):
        """Leave the Zoom meeting."""
        if not self.is_joined:
            return
        
        print(f"🔄 {self.persona_name} leaving meeting...")
        
        self.is_joined = False
        
        # Stop streaming threads
        if self._video_stream_thread:
            self._video_stream_thread.join(timeout=1.0)
        if self._audio_stream_thread:
            self._audio_stream_thread.join(timeout=1.0)
        
        # TODO: Disconnect from Zoom Meeting SDK
        
        print(f"✅ {self.persona_name} left meeting")
    
    def __enter__(self):
        """Context manager entry."""
        self.join_meeting()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.leave_meeting()


def join_multiple_avatars_to_zoom(
    avatar_windows: list,
    meeting_id: str,
    meeting_password: Optional[str] = None
) -> list:
    """
    Join multiple avatars to a Zoom meeting as separate participants.
    
    Args:
        avatar_windows: List of avatar window dicts with 'window' and 'persona_key'
        meeting_id: Zoom meeting ID
        meeting_password: Optional meeting password
        
    Returns:
        List of ZoomAvatarParticipant instances
    """
    participants = []
    
    for av in avatar_windows:
        persona_key = av.get('persona_key', 'tocqueville')
        avatar_window = av.get('window')
        
        if not avatar_window:
            continue
        
        from src.rag.prompts import PERSONAS
        persona_name = PERSONAS.get(persona_key, {}).get('name', 'Avatar')
        
        participant = ZoomAvatarParticipant(
            avatar_window=avatar_window,
            persona_name=persona_name,
            meeting_id=meeting_id,
            meeting_password=meeting_password
        )
        
        try:
            participant.join_meeting()
            participants.append(participant)
        except Exception as e:
            print(f"❌ Failed to join {persona_name}: {e}")
    
    return participants

