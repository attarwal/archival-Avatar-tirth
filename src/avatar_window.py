"""
Avatar Window Component - PyQt5 animated avatar that syncs with TTS.

Shows idle image when not speaking, animated frames when speaking.
"""

import sys
import glob
import threading
import time
import random
import re
from typing import Optional
from pathlib import Path
from src.config import settings

try:
    from PyQt5.QtWidgets import QApplication, QLabel, QWidget, QVBoxLayout
    from PyQt5.QtGui import QPixmap, QPainter, QColor, QFont, QMovie
    from PyQt5.QtCore import QTimer, Qt, pyqtSignal, QObject, QUrl, QSize
    PYQT5_AVAILABLE = True
    
    # Try to import multimedia support (optional)
    try:
        from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent, QMediaPlaylist
        from PyQt5.QtMultimediaWidgets import QVideoWidget
        MULTIMEDIA_AVAILABLE = True
    except ImportError:
        MULTIMEDIA_AVAILABLE = False
        QVideoWidget = None
        QMediaPlayer = None
        QMediaContent = None
        QMediaPlaylist = None
        print("⚠️  QtMultimedia not available. MP4 files won't be supported.")
        print("   Install with: pip install 'PyQt5[multimedia]' or use PNG frames instead")
except ImportError as e:
    PYQT5_AVAILABLE = False
    MULTIMEDIA_AVAILABLE = False
    # Create dummy classes to avoid NameError
    class QObject:
        pass
    QVideoWidget = None
    QMediaPlayer = None
    QMediaContent = None
    print(f"⚠️  PyQt5 not installed. Install with: pip install PyQt5")
    print(f"   Error: {e}")


