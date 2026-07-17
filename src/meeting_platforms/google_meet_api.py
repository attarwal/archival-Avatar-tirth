"""
Google Meet Media API Integration - Separate Avatar Participants

This module enables avatars to join Google Meet meetings as separate participants
using the Google Meet Media API or the virtual camera method.

Implementation Options:
1. Virtual Camera (OBS) - works immediately, no API credentials required
2. Google Meet Media API - requires Google Cloud project + OAuth credentials
"""

import os
import time
import threading
from typing import Optional, Dict, Any, List

try:
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request as GoogleAuthRequest
    GOOGLE_AUTH_AVAILABLE = True
except ImportError:
    GOOGLE_AUTH_AVAILABLE = False
    print("⚠️  google-auth not installed. Install with: pip install google-auth")


MEET_SCOPES = [
    "https://www.googleapis.com/auth/meetings.space.readonly",
]


class GoogleMeetParticipant:
    """
    Manages a single avatar's participation in a Google Meet meeting.
    """

    def __init__(
        self,
        avatar_window,
        persona_name: str,
        meeting_code: str,
        service_account_json: Optional[str] = None,
        oauth_token: Optional[str] = None,
    ):
        """
        Args:
            avatar_window: AvatarWindow instance to stream
            persona_name: Display name for this avatar in the meeting
            meeting_code: Google Meet code (e.g., abc-defg-hij)
            service_account_json: Path to Google service account JSON
            oauth_token: Pre-generated OAuth access token (optional)
        """
        self.avatar_window = avatar_window
        self.persona_name = persona_name
        self.meeting_code = meeting_code
        self.service_account_json = service_account_json or os.getenv("GOOGLE_MEET_SERVICE_ACCOUNT_JSON")
        self.oauth_token = oauth_token or os.getenv("GOOGLE_MEET_OAUTH_TOKEN")

        self.is_joined = False
        self._video_stream_thread = None
        self._audio_stream_thread = None
        self._join_url = None

        # Media API state
        self._access_token = None
        self._token_expires_at = 0.0
        self._media_api_connected = False

    def _get_access_token(self) -> Optional[str]:
        """
        Get OAuth access token for Google Meet Media API.
        """
        if self.oauth_token:
            return self.oauth_token

        if not self.service_account_json:
            return None

        if not GOOGLE_AUTH_AVAILABLE:
            print("⚠️  google-auth not available for Media API authentication")
            return None

        if self._access_token and time.time() < self._token_expires_at:
            return self._access_token

        try:
            credentials = service_account.Credentials.from_service_account_file(
                self.service_account_json,
                scopes=MEET_SCOPES,
            )
            credentials.refresh(GoogleAuthRequest())
            self._access_token = credentials.token
            self._token_expires_at = time.time() + 3300  # ~55 min
            return self._access_token
        except Exception as exc:
            print(f"⚠️  Failed to get Google access token: {exc}")
            return None

    def join_meeting(self, use_virtual_camera: bool = True):
        """
        Join Google Meet as this avatar.

        Args:
            use_virtual_camera: If True, uses OBS Virtual Camera method (recommended).
                                If False, attempts Media API connection.
        """
        if self.is_joined:
            print(f"⚠️  {self.persona_name} is already in the meeting")
            return

        print(f"🔄 {self.persona_name} joining Google Meet {self.meeting_code}...")

        if use_virtual_camera:
            self._join_with_virtual_camera()
        else:
            self._join_with_media_api()

        self.is_joined = True
        self._start_streaming()
        print(f"✅ {self.persona_name} ready for Google Meet")

    def _join_with_virtual_camera(self):
        """
        Join using virtual camera method (OBS + BlackHole).
        """
        self._join_url = f"https://meet.google.com/{self.meeting_code}"

        print(f"\n📋 Join URL for {self.persona_name}:")
        print(f"   {self._join_url}")
        print("\n💡 Instructions:")
        print("   1. Open Google Meet and join this meeting URL")
        print("   2. In OBS: Add 'Window Capture' → Select avatar window → Start Virtual Camera")
        print("   3. In Meet: Select 'OBS Virtual Camera' as your camera")
        print("   4. In Meet: Select 'BlackHole 2ch' as your microphone")
        print("   5. Say 'Hey Alexis' or 'Hey Kant' to activate avatar")
        print("\n   The avatar will appear in the meeting!")

    def _join_with_media_api(self):
        """
        Join using Google Meet Media API.
        Requires Workspace access and enabled Media API.
        """
        token = self._get_access_token()
        if not token:
            print("⚠️  Google Meet Media API credentials not available.")
            print("   Falling back to virtual camera method.")
            self._join_with_virtual_camera()
            return

        # Media API integration requires:
        # 1. Workspace-enabled Google Meet Media API
        # 2. Creating a media session for the meeting code
        # 3. Attaching audio/video streams
        # This is dependent on your Google Workspace setup and permissions.
        #
        # Placeholder: mark as connected and proceed to streaming hooks.
        self._media_api_connected = True
        print("✅ Media API authentication succeeded (media session setup pending)")

    def _start_streaming(self):
        """
        Start streaming avatar video and audio.
        """
        self._video_stream_thread = threading.Thread(target=self._stream_video, daemon=True)
        self._audio_stream_thread = threading.Thread(target=self._stream_audio, daemon=True)
        self._video_stream_thread.start()
        self._audio_stream_thread.start()

    def _stream_video(self):
        """
        Stream avatar video frames.
        Virtual camera method is handled by OBS.
        """
        if self._join_url:
            while self.is_joined:
                time.sleep(1)
            return

        # Media API method would stream frames here.
        while self.is_joined:
            time.sleep(0.1)

    def _stream_audio(self):
        """
        Stream avatar audio.
        Virtual camera method is handled by BlackHole.
        """
        if self._join_url:
            while self.is_joined:
                time.sleep(1)
            return

        # Media API method would stream audio here.
        while self.is_joined:
            time.sleep(0.1)

    def leave_meeting(self):
        if not self.is_joined:
            return
        self.is_joined = False
        print(f"✅ {self.persona_name} left Google Meet")


def join_multiple_avatars_to_google_meet(
    avatar_windows: List[dict],
    meeting_code: str,
    use_virtual_camera: bool = True,
) -> List[GoogleMeetParticipant]:
    participants: List[GoogleMeetParticipant] = []

    from src.rag.prompts import PERSONAS

    for av in avatar_windows:
        persona_key = av.get("persona_key", "tocqueville")
        avatar_window = av.get("window")
        if not avatar_window:
            continue

        persona_name = PERSONAS.get(persona_key, {}).get("name", "Avatar")
        participant = GoogleMeetParticipant(
            avatar_window=avatar_window,
            persona_name=persona_name,
            meeting_code=meeting_code,
        )
        participant.join_meeting(use_virtual_camera=use_virtual_camera)
        participants.append(participant)

    return participants

{
  "cells": [],
  "metadata": {
    "language_info": {
      "name": "python"
    }
  },
  "nbformat": 4,
  "nbformat_minor": 2
}