if PYQT5_AVAILABLE:
    # pyttsx3 fallback can be fragile when multiple windows/personas speak in sequence.
    # Serialize fallback usage to avoid "run loop already started/not started" errors.
    _pyttsx3_fallback_lock = threading.Lock()

    class AvatarSignals(QObject):
        """Signals for controlling avatar animation from any thread."""
        start_speaking = pyqtSignal()
        stop_speaking = pyqtSignal()
        speak_text = pyqtSignal(str, str)  # (text, voice_id) - for main thread TTS
        start_thinking = pyqtSignal()  # Start thinking animation
        stop_thinking = pyqtSignal()  # Stop thinking animation


    class AvatarWindow(QWidget):
        """
        Animated avatar window that shows:
        - Idle image when not speaking
        - Animated frame sequence when speaking
        """
    
        def __init__(self, frames_folder: str = "avatar/frames", fps: int = 10, persona_name: str = "Philosophy Avatar", window_position: tuple = (0, 0)):
            super().__init__()
            
            self.persona_name = persona_name
            self.setWindowTitle(f"🎭 {persona_name}")
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            self.setAttribute(Qt.WA_TranslucentBackground, False)
            
            # Dark theme background
            self.setStyleSheet("""
                QWidget {
                    background-color: #1a1a2e;
                    border-radius: 12px;
                }
            """)
            
            layout = QVBoxLayout()
            layout.setContentsMargins(20, 20, 20, 20)
            
            self.label = QLabel()
            self.label.setAlignment(Qt.AlignCenter)
            self.label.setStyleSheet("""
                QLabel {
                    background-color: #16213e;
                    border-radius: 8px;
                    padding: 10px;
                }
            """)
            layout.addWidget(self.label)
            
            # Video widget for MP4 files (hidden by default)
            self.video_widget = None
            self.media_player = None
            self.media_playlist = None
            self._media_fallback_active = False
            self.speaking_videos = []
            self._speaking_video_cycle_index = 0
            self.thinking_videos = []
            self._thinking_video_cycle_index = 0
            self.thinking_video = None
            self.thinking_movie = None
            if MULTIMEDIA_AVAILABLE:
                try:
                    self.video_widget = QVideoWidget()
                    self.video_widget.setStyleSheet("""
                        QVideoWidget {
                            background-color: #16213e;
                            border-radius: 8px;
                        }
                    """)
                    self.video_widget.hide()  # Hidden by default
                    layout.addWidget(self.video_widget)
                    self.media_player = QMediaPlayer(None, QMediaPlayer.VideoSurface)
                    self.media_player.setVideoOutput(self.video_widget)
                    self.media_player.error.connect(self._on_media_error)
                    self.media_player.mediaStatusChanged.connect(self._on_media_status_changed)
                except Exception as e:
                    print(f"⚠️  Could not initialize video player: {e}")
                    self.video_widget = None
                    self.media_player = None
            
            # Status label
            self.status_label = QLabel("💭 Idle")
            self.status_label.setAlignment(Qt.AlignCenter)
            self.status_label.setStyleSheet("""
                QLabel {
                    color: #e0e0e0;
                    font-size: 14px;
                    font-weight: bold;
                    padding: 8px;
                }
            """)
            layout.addWidget(self.status_label)
            
            # Caption: what the avatar is currently saying (spoken text)
            self.caption_label = QLabel()
            self.caption_label.setAlignment(Qt.AlignCenter)
            self.caption_label.setWordWrap(True)
            self.caption_label.setMaximumHeight(72)
            self.caption_label.setStyleSheet("""
                QLabel {
                    color: #b8d4e3;
                    font-size: 13px;
                    padding: 6px 10px;
                    background-color: rgba(22, 33, 62, 0.9);
                    border-radius: 6px;
                }
            """)
            self.caption_label.setText("")
            layout.addWidget(self.caption_label)
            
            self.setLayout(layout)
            
            # Load animation frames
            self.frames_folder = Path(frames_folder)
            self.frames = []
            self.idle_frame = None
            self.fps = fps
            self._load_frames()
            if getattr(self, "_using_interpolated_frames", False):
                if settings.interpolated_fps and settings.interpolated_fps > 0:
                    self.fps = settings.interpolated_fps
            
            # Animation state
            self.is_speaking = False
            self.is_thinking = False
            self.current_frame = 0
            
            # Timer for animation loop
            self.timer = QTimer()
            self.timer.timeout.connect(self.update_frame)
            self.timer.start(1000 // self.fps)
            
            # Signals for thread-safe control
            self.signals = AvatarSignals()
            self.signals.start_speaking.connect(self._on_start_speaking)
            self.signals.stop_speaking.connect(self._on_stop_speaking)
            self.signals.start_thinking.connect(self._on_start_thinking)
            self.signals.stop_thinking.connect(self._on_stop_thinking)
            self.signals.speak_text.connect(self._on_speak_text)
            
            # TTS engine (using Piper TTS)
            self._tts_engine = None
            self._tts_engine_fallback = None
            self._tts_voice_id = None
            self._tts_temp_dir = None
            self._last_audio_path = None
            self._init_tts()
            
            # Lip sync state
            self._lip_sync_data = None
            self._lip_sync_start_time = 0.0
            
            # Flag to track if we're currently speaking (for blocking wait)
            self._speaking_complete = threading.Event()
            self._speaking_complete.set()  # Initially not speaking
            
            # Interrupt-on-user-speech (only for single-avatar Q&A, not debate)
            self._allow_speaking_interrupt = False
            self._interrupt_speaking = False
            self._speaking_was_interrupted = False  # Set when user interrupts; consumer should stop sending more
            self._interrupt_listener_stop = threading.Event()
            self._interrupt_listener_thread = None
            
            # Track speaking session to avoid restarting video on each chunk
            self._speaking_session_active = False
            self._stop_speaking_timer = QTimer()
            self._stop_speaking_timer.setSingleShot(True)
            self._stop_speaking_timer.timeout.connect(self._on_stop_speaking)
            # When True (e.g. debate), transition to thinking after speaking instead of idle for smooth flow
            self._transition_to_thinking_after_speak = False

            # Blink cadence control (approx every 8-10 words while speaking)
            self._blink_words_since = 0
            self._next_blink_at = 9
            self._blink_until_time = 0.0
            self._talk_frame_counter = 0
            # Slow down eye/expression changes based on FPS (aim 1.5-2.5s)
            self._next_expression_at = random.randint(
                max(12, int(self.fps * 1.5)),
                max(20, int(self.fps * 2.5)),
            )
            self._eye_index = 0
            self._misc_index = 0
            self._thinking_frame_counter = 0
            # Thinking frames should advance slowly (aim ~2 fps)
            self._thinking_frame_step = max(1, int(self.fps / 2))
            
            # Start all avatar windows at the same size, but allow user resizing.
            # Use a minimum so layout/captions don't get cramped.
            self.resize(320, 480)
            self.setMinimumSize(320, 480)
            if window_position:
                self.move(window_position[0], window_position[1])
        
        def _load_frames(self):
            """Load animation frames from folder with subdirectories support."""
            def _natural_video_key(path_obj: Path):
                parts = re.split(r"(\d+)", path_obj.name.lower())
                return [int(p) if p.isdigit() else p for p in parts]

            frames_folder = self.frames_folder
            talking_folder = frames_folder / "talking"
            thinking_folder = frames_folder / "thinking"
            talking_interp_folder = frames_folder / "talking_interp"
            thinking_interp_folder = frames_folder / "thinking_interp"
            self._using_interpolated_frames = False

            def _has_png(folder: Path) -> bool:
                return folder.exists() and any(folder.glob("*.png"))

            if settings.use_interpolated_frames and _has_png(talking_interp_folder):
                talking_folder = talking_interp_folder
                self._using_interpolated_frames = True
            if settings.use_interpolated_frames and _has_png(thinking_interp_folder):
                thinking_folder = thinking_interp_folder
                self._using_interpolated_frames = True
            
            # Define the idle frame (mouth closed) - in main directory
            # Support multiple naming conventions for different avatars
            idle_candidates = [
                "BasePortrait(Eyes Forward, Mouth Closed).png",  # Tocqueville
                "immanuel_kant_Base.png",  # Kant
                "base.png",
                "idle.png",
                "closed.png",
                "Base.png"
            ]
            
            # Load idle frame from main directory
            self.idle_frame = None
            for candidate in idle_candidates:
                idle_path = frames_folder / candidate
                if idle_path.exists():
                    self.idle_frame = QPixmap(str(idle_path))
                    print(f"✅ Loaded idle frame: {candidate}")
                    break
            
            # Load talking animation sequence from talking/ subdirectory
            self.frames = []
            self.mouth_frames = []
            self._talking_pixmaps = {}
            self._talking_paths = []
            self._talking_mouth_paths = []
            self._talking_eye_paths = []
            self._talking_eye_only_paths = []
            self._talking_blink_paths = []
            self._talking_misc_paths = []
            self._mouth_sequence_paths = []
            if talking_folder.exists():
                # Prefer MP4/MOV/AVI if available for speaking (QtMultimedia)
                if MULTIMEDIA_AVAILABLE:
                    video_candidates = []
                    # Also look under avatar/videos for this persona
                    avatar_root = frames_folder.parent  # e.g. avatar/frames
                    if avatar_root.name == "frames":
                        avatar_root = avatar_root.parent  # e.g. avatar/
                    persona_name = frames_folder.name  # e.g. kant, tocqueville
                    candidate_dirs = [
                        talking_folder,
                        avatar_root / "videos" / persona_name / "talking",
                        avatar_root / "videos" / persona_name / "speaking",
                        avatar_root / "videos" / persona_name,
                        avatar_root / "videos",
                    ]
                    for base in candidate_dirs:
                        if not base.exists():
                            continue
                        for ext in ("*.mp4", "*.mov", "*.avi"):
                            video_candidates.extend(sorted(base.glob(ext)))
                    if video_candidates:
                        # Play all speaking videos in sequence (natural filename order).
                        video_candidates = sorted(video_candidates, key=_natural_video_key)
                        self.speaking_videos = [str(p.resolve()) for p in video_candidates]
                        self._speaking_video_cycle_index = 0
                        print(f"✅ Loaded {len(self.speaking_videos)} speaking video(s) from:")
                        for i, p in enumerate(self.speaking_videos, 1):
                            print(f"   {i}. {Path(p).parent.name}/{Path(p).name}")
                # Try to load from talking/ subdirectory - loads ALL .png files
                # Exclude thinking.png if it's in talking/ (should be in thinking/ instead)
                talking_frames = sorted(talking_folder.glob("*.png"))
                # Filter out thinking.png from talking frames
                talking_frames = [f for f in talking_frames if f.name.lower() != "thinking.png"]
                
            if talking_frames:
                self._talking_paths = talking_frames[:]
                self._talking_pixmaps = {p: QPixmap(str(p)) for p in talking_frames}
                self.frames = [self._talking_pixmaps[p] for p in talking_frames]
                self._frame_paths = talking_frames  # Store paths for lip sync matching
                # Categorize frames for natural speaking animation
                for p in talking_frames:
                    name = p.name.lower()
                    has_mouth = ("mouth" in name or "lips" in name or "open" in name or "closed" in name)
                    has_eyes = ("looking" in name or "eyes" in name)
                    if has_mouth:
                        self._talking_mouth_paths.append(p)
                    if has_eyes:
                        self._talking_eye_paths.append(p)
                    if "eyes closed" in name or "closed_eyes" in name or "half_eyes_closed" in name:
                        self._talking_blink_paths.append(p)
                    if has_eyes and not has_mouth:
                        self._talking_eye_only_paths.append(p)
                self._talking_misc_paths = [
                    p for p in talking_frames
                    if p not in self._talking_mouth_paths and p not in self._talking_eye_paths
                ]
                self.mouth_frames = [
                    self._talking_pixmaps[p] for p in self._talking_mouth_paths
                ] if self._talking_mouth_paths else self.frames[:]
                # Build a mouth movement sequence based on names
                closed = []
                partial = []
                open_mouth = []
                for p in self._talking_mouth_paths:
                    name = p.name.lower()
                    if "closed" in name:
                        closed.append(p)
                    elif "partial" in name or "slight" in name:
                        partial.append(p)
                    elif "open" in name or "full" in name or "wide" in name:
                        open_mouth.append(p)
                if closed and partial and open_mouth:
                    # Natural cycle: closed -> partial -> open -> partial -> closed
                    self._mouth_sequence_paths = [
                        closed[0], partial[0], open_mouth[0], partial[0], closed[0]
                    ]
                elif self._talking_mouth_paths:
                    self._mouth_sequence_paths = self._talking_mouth_paths[:]
                frame_names = [f.name for f in talking_frames]
                print(f"✅ Loaded {len(self.frames)} talking frames from 'talking/' directory:")
                for i, name in enumerate(frame_names, 1):
                    print(f"   {i}. {name}")
                print(f"   → Animation will use lip sync if available, else cycle through all {len(self.frames)} frames")
                
                # Warn if thinking.png was found in talking/ directory
                if any(f.name.lower() == "thinking.png" for f in sorted(talking_folder.glob("*.png"))):
                    print(f"   ⚠️  Note: 'thinking.png' found in talking/ directory - it will be excluded from talking animation")
                    print(f"   💡 Consider moving it to 'thinking/' directory for thinking animation")
                else:
                    # Fallback: try old location (main directory)
                    talking_sequence = [
                        "BasePortrait(Eyes Forward, Mouth Closed).png",
                        "Lips Slightly Open.png",
                        "Mouth Fully Open.png",
                    ]
                    for frame_name in talking_sequence:
                        frame_path = frames_folder / frame_name
                        if frame_path.exists():
                            pix = QPixmap(str(frame_path))
                            self.frames.append(pix)
                            self.mouth_frames.append(pix)
            else:
                # Fallback: try old location (main directory)
                talking_sequence = [
                    "BasePortrait(Eyes Forward, Mouth Closed).png",
                    "Lips Slightly Open.png",
                    "Mouth Fully Open.png",
                ]
                for frame_name in talking_sequence:
                    frame_path = frames_folder / frame_name
                    if frame_path.exists():
                        pix = QPixmap(str(frame_path))
                        self.frames.append(pix)
                        self.mouth_frames.append(pix)
            
            # Load thinking animation sequence from thinking/ subdirectory
            self.thinking_frames = []
            if thinking_folder.exists():
                # Prefer MP4/MOV/AVI if available (QtMultimedia)
                if MULTIMEDIA_AVAILABLE:
                    video_candidates = []
                    # Resolve to absolute so path works regardless of cwd
                    frames_resolved = frames_folder.resolve()
                    avatar_root = frames_resolved.parent  # e.g. .../avatar/frames
                    if avatar_root.name == "frames":
                        avatar_root = avatar_root.parent  # e.g. .../avatar
                    persona_name = frames_folder.name  # e.g. kant, tocqueville, weber
                    is_tocqueville = persona_name.lower() == "tocqueville"
                    # All personas: load thinking videos from avatar/videos/<persona_name>/thinking (rotate per session)
                    thinking_video_dirs = [
                        avatar_root / "videos" / persona_name / "thinking",
                        thinking_folder,
                        avatar_root / "videos" / persona_name,
                        avatar_root / "videos",
                    ]
                    for thinking_dir in thinking_video_dirs:
                        if not thinking_dir.exists():
                            continue
                        for ext in ("*.mp4", "*.mov", "*.avi"):
                            video_candidates.extend(sorted(thinking_dir.glob(ext)))
                        if video_candidates:
                            break
                    if video_candidates:
                        # Play all thinking videos in sequence (natural filename order).
                        video_candidates = sorted(video_candidates, key=_natural_video_key)
                        self.thinking_videos = [str(p.resolve()) for p in video_candidates]
                        self.thinking_video = self.thinking_videos[0]
                        self._thinking_video_cycle_index = 0
                        print(f"✅ Loaded {len(self.thinking_videos)} thinking video(s) from:")
                        for i, p in enumerate(self.thinking_videos, 1):
                            print(f"   {i}. {Path(p).parent.name}/{Path(p).name}")
                    else:
                        print(f"⚠️  No thinking videos found for {persona_name} (checked avatar/videos/{persona_name}/thinking etc.).")
                else:
                    # Fallback to GIF
                    if frames_folder.name.lower() != "tocqueville":
                        gif_candidates = sorted(thinking_folder.glob("*.gif"))
                        if gif_candidates:
                            self.thinking_movie = QMovie(str(gif_candidates[0]))
                            print(f"✅ Loaded thinking GIF: {Path(gif_candidates[0]).name}")

                # Load .png files from thinking/ directory
                if frames_folder.name.lower() != "tocqueville":
                    thinking_frames = sorted(thinking_folder.glob("*.png"))
                    # Prefer eye-movement only frames for thinking (applies to all personas)
                    if thinking_frames:
                        eye_only = []
                        for p in thinking_frames:
                            name = p.name.lower()
                            if "looking" in name and "finger" not in name:
                                eye_only.append(p)
                        if eye_only:
                            thinking_frames = eye_only
                            print(f"✅ Using {len(thinking_frames)} eye-movement thinking frames")
                    if thinking_frames:
                        self.thinking_frames = [QPixmap(str(p)) for p in thinking_frames]
                        frame_names = [f.name for f in thinking_frames]
                        print(f"✅ Loaded {len(self.thinking_frames)} thinking frames from 'thinking/' directory:")
                        for i, name in enumerate(frame_names, 1):
                            print(f"   {i}. {name}")
                
                # Also check if thinking.png exists in talking/ directory (fallback)
                if frames_folder.name.lower() != "tocqueville" and not self.thinking_frames and talking_folder.exists():
                    thinking_fallback = talking_folder / "thinking.png"
                    if thinking_fallback.exists():
                        self.thinking_frames = [QPixmap(str(thinking_fallback))]
                        print(f"✅ Loaded thinking frame from 'talking/thinking.png' (fallback)")
                        print(f"   💡 Consider moving it to 'thinking/' directory for better organization")
            
            # If no talking frames found, try fallback
            if not self.frames:
                frame_paths = sorted(frames_folder.glob("*.png"))
                if frame_paths:
                    self.frames = [QPixmap(str(p)) for p in frame_paths]
                    self.mouth_frames = self.frames[:]
                    print(f"✅ Loaded {len(self.frames)} animation frames (fallback)")
            
            # Set idle frame
            if not self.idle_frame:
                if self.frames:
                    self.idle_frame = self.frames[0]
                elif self.thinking_frames:
                    self.idle_frame = self.thinking_frames[0]
                else:
                    print("⚠️  No animation frames found. Creating placeholders...")
                    self._create_placeholder_frames()
                    return
            
            # Set initial display to idle frame
            if self.idle_frame:
                self.label.setPixmap(self.idle_frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        
        def _create_placeholder_frames(self):
            """Create placeholder frames if none exist."""
            # Create a simple placeholder pixmap
            self.frames = []
            
            # Create 8 placeholder frames with different "mouth" states
            for i in range(8):
                pixmap = QPixmap(280, 280)
                pixmap.fill(QColor("#2d3436"))
                
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.Antialiasing)
                
                # Draw face circle
                painter.setBrush(QColor("#636e72"))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(40, 40, 200, 200)
                
                # Draw eyes
                painter.setBrush(QColor("#dfe6e9"))
                painter.drawEllipse(90, 100, 30, 30)
                painter.drawEllipse(160, 100, 30, 30)
                
                # Draw mouth (animated)
                painter.setBrush(QColor("#2d3436"))
                mouth_height = 10 + (i % 4) * 10  # Animate mouth open/close
                painter.drawEllipse(110, 160, 60, mouth_height)
                
                painter.end()
                self.frames.append(pixmap)
            
            self.idle_frame = self.frames[0]
            self.label.setPixmap(self.idle_frame)
            
            print("✅ Created 8 placeholder animation frames")
            print(f"   Add your own frames to: {self.frames_folder}/")
        
        def _on_start_speaking(self, caption_text: str = ""):
            """Called when TTS starts speaking. caption_text is shown as the spoken line."""
            # Cancel any pending stop timer (more speech is coming)
            if self._stop_speaking_timer.isActive():
                self._stop_speaking_timer.stop()
            # Show only the current sentence as a subtitle (movie-style).
            # This keeps 1–2 lines visible instead of long paragraphs.
            if caption_text and hasattr(self, "caption_label"):
                text = caption_text.strip()
                # Split on sentence boundaries and take the last non-empty fragment.
                import re
                parts = re.split(r"([.!?])", text)
                sentence = text
                if parts and len(parts) > 1:
                    # Reconstruct sentences: token + following punctuation
                    sentences = []
                    for i in range(0, len(parts) - 1, 2):
                        s = (parts[i] + parts[i + 1]).strip()
                        if s:
                            sentences.append(s)
                    if sentences:
                        sentence = sentences[-1]
                # Hard cap to avoid three+ lines on small windows.
                max_chars = 140
                if len(sentence) > max_chars:
                    sentence = sentence[-max_chars:]
                self.caption_label.setText(sentence)
            
            self._media_fallback_active = False
            # Speaking overrides thinking state
            self.is_thinking = False
            self.is_speaking = True
            self.current_frame = 0
            self.status_label.setText("🗣️ Speaking...")
            self.status_label.setStyleSheet("""
                QLabel {
                    color: #00cec9;
                    font-size: 14px;
                    font-weight: bold;
                    padding: 8px;
                }
            """)
            # If we have speaking videos and multimedia support, play one video per response (rotate s1, s2, s3, ...)
            # Only start video if not already playing (to avoid restarting on each chunk)
            if MULTIMEDIA_AVAILABLE and self.media_player and self.video_widget and self.speaking_videos:
                # Check if video is already playing (speaking session active)
                if not self._speaking_session_active:
                    # Stop any thinking video before starting speaking video
                    if self.media_player:
                        self.media_player.stop()
                    if self.video_widget:
                        self.video_widget.hide()
                    self.label.show()
                    try:
                        # Reset player so second+ speaking session doesn't show black (Qt/macOS video sink bug)
                        self.media_playlist = None
                        self.media_player.setPlaylist(None)
                        QApplication.processEvents()
                        # Use one video for this response: cycle index (s1, then s2, then s3, ... then s1 again)
                        current_index = self._speaking_video_cycle_index % len(self.speaking_videos)
                        current_video_path = self.speaking_videos[current_index]
                        playlist = QMediaPlaylist()
                        playlist.addMedia(QMediaContent(QUrl.fromLocalFile(current_video_path)))
                        playlist.setPlaybackMode(QMediaPlaylist.Loop)  # Loop this single video for the response
                        # Keep a strong reference; otherwise PyQt may GC the playlist.
                        self.media_playlist = playlist
                        self.media_player.setPlaylist(playlist)
                        self.media_player.setPosition(0)
                        self.label.hide()
                        self.video_widget.show()
                        self.video_widget.repaint()
                        self.media_player.play()
                        self._speaking_session_active = True
                        print(
                            f"🎬 [Speaking] Playing video {current_index + 1}/{len(self.speaking_videos)} (next response will use {((current_index + 1) % len(self.speaking_videos)) + 1})"
                        )
                    except Exception as e:
                        print(f"⚠️  Could not play speaking video(s): {e}")
                        if self.video_widget:
                            self.video_widget.hide()
                        self.label.show()
                else:
                    # Video already playing, just ensure it's visible and looping
                    # Don't stop it - just ensure it's playing and visible
                    if self.media_player.state() != QMediaPlayer.PlayingState:
                        self.media_player.play()
                    if self.video_widget:
                        self.video_widget.show()
                        self.label.hide()
            else:
                # No video support or no videos, use frame animation
                # Stop any thinking video
                if self.media_player:
                    self.media_player.stop()
                if self.video_widget:
                    self.video_widget.hide()
                self.label.show()
            print(f"🎭 [Animation] START - {len(self.frames)} frames available")
        
        def _on_stop_speaking(self):
            """Called when TTS stops speaking."""
            self._media_fallback_active = False
            self.is_speaking = False
            self._speaking_session_active = False
            if hasattr(self, "caption_label"):
                self.caption_label.setText("")
            # Stop any speaking video playback
            if self.media_player:
                self.media_player.stop()
                self.media_playlist = None
            if self.speaking_videos:
                self._speaking_video_cycle_index = (self._speaking_video_cycle_index + 1) % len(self.speaking_videos)
            if self.video_widget:
                self.video_widget.hide()
            self.label.show()
            # In debate (or when flag set), go to thinking for smooth transition; otherwise idle
            if getattr(self, "_transition_to_thinking_after_speak", False):
                self.signals.start_thinking.emit()
                print("🎭 [Animation] STOP - transitioning to thinking")
            else:
                if self.idle_frame:
                    self.label.setPixmap(self.idle_frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.status_label.setText("💭 Idle")
                self.status_label.setStyleSheet("""
                    QLabel {
                        color: #e0e0e0;
                        font-size: 14px;
                        font-weight: bold;
                        padding: 8px;
                    }
                """)
                print("🎭 [Animation] STOP - returning to idle")
        
        def _stop_interrupt_listener(self):
            """Stop the background thread that listens for user speech to interrupt TTS."""
            self._interrupt_listener_stop.set()
            if self._interrupt_listener_thread is not None and self._interrupt_listener_thread.is_alive():
                self._interrupt_listener_thread.join(timeout=0.5)
            self._interrupt_listener_thread = None
            self._interrupt_listener_stop.clear()
        
        def _start_interrupt_listener(self):
            """Start a background thread that sets _interrupt_speaking when user speaks (VAD)."""
            import sounddevice as sd
            import numpy as np
            from src.config import settings
            self._interrupt_speaking = False
            self._interrupt_listener_stop.clear()
            # Faster checks for lower interrupt latency.
            chunk_duration_s = 0.05
            target_vad_rate = 16000
            # Prefer 16kHz for Silero VAD; fallback to device default if stream creation fails.
            sample_rate = target_vad_rate
            try:
                dev_sr = int(sd.query_devices(None, "input").get("default_samplerate", target_vad_rate))
            except Exception:
                dev_sr = target_vad_rate
            chunk_samples = max(256, int(chunk_duration_s * sample_rate))
            # interrupt_sensitivity: 0.0 = very easy to interrupt, 1.0 = strict (fewer false positives)
            sens = getattr(settings, "interrupt_sensitivity", 0.3)
            min_threshold = 0.007 + sens * 0.018
            noise_mult = 1.75 + sens * 1.7
            # Target ~4-5 words before interrupt triggers.
            consecutive_voice_chunks = max(2, int(4 - sens * 2))
            # Keep a short startup guard against speaker bleed.
            grace_chunks = max(3, int(7 - sens * 3))

            # Optional Silero VAD (more robust than raw energy when available).
            vad_model = getattr(self, "_interrupt_vad_model", None)
            torch = None
            if vad_model is None:
                try:
                    from silero_vad import load_silero_vad
                    vad_model = load_silero_vad()
                    self._interrupt_vad_model = vad_model
                except Exception:
                    vad_model = False  # Cache negative result to avoid repeated heavy imports.
                    self._interrupt_vad_model = False
            if vad_model:
                try:
                    import torch as _torch
                    torch = _torch
                except Exception:
                    torch = None

            def _resample_to_16k(chunk_arr: np.ndarray, src_rate: int) -> np.ndarray:
                if src_rate == target_vad_rate:
                    return chunk_arr
                if chunk_arr.size <= 1:
                    return chunk_arr
                duration = chunk_arr.size / float(src_rate)
                out_len = max(1, int(duration * target_vad_rate))
                in_x = np.linspace(0.0, 1.0, num=chunk_arr.size, dtype=np.float32)
                out_x = np.linspace(0.0, 1.0, num=out_len, dtype=np.float32)
                return np.interp(out_x, in_x, chunk_arr).astype(np.float32)
            
            def _listen():
                try:
                    voice_count = 0
                    chunks_after_grace = 0
                    noise_floor = 0.0
                    alpha = 0.10
                    stream = None
                    active_sr = sample_rate
                    # Attempt 16k first; fallback to device sample rate for compatibility.
                    try:
                        stream = sd.InputStream(
                            samplerate=sample_rate,
                            channels=1,
                            dtype="float32",
                            blocksize=chunk_samples,
                        )
                        stream.start()
                    except Exception:
                        active_sr = dev_sr
                        chunk_samples_fallback = max(256, int(chunk_duration_s * active_sr))
                        stream = sd.InputStream(
                            samplerate=active_sr,
                            channels=1,
                            dtype="float32",
                            blocksize=chunk_samples_fallback,
                        )
                        stream.start()
                        if getattr(settings, "interrupt_debug", False) or settings.debug:
                            print(f"🎤 Interrupt listener using fallback sample rate: {active_sr}")

                    with stream:
                        if getattr(settings, "interrupt_debug", False) or settings.debug:
                            print("🎤 Interrupt listener started (speak to stop avatar)")
                        while not self._interrupt_listener_stop.is_set():
                            # Read current stream blocksize each loop.
                            read_n = chunk_samples if active_sr == sample_rate else max(256, int(chunk_duration_s * active_sr))
                            chunk, _ = stream.read(read_n)
                            if self._interrupt_listener_stop.is_set():
                                break
                            chunks_after_grace += 1
                            if chunks_after_grace <= grace_chunks:
                                voice_count = 0
                                continue
                            chunk_flat = chunk.astype(np.float32).flatten()
                            rms = float(np.sqrt(np.mean(chunk_flat.astype(np.float64) ** 2)))
                            if noise_floor == 0.0:
                                noise_floor = rms
                            else:
                                noise_floor = (1.0 - alpha) * noise_floor + alpha * rms

                            speech_detected = False
                            if vad_model is not None and torch is not None:
                                try:
                                    vad_in = _resample_to_16k(chunk_flat, active_sr)
                                    speech_prob = float(vad_model(torch.from_numpy(vad_in), target_vad_rate))
                                    # VAD alone is not enough; also gate on energy above noise
                                    # to avoid interrupting on avatar's own speaker bleed.
                                    vad_hit = speech_prob >= 0.45
                                    vad_energy_gate = rms > max(min_threshold * 1.2, noise_floor * (1.2 + sens * 0.75))
                                    speech_detected = vad_hit and vad_energy_gate
                                except Exception:
                                    speech_detected = False

                            if not speech_detected:
                                energy_threshold = max(min_threshold, noise_floor * noise_mult)
                                speech_detected = rms > energy_threshold

                            if speech_detected:
                                voice_count += 1
                                if voice_count >= consecutive_voice_chunks:
                                    self._interrupt_speaking = True
                                    if getattr(settings, "interrupt_debug", False) or settings.debug:
                                        print("⏹️  Interrupt triggered (user spoke)")
                                    break
                            else:
                                voice_count = 0
                except Exception as e:
                    try:
                        print(f"⚠️  Interrupt listener unavailable (mic may be in use elsewhere): {e}")
                    except Exception:
                        pass
            
            self._interrupt_listener_thread = threading.Thread(target=_listen, daemon=True)
            self._interrupt_listener_thread.start()
        
        def _on_start_thinking(self):
            """Called when avatar starts thinking (retrieving/processing)."""
            is_tocqueville = self.frames_folder.name.lower() == "tocqueville"
            self._media_fallback_active = False
            # Thinking should not show lip movement
            self.is_speaking = False
            self._lip_sync_data = None
            self.is_thinking = True
            self.current_frame = 0
            self.status_label.setText("🤔 Thinking...")
            self.status_label.setStyleSheet("""
                QLabel {
                    color: #fdcb6e;
                    font-size: 14px;
                    font-weight: bold;
                    padding: 8px;
                }
            """)
            
            # Handle MP4 video(s) - one video per thinking session (rotate thinking1, thinking2, ... then s1 again)
            if self.thinking_videos and self.media_player and self.video_widget:
                try:
                    self.media_player.stop()
                    self.media_playlist = None
                    self.media_player.setPlaylist(None)
                    QApplication.processEvents()
                    current_index = self._thinking_video_cycle_index % len(self.thinking_videos)
                    current_video_path = self.thinking_videos[current_index]
                    playlist = QMediaPlaylist()
                    playlist.addMedia(QMediaContent(QUrl.fromLocalFile(current_video_path)))
                    playlist.setPlaybackMode(QMediaPlaylist.Loop)
                    # Keep a strong reference; otherwise PyQt may GC the playlist.
                    self.media_playlist = playlist
                    self.media_player.setPlaylist(playlist)
                    self.media_player.setPosition(0)  # Start from beginning
                    self.label.hide()
                    self.video_widget.show()
                    self.video_widget.repaint()
                    self.media_player.play()
                    print(
                        f"🎬 [Thinking] Playing video {current_index + 1}/{len(self.thinking_videos)} (next thinking will use {((current_index + 1) % len(self.thinking_videos)) + 1})"
                    )
                except Exception as e:
                    print(f"⚠️  Could not play thinking video: {e}")
                    self.video_widget.hide()
                    self.label.show()
                    # Tocqueville is strict video-only; other personas may fall back.
                    self.thinking_video = None
                    if not is_tocqueville and self.thinking_frames:
                        print(f"🎬 [Thinking] Using {len(self.thinking_frames)} thinking frames (fallback)")
            # Handle GIF animation
            elif self.thinking_movie and not is_tocqueville:
                try:
                    self.label.setMovie(self.thinking_movie)
                    self.thinking_movie.start()
                    print(f"🎬 [Thinking] Playing GIF animation")
                except Exception as e:
                    print(f"⚠️  Could not play thinking GIF: {e}")
                    # Fallback to frame animation if GIF fails
                    self.thinking_movie = None
                    if self.thinking_frames:
                        print(f"🎬 [Thinking] Using {len(self.thinking_frames)} thinking frames (fallback)")
            # Handle frame-by-frame animation
            elif self.thinking_frames and not is_tocqueville:
                self.label.show()
                if self.video_widget:
                    self.video_widget.hide()
                print(f"🎬 [Thinking] Using {len(self.thinking_frames)} thinking frames")
            else:
                print("⚠️  No thinking animation available")
        
        def _on_stop_thinking(self):
            """Called when avatar stops thinking."""
            self._media_fallback_active = False
            self.is_thinking = False
            self.current_frame = 0
            
            # Stop video playback
            if self.media_player:
                self.media_player.stop()
                self.media_playlist = None
            if self.thinking_videos:
                self._thinking_video_cycle_index = (self._thinking_video_cycle_index + 1) % len(self.thinking_videos)
            if self.video_widget:
                self.video_widget.hide()
            
            # Stop GIF animation
            if self.thinking_movie:
                self.thinking_movie.stop()
                self.label.setMovie(None)
            
            # Show label again
            self.label.show()
            
            # Return to idle frame
            if self.idle_frame:
                self.label.setPixmap(self.idle_frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            
            self.status_label.setText("💭 Idle")
            self.status_label.setStyleSheet("""
                QLabel {
                    color: #e0e0e0;
                    font-size: 14px;
                    font-weight: bold;
                    padding: 8px;
                }
            """)
            print("💭 [Thinking] STOP - returning to idle")

        def _on_media_error(self, *_):
            """Handle Qt media playback errors and gracefully fallback to frames."""
            if self._media_fallback_active:
                return
            self._media_fallback_active = True
            err = self.media_player.error() if self.media_player else None
            err_str = self.media_player.errorString() if self.media_player else "Unknown media error"
            current = None
            if self.media_player and self.media_player.currentMedia():
                try:
                    current = self.media_player.currentMedia().canonicalUrl().toString()
                except Exception:
                    current = None
            print(f"⚠️  Media playback error ({err}): {err_str}")
            if current:
                print(f"   media: {current}")
            if self.media_player:
                self.media_player.stop()
                self.media_playlist = None
            if self.video_widget:
                self.video_widget.hide()
            self.label.show()
            # Keep state the same but rely on update_frame PNG fallback
            # speaking -> frame-based mouth animation
            # thinking -> thinking_frames animation

        def _on_media_status_changed(self, status):
            """Handle invalid media status and fallback from black video output."""
            if status == QMediaPlayer.InvalidMedia:
                self._on_media_error()
                return
            # Self-heal occasional QtMultimedia stalls/freezes on stitched MP4s.
            # For sequential playlists, do NOT intercept EndOfMedia (Qt should advance next item).
            if (
                self.is_thinking
                and self.media_player
                and self.thinking_videos
                and status == QMediaPlayer.StalledMedia
            ):
                try:
                    if self.media_player.state() != QMediaPlayer.PlayingState:
                        self.media_player.setPosition(0)
                        self.media_player.play()
                        print("🔁 [Thinking] Media stalled/end reached; restarted playback")
                except Exception:
                    pass
        
        def _init_tts(self):
            """Initialize TTS engine on main thread."""
            import tempfile

            self._tts_provider = (settings.tts_provider or "piper").lower()
            self._tts_engine = None
            self._tts_engine_fallback = None
            self._tts_voice_id = None
            self._piper_voice_cache = {}
            self._tts_temp_dir = tempfile.mkdtemp(prefix=f"{self._tts_provider}_tts_")

            # Always try to keep pyttsx3 as a fallback if available.
            try:
                import pyttsx3
                self._tts_engine_fallback = pyttsx3.init()
                self._tts_engine_fallback.setProperty('rate', 210)
                self._tts_engine_fallback.setProperty('volume', 0.9)
            except Exception:
                self._tts_engine_fallback = None

            if self._tts_provider == "vapi":
                if settings.vapi_private_key:
                    print("✅ Vapi TTS selected")
                else:
                    print("⚠️  Vapi selected but VAPI_PRIVATE_KEY is missing; using pyttsx3 fallback")
                    self._tts_provider = "pyttsx3"
                return

            if self._tts_provider == "pyttsx3":
                if self._tts_engine_fallback:
                    print("✅ pyttsx3 TTS selected")
                else:
                    print("⚠️  pyttsx3 not available")
                return

            # Default provider: piper
            try:
                voice_name = settings.piper_voice
                if self._load_piper_voice(voice_name):
                    print(f"✅ Piper TTS initialized with voice: {self._tts_voice_id}")
                else:
                    fallback_voice = "en_US-ryan-high"
                    if voice_name != fallback_voice and self._load_piper_voice(fallback_voice):
                        print(f"⚠️  Piper voice '{voice_name}' unavailable; using fallback: {fallback_voice}")
                    else:
                        print("⚠️  Could not load Piper voice, using pyttsx3 fallback")
            except ImportError:
                print("⚠️  Piper TTS not installed; using pyttsx3 fallback")
                print("   Install with: pip install piper-tts")
            except Exception as e:
                print(f"⚠️  TTS init error: {e}")

        def _load_piper_voice(self, voice_name: str) -> bool:
            """Load a Piper voice model into cache and set it active."""
            if not voice_name:
                return False
            try:
                if voice_name in self._piper_voice_cache:
                    self._tts_engine = self._piper_voice_cache[voice_name]
                    self._tts_voice_id = voice_name
                    return True

                from piper import PiperVoice
                from piper.download_voices import download_voice

                model_dir = Path("models/piper")
                model_dir.mkdir(parents=True, exist_ok=True)
                model_path = model_dir / f"{voice_name}.onnx"

                if not model_path.exists():
                    try:
                        download_voice(voice_name, model_dir)
                    except Exception as download_err:
                        print(f"⚠️  Piper download failed for {voice_name}: {download_err}")
                        return False

                if not model_path.exists():
                    return False

                loaded = PiperVoice.load(str(model_path))
                self._piper_voice_cache[voice_name] = loaded
                self._tts_engine = loaded
                self._tts_voice_id = voice_name
                return True
            except Exception as load_err:
                print(f"⚠️  Piper load failed for {voice_name}: {load_err}")
                return False
        
        def _on_speak_text(self, text: str, voice_id: str):
            """Speak text on main thread using Piper TTS (with Rhubarb lip sync support)."""
            import time
            import os
            import tempfile
            import sounddevice as sd
            import soundfile as sf
            import numpy as np
            
            tts_provider = getattr(self, "_tts_provider", "piper")
            # Try configured provider first, then fallback to pyttsx3
            tts_engine = self._tts_engine if hasattr(self, '_tts_engine') and self._tts_engine else None
            tts_fallback = self._tts_engine_fallback if hasattr(self, '_tts_engine_fallback') and self._tts_engine_fallback else None
            # If a specific voice_id is provided and we are not using Piper,
            # prefer pyttsx3 explicit voice selection.
            if voice_id and tts_provider != "piper" and tts_fallback:
                tts_engine = None
            
            if not tts_engine and not tts_fallback:
                print("⚠️  TTS engine not available")
                self._speaking_complete.set()
                return
            
            self._interrupt_speaking = False
            self._speaking_was_interrupted = False
            start_time = time.time()  # Track start time for duration calculation
            
            try:
                print(f"🔊 [TTS-Main] Speaking: '{text[:50]}...' " if len(text) > 50 else f"🔊 [TTS-Main] Speaking: '{text}'")
                
                def _start_speaking_visuals():
                    # Reuse unified speaking start logic so MP4 speaking videos can play
                    self._on_start_speaking(caption_text=text or "")
                    self._talk_frame_counter = 0
                    self._next_expression_at = random.randint(
                        max(12, int(self.fps * 1.5)),
                        max(20, int(self.fps * 2.5)),
                    )
                    # Update blink schedule based on words spoken
                    words = [w for w in text.split() if w.strip()]
                    self._blink_words_since += len(words)
                    if self._blink_words_since >= self._next_blink_at:
                        self._blink_until_time = time.time() + 0.12  # short blink
                        self._blink_words_since = 0
                        self._next_blink_at = random.randint(8, 10)

                def _prepare_audio_for_playback(audio_data, sample_rate: int):
                    """
                    Smooth playback to reduce crackling and clicks.
                    - Convert to float32, normalize, soft-clip to avoid distortion
                    - 30ms fade-in/fade-out at chunk boundaries
                    - Tiny silence pad at start/end to avoid boundary pops
                    """
                    if audio_data is None or (hasattr(audio_data, 'size') and audio_data.size == 0):
                        return audio_data
                    data = np.asarray(audio_data, dtype=np.float32)
                    if data.ndim == 2 and data.shape[1] == 1:
                        data = data[:, 0]

                    # Normalize int16-scale to float
                    peak = float(np.max(np.abs(data))) if data.size else 0.0
                    if peak > 1.2:
                        data = data / 32768.0
                    # Soft limit to prevent clipping crackle (scale to 0.95 max)
                    peak = float(np.max(np.abs(data))) if data.size else 0.0
                    if peak > 0.95:
                        data = data * (0.95 / peak)
                    data = np.clip(data, -0.99, 0.99).astype(np.float32)

                    # Fade length in samples: 30ms for smoother boundaries
                    fade_len = max(64, int(0.03 * sample_rate))
                    n = data.shape[0]
                    if n <= fade_len * 2:
                        return data

                    # Ramp up from 0 to 1 over fade_len samples, down at end
                    ramp_up = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
                    ramp_down = np.linspace(1.0, 0.0, fade_len, dtype=np.float32)
                    if data.ndim == 1:
                        data[:fade_len] *= ramp_up
                        data[-fade_len:] *= ramp_down
                    else:
                        data[:fade_len, :] *= ramp_up[:, None]
                        data[-fade_len:, :] *= ramp_down[:, None]
                    return data
                
                if tts_provider == "vapi":
                    temp_audio = tempfile.NamedTemporaryFile(delete=False, suffix='.wav', dir=self._tts_temp_dir)
                    temp_audio_path = temp_audio.name
                    temp_audio.close()

                    from src.tts.vapi_client import synthesize_speech_wav
                    synthesize_speech_wav(text, temp_audio_path, voice_id=voice_id if voice_id else None)

                    if settings.enable_lip_sync:
                        try:
                            from src.lip_sync import generate_lip_sync
                            lip_sync_data = generate_lip_sync(temp_audio_path)
                            self._lip_sync_data = lip_sync_data if lip_sync_data else None
                        except Exception as e:
                            print(f"⚠️  Lip sync error: {e}")
                            self._lip_sync_data = None
                    else:
                        self._lip_sync_data = None

                    audio_data, sample_rate = sf.read(temp_audio_path)
                    audio_data = _prepare_audio_for_playback(audio_data, sample_rate)
                    _start_speaking_visuals()
                    self._lip_sync_start_time = time.time()
                    if getattr(self, "_allow_speaking_interrupt", False):
                        self._stop_interrupt_listener()
                        self._start_interrupt_listener()
                    sd.play(audio_data, sample_rate, blocksize=2048)
                    while sd.get_stream().active:
                        if getattr(self, "_allow_speaking_interrupt", False) and getattr(self, "_interrupt_speaking", False):
                            self._speaking_was_interrupted = True
                            sd.stop()
                            break
                        QApplication.processEvents()
                        time.sleep(0.01)
                    if getattr(self, "_allow_speaking_interrupt", False):
                        self._stop_interrupt_listener()
                    sd.wait()
                    try:
                        os.unlink(temp_audio_path)
                    except Exception:
                        pass

                elif tts_engine:
                    # Use Piper TTS (high-quality neural TTS)
                    if tts_provider == "piper" and voice_id and voice_id != getattr(self, "_tts_voice_id", None):
                        if self._load_piper_voice(voice_id):
                            tts_engine = self._tts_engine
                            print(f"✅ Piper switched to voice: {voice_id}")
                        else:
                            print(f"⚠️  Piper voice not found: {voice_id}. Keeping current voice: {self._tts_voice_id}")

                    # Generate audio file for playback and lip sync
                    temp_audio = tempfile.NamedTemporaryFile(delete=False, suffix='.wav', dir=self._tts_temp_dir)
                    temp_audio_path = temp_audio.name
                    temp_audio.close()
                    
                    # Synthesize speech using Piper.
                    # Newer piper returns AudioChunk objects; older versions may return raw bytes.
                    import wave
                    with wave.open(temp_audio_path, "wb") as wav_file:
                        try:
                            tts_engine.synthesize_wav(text, wav_file)
                        except Exception:
                            # Compatibility fallback for versions where synthesize_wav
                            # is unavailable or fails unexpectedly.
                            for chunk in tts_engine.synthesize(text):
                                if isinstance(chunk, (bytes, bytearray)):
                                    wav_file.writeframes(bytes(chunk))
                                elif hasattr(chunk, "audio_int16_bytes"):
                                    wav_file.writeframes(chunk.audio_int16_bytes)
                                elif hasattr(chunk, "audio_int16_array"):
                                    wav_file.writeframes(chunk.audio_int16_array.tobytes())
                                else:
                                    raise TypeError(f"Unsupported Piper chunk type: {type(chunk)}")
                    
                    # Generate lip sync data if enabled (before playback)
                    if settings.enable_lip_sync:
                        try:
                            from src.lip_sync import generate_lip_sync
                            lip_sync_data = generate_lip_sync(temp_audio_path)
                            if lip_sync_data:
                                self._lip_sync_data = lip_sync_data
                                print("✅ Lip sync data generated")
                            else:
                                self._lip_sync_data = None
                        except Exception as e:
                            print(f"⚠️  Lip sync error: {e}")
                            self._lip_sync_data = None
                    else:
                        self._lip_sync_data = None
                    
                    # Load and play audio
                    audio_data, sample_rate = sf.read(temp_audio_path)
                    audio_data = _prepare_audio_for_playback(audio_data, sample_rate)
                    
                    # Start visuals right before audio playback
                    _start_speaking_visuals()
                    self._lip_sync_start_time = time.time()
                    
                    if getattr(self, "_allow_speaking_interrupt", False):
                        self._stop_interrupt_listener()
                        self._start_interrupt_listener()
                    # Play audio with stable blocksize to reduce buffer glitches
                    sd.play(audio_data, sample_rate, blocksize=2048)
                    
                    # Process Qt events while playing; stop if user starts speaking
                    while sd.get_stream().active:
                        if getattr(self, "_allow_speaking_interrupt", False) and getattr(self, "_interrupt_speaking", False):
                            self._speaking_was_interrupted = True
                            sd.stop()
                            break
                        QApplication.processEvents()
                        time.sleep(0.01)  # Small sleep to prevent CPU spinning
                    if getattr(self, "_allow_speaking_interrupt", False):
                        self._stop_interrupt_listener()
                    
                    sd.wait()  # Wait for playback to finish
                    
                    # Clean up temp file (after lip sync processing)
                    try:
                        os.unlink(temp_audio_path)
                    except:
                        pass
                    
                elif tts_fallback:
                    # Fallback to pyttsx3
                    with _pyttsx3_fallback_lock:
                        if voice_id:
                            try:
                                tts_fallback.setProperty('voice', voice_id)
                            except Exception:
                                pass
                        # Reset stale state from any prior interrupted loop.
                        try:
                            tts_fallback.endLoop()
                        except Exception:
                            pass
                        try:
                            tts_fallback.stop()
                        except Exception:
                            pass
                        tts_fallback.say(text)
                        # Start visuals right before playback
                        _start_speaking_visuals()
                        self._lip_sync_data = None

                        loop_started = False
                        try:
                            tts_fallback.startLoop(False)
                            loop_started = True
                        except RuntimeError as e:
                            # Recover from occasional internal state mismatch.
                            if "already started" in str(e).lower():
                                loop_started = True
                            else:
                                raise

                        try:
                            if loop_started:
                                while True:
                                    try:
                                        if not tts_fallback.isBusy():
                                            break
                                        tts_fallback.iterate()
                                    except RuntimeError:
                                        break
                                    QApplication.processEvents()
                                    time.sleep(0.01)
                        finally:
                            try:
                                tts_fallback.endLoop()
                            except Exception:
                                pass
                
                elapsed = time.time() - start_time
                print(f"🔊 [TTS-Main] Done in {elapsed:.2f}s")
                
                # Short delay before stopping so next chunk can cancel and continue seamlessly
                # If another chunk comes within this window, it cancels the timer (no visible gap)
                # Caller signals stop when response is complete (no delay/timer)
                
            except Exception as e:
                print(f"❌ TTS error: {e}")
                import traceback
                traceback.print_exc()
                self.is_speaking = False
            finally:
                # Signal completion to waiting thread
                self._speaking_complete.set()
        
        def update_frame(self):
            """Update animation frame (called by timer). Cycles through ALL frames."""
            if self.is_speaking and self.frames:
                self._talk_frame_counter += 1
                def _normalize_name(value: str) -> str:
                    return value.lower().replace(" ", "_").replace("-", "_")

                def _select_talking_frame(frame_key: Optional[str], prefer_closed: bool):
                    if not getattr(self, "_frame_paths", None):
                        return None
                    # Build matching keys for looser mouth matching
                    keys = []
                    if frame_key:
                        keys.append(frame_key)
                        keys.append(_normalize_name(frame_key))
                        if "open" in frame_key:
                            keys.extend(["mouth_open", "partial_open_mouth", "full_mouth_open"])
                        if "partial" in frame_key:
                            keys.extend(["partial_open_mouth", "mouth_open"])
                        if "closed" in frame_key:
                            keys.extend(["mouth_closed", "closed"])
                    # Split into eye-closed vs eye-open candidates
                    closed = []
                    open_eyes = []
                    for p in self._frame_paths:
                        name = p.name.lower()
                        name_norm = _normalize_name(name)
                        if keys:
                            if not any(k in name or k in name_norm for k in keys):
                                continue
                        if "eyes closed" in name or "closed_eyes" in name or "half_eyes_closed" in name:
                            closed.append(p)
                        else:
                            open_eyes.append(p)
                    if prefer_closed and closed:
                        return closed[0]
                    if not prefer_closed and open_eyes:
                        return open_eyes[0]
                    # Fallbacks
                    if open_eyes:
                        return open_eyes[0]
                    if closed:
                        return closed[0]
                    # Last resort: any mouth/lips frame
                    for p in self._frame_paths:
                        name = p.name.lower()
                        if "mouth" in name or "lips" in name:
                            return p
                    return None

                def _pick_expression_frame():
                    if self._talking_eye_only_paths:
                        p = self._talking_eye_only_paths[self._eye_index % len(self._talking_eye_only_paths)]
                        self._eye_index += 1
                        return p
                    if self._talking_eye_paths:
                        p = self._talking_eye_paths[self._eye_index % len(self._talking_eye_paths)]
                        self._eye_index += 1
                        return p
                    if self._talking_misc_paths:
                        p = self._talking_misc_paths[self._misc_index % len(self._talking_misc_paths)]
                        self._misc_index += 1
                        return p
                    return None

                should_blink = time.time() < self._blink_until_time
                expression_due = self._talk_frame_counter >= self._next_expression_at

                # Occasional eye/expression frame for natural talking
                if expression_due:
                    expr_path = _pick_expression_frame()
                    if expr_path and expr_path in self._talking_pixmaps:
                        frame = self._talking_pixmaps[expr_path]
                        self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                        self._talk_frame_counter = 0
                        self._next_expression_at = random.randint(
                            max(12, int(self.fps * 1.5)),
                            max(20, int(self.fps * 2.5)),
                        )
                        return
                # Talking animation - prefer lip sync if available
                if self._lip_sync_data and getattr(self, "_frame_paths", None):
                    try:
                        from src.lip_sync import get_mouth_shape_at_time, map_mouth_shape_to_frame
                        elapsed = time.time() - self._lip_sync_start_time
                        mouth_shape = get_mouth_shape_at_time(self._lip_sync_data, elapsed)
                        frame_key = map_mouth_shape_to_frame(mouth_shape)
                        matched = _select_talking_frame(frame_key, should_blink)
                        if matched:
                            frame = self._talking_pixmaps.get(matched) or QPixmap(str(matched))
                            self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                        else:
                            # Fallback to cycling if no match
                            frame = self.frames[self.current_frame]
                            self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                            self.current_frame = (self.current_frame + 1) % len(self.frames)
                    except Exception:
                        # Fallback to cycling on any lip sync error
                        frame = self.frames[self.current_frame]
                        self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                        self.current_frame = (self.current_frame + 1) % len(self.frames)
                else:
                    # Talking animation without lip sync: cycle mouth frames
                    frames = self.mouth_frames if getattr(self, "mouth_frames", None) else self.frames
                    if self._mouth_sequence_paths and self._talking_pixmaps:
                        seq = self._mouth_sequence_paths
                        p = seq[self.current_frame % len(seq)]
                        frame = self._talking_pixmaps.get(p)
                        if frame:
                            self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                            self.current_frame = (self.current_frame + 1) % len(seq)
                            return
                    if frames:
                        frame = frames[self.current_frame % len(frames)]
                        self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                        self.current_frame = (self.current_frame + 1) % len(frames)
                    else:
                        frame = self.frames[self.current_frame]
                        self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                        self.current_frame = (self.current_frame + 1) % len(self.frames)
            elif self.is_thinking:
                # Thinking animation - video/GIF handled separately, frames handled here
                if self.thinking_frames:
                    # Frame-by-frame animation (slower)
                    self._thinking_frame_counter += 1
                    if self._thinking_frame_counter % self._thinking_frame_step == 0:
                        frame = self.thinking_frames[self.current_frame]
                        self.label.setPixmap(frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                        self.current_frame = (self.current_frame + 1) % len(self.thinking_frames)
                # Note: Video and GIF are handled in _on_start_thinking, not here
            elif not self.is_speaking and not self.is_thinking and self.idle_frame:
                # Idle state
                self.label.setPixmap(self.idle_frame.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.current_frame = 0
        
        def start_speaking(self):
            """Thread-safe method to start speaking animation."""
            self.signals.start_speaking.emit()
        
        def stop_speaking(self):
            """Thread-safe method to stop speaking animation."""
            self.signals.stop_speaking.emit()
        
        def start_thinking(self):
            """Thread-safe method to start thinking animation."""
            self.signals.start_thinking.emit()
        
        def stop_thinking(self):
            """Thread-safe method to stop thinking animation."""
            self.signals.stop_thinking.emit()


# Global reference to avatar window and signals (only if PyQt5 available)
_avatar_window: Optional[AvatarWindow] = None
_avatar_signals: Optional[AvatarSignals] = None
_app: Optional[QApplication] = None


def get_avatar_signals() -> Optional[AvatarSignals]:
    """Get the global avatar signals for controlling animation."""
    return _avatar_signals


def launch_avatar_window(frames_folder: str = "avatar/frames", fps: int = 10) -> Optional[AvatarWindow]:
    """
    Launch the avatar window (blocking - run in separate thread).
    
    Args:
        frames_folder: Path to folder containing animation frames (*.png)
        fps: Animation frames per second
        
    Returns:
        AvatarWindow instance
    """
    global _avatar_window, _avatar_signals, _app
    
    if not PYQT5_AVAILABLE:
        print("❌ PyQt5 not available. Avatar window disabled.")
        return None
    
    _app = QApplication(sys.argv)
    _avatar_window = AvatarWindow(frames_folder, fps)
    _avatar_signals = _avatar_window.signals
    
    _avatar_window.show()
    _app.exec_()
    
    return _avatar_window


def start_avatar_thread(frames_folder: str = "avatar/frames", fps: int = 10) -> Optional[threading.Thread]:
    """
    DEPRECATED: On macOS, PyQt5 must run on main thread.
    Use run_with_avatar() instead which runs voice loop in background.
    """
    print("⚠️  Cannot run PyQt5 in background thread on macOS.")
    print("   Use run_with_avatar() to run avatar on main thread.")
    return None


# Convenience functions for TTS integration
def avatar_start_speaking():
    """Signal avatar to start speaking animation (thread-safe)."""
    if _avatar_signals:
        _avatar_signals.start_speaking.emit()


def avatar_stop_speaking():
    """Signal avatar to stop speaking animation (thread-safe)."""
    if _avatar_signals:
        _avatar_signals.stop_speaking.emit()


def avatar_speak_text(text: str, voice_id: str = ""):
    """
    Speak text using main-thread TTS (required for macOS).
    
    This function blocks until speech is complete.
    Animation is handled automatically.
    
    Args:
        text: Text to speak
        voice_id: Optional voice ID to use
    """
    global _avatar_window
    
    if _avatar_window:
        # Clear the completion flag
        _avatar_window._speaking_complete.clear()
        # Emit signal to main thread
        _avatar_signals.speak_text.emit(text, voice_id)
        # Wait for completion (with timeout to prevent deadlock)
        _avatar_window._speaking_complete.wait(timeout=60)
    else:
        # Fallback: try to speak without avatar
        try:
            from src.tts.synthesizer import speak_text
            speak_text(text, voice_id=voice_id if voice_id else None)
        except Exception as e:
            print(f"⚠️  TTS fallback error: {e}")


def run_with_avatar(voice_loop_func, frames_folder: str = "avatar/frames", fps: int = 10):
    """
    Run the avatar window on main thread with voice loop in background.
    
    This is required on macOS where PyQt5 must run on the main thread.
    
    Args:
        voice_loop_func: Function to run voice interaction loop (will run in background thread)
        frames_folder: Path to folder containing animation frames
        fps: Animation frames per second
    """
    global _avatar_window, _avatar_signals, _app
    
    if not PYQT5_AVAILABLE:
        print("❌ PyQt5 not available. Running voice loop without avatar.")
        voice_loop_func()
        return
    
    # Create app on main thread
    _app = QApplication(sys.argv)
    _avatar_window = AvatarWindow(frames_folder, fps)
    _avatar_signals = _avatar_window.signals
    
    # Start voice loop in background thread
    voice_thread = threading.Thread(target=voice_loop_func, daemon=True)
    voice_thread.start()
    
    # Show window and run Qt event loop on main thread
    _avatar_window.show()
    print("✅ Avatar window running on main thread")
    
    try:
        _app.exec_()
    except KeyboardInterrupt:
        print("\n👋 Closing avatar window...")


def run_with_multiple_avatars(avatar_configs: list, shared_voice_loop_func):
    """
    Run multiple avatar windows simultaneously on main thread.
    
    Args:
        avatar_configs: List of dicts with keys:
            - persona_key: str (e.g., "tocqueville", "kant")
            - frames_folder: str (optional, defaults to "avatar/frames")
            - fps: int (optional, defaults to 10)
            - window_position: tuple (x, y) for window position
        shared_voice_loop_func: Function that handles voice interaction for all avatars
    """
    global _app
    
    if not PYQT5_AVAILABLE:
        print("❌ PyQt5 not available. Running voice loop without avatars.")
        shared_voice_loop_func()
        return
    
    # Create app on main thread (shared for all windows)
    _app = QApplication(sys.argv)
    
    # Create all avatar windows
    avatar_windows = []
    for i, config in enumerate(avatar_configs):
        persona_key = config.get("persona_key", "tocqueville")
        frames_folder = config.get("frames_folder", "avatar/frames")
        fps = config.get("fps", 10)
        window_position = config.get("window_position", (i * 350, 100))
        
        from src.rag.prompts import PERSONAS
        persona_name = PERSONAS.get(persona_key, {}).get("name", "Philosophy Avatar")
        
        avatar_window = AvatarWindow(
            frames_folder=frames_folder,
            fps=fps,
            persona_name=persona_name,
            window_position=window_position
        )
        avatar_windows.append({
            "window": avatar_window,
            "persona_key": persona_key,
            "signals": avatar_window.signals
        })
        avatar_window.show()
        print(f"✅ Avatar window for {persona_name} created at position {window_position}")
    
    # Start shared voice loop in background thread
    voice_thread = threading.Thread(target=shared_voice_loop_func, daemon=True, args=(avatar_windows,))
    voice_thread.start()
    
    print(f"✅ {len(avatar_windows)} avatar windows running on main thread")
    
    try:
        _app.exec_()
    except KeyboardInterrupt:
        print("\n👋 Closing avatar windows...")


if __name__ == "__main__":
    # Test the avatar window
    print("🎭 Testing Avatar Window...")
    print("   Press Ctrl+C to exit")
    
    launch_avatar_window()
