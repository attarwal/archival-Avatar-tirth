"""
Avatar Window Component - PyQt5 animated avatar that syncs with TTS.

Shows idle image when not speaking, animated frames when speaking.
"""

import sys
import glob
import threading
import time
import random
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
            self.thinking_videos = []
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
            
            # Track speaking session to avoid restarting video on each chunk
            self._speaking_session_active = False
            self._stop_speaking_timer = QTimer()
            self._stop_speaking_timer.setSingleShot(True)
            self._stop_speaking_timer.timeout.connect(self._on_stop_speaking)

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
            
            # Set initial size and position
            self.resize(320, 400)
            if window_position:
                self.move(window_position[0], window_position[1])
        
        def _load_frames(self):
            """Load animation frames from folder with subdirectories support."""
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
                    # If you have a compiled \"full\" clip, prefer only that one.
                    if video_candidates:
                        full_only = [
                            p for p in video_candidates
                            if "full" in p.name.lower()
                        ]
                        if full_only:
                            video_candidates = full_only
                    if video_candidates:
                        self.speaking_videos = [str(p.resolve()) for p in video_candidates]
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
                    # Also look under avatar/videos for this persona
                    avatar_root = frames_folder.parent  # e.g. avatar/frames
                    if avatar_root.name == "frames":
                        avatar_root = avatar_root.parent  # e.g. avatar/
                    persona_name = frames_folder.name  # e.g. kant, tocqueville
                    candidate_dirs = [
                        thinking_folder,
                        avatar_root / "videos" / persona_name / "thinking",
                        avatar_root / "videos" / persona_name,
                        avatar_root / "videos",
                    ]
                    for base in candidate_dirs:
                        if not base.exists():
                            continue
                        for ext in ("*.mp4", "*.mov", "*.avi"):
                            video_candidates.extend(sorted(base.glob(ext)))
                    # If you have a compiled \"full\" clip, prefer only that one.
                    if video_candidates:
                        full_only = [
                            p for p in video_candidates
                            if "full" in p.name.lower()
                        ]
                        if full_only:
                            video_candidates = full_only
                    if video_candidates:
                        self.thinking_videos = [str(p.resolve()) for p in video_candidates]
                        self.thinking_video = self.thinking_videos[0]
                        print(f"✅ Loaded {len(self.thinking_videos)} thinking video(s) from:")
                        for i, p in enumerate(self.thinking_videos, 1):
                            print(f"   {i}. {Path(p).parent.name}/{Path(p).name}")
                else:
                    # Fallback to GIF
                    gif_candidates = sorted(thinking_folder.glob("*.gif"))
                    if gif_candidates:
                        self.thinking_movie = QMovie(str(gif_candidates[0]))
                        print(f"✅ Loaded thinking GIF: {Path(gif_candidates[0]).name}")

                # Load .png files from thinking/ directory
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
                if not self.thinking_frames and talking_folder.exists():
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
        
        def _on_start_speaking(self):
            """Called when TTS starts speaking."""
            # Cancel any pending stop timer (more speech is coming)
            if self._stop_speaking_timer.isActive():
                self._stop_speaking_timer.stop()
            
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
            # If we have speaking videos and multimedia support, play them in a loop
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
                        playlist = QMediaPlaylist()
                        for path in self.speaking_videos:
                            playlist.addMedia(QMediaContent(QUrl.fromLocalFile(path)))
                        playlist.setPlaybackMode(QMediaPlaylist.Loop)
                        playlist.setCurrentIndex(0)
                        # Keep a strong reference; otherwise PyQt may GC the playlist.
                        self.media_playlist = playlist
                        self.media_player.setPlaylist(playlist)
                        self.label.hide()
                        self.video_widget.show()
                        self.media_player.setPosition(0)
                        self.media_player.play()
                        self._speaking_session_active = True
                        print(f"🎬 [Speaking] Playing {len(self.speaking_videos)} speaking video(s) in loop")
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
            # Stop any speaking video playback
            if self.media_player:
                self.media_player.stop()
                self.media_playlist = None
            if self.video_widget:
                self.video_widget.hide()
            self.label.show()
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
        
        def _on_start_thinking(self):
            """Called when avatar starts thinking (retrieving/processing)."""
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
            
            # Handle MP4 video(s)
            if self.thinking_videos and self.media_player and self.video_widget:
                try:
                    self.label.hide()
                    self.video_widget.show()
                    playlist = QMediaPlaylist()
                    for path in self.thinking_videos:
                        playlist.addMedia(QMediaContent(QUrl.fromLocalFile(path)))
                    playlist.setPlaybackMode(QMediaPlaylist.Loop)
                    playlist.setCurrentIndex(0)
                    # Keep a strong reference; otherwise PyQt may GC the playlist.
                    self.media_playlist = playlist
                    self.media_player.setPlaylist(playlist)
                    self.media_player.setPosition(0)  # Start from beginning
                    self.media_player.play()
                    print(f"🎬 [Thinking] Playing {len(self.thinking_videos)} thinking video(s) in loop")
                except Exception as e:
                    print(f"⚠️  Could not play thinking video: {e}")
                    self.video_widget.hide()
                    self.label.show()
                    # Fallback to frame animation if video fails
                    self.thinking_video = None
                    if self.thinking_frames:
                        print(f"🎬 [Thinking] Using {len(self.thinking_frames)} thinking frames (fallback)")
            # Handle GIF animation
            elif self.thinking_movie:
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
            elif self.thinking_frames:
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
        
        def _init_tts(self):
            """Initialize TTS engine on main thread (using Piper TTS)."""
            try:
                from piper import PiperVoice
                from piper.download import ensure_voice_exists, find_voice
                import os
                import tempfile
                
                # Get voice model name from config
                voice_name = settings.piper_voice
                
                # Ensure voice model is downloaded
                voice_path = ensure_voice_exists(voice_name, [])
                if not voice_path:
                    print(f"⚠️  Voice '{voice_name}' not found, using default")
                    voice_name = "en_US-lessac-medium"  # Default fallback
                    voice_path = ensure_voice_exists(voice_name, [])
                
                if voice_path:
                    # Load Piper voice model
                    self._tts_engine = PiperVoice.load(voice_path)
                    self._tts_voice_id = voice_name
                    print(f"✅ Piper TTS initialized with voice: {voice_name}")
                else:
                    print("⚠️  Could not load Piper voice, falling back to pyttsx3")
                    self._tts_engine = None
                    # Fallback to pyttsx3
                    try:
                        import pyttsx3
                        self._tts_engine_fallback = pyttsx3.init()
                        self._tts_engine_fallback.setProperty('rate', 210)
                        self._tts_engine_fallback.setProperty('volume', 0.9)
                        print("✅ Using pyttsx3 fallback")
                    except:
                        self._tts_engine_fallback = None
                
                # Create temp directory for audio files (for Rhubarb lip sync)
                self._tts_temp_dir = tempfile.mkdtemp(prefix="piper_tts_")
                
            except ImportError:
                print("⚠️  Piper TTS not installed, falling back to pyttsx3")
                print("   Install with: pip install piper-tts")
                try:
                    import pyttsx3
                    self._tts_engine = None
                    self._tts_engine_fallback = pyttsx3.init()
                    self._tts_engine_fallback.setProperty('rate', 210)
                    self._tts_engine_fallback.setProperty('volume', 0.9)
                    print("✅ Using pyttsx3 fallback")
                except Exception as e:
                    print(f"⚠️  TTS init error: {e}")
                    self._tts_engine = None
                    self._tts_engine_fallback = None
            except Exception as e:
                print(f"⚠️  TTS init error: {e}")
                self._tts_engine = None
                self._tts_engine_fallback = None
        
        def _on_speak_text(self, text: str, voice_id: str):
            """Speak text on main thread using Piper TTS (with Rhubarb lip sync support)."""
            import time
            import os
            import tempfile
            import sounddevice as sd
            import soundfile as sf
            
            # Try Piper first, fallback to pyttsx3
            tts_engine = self._tts_engine if hasattr(self, '_tts_engine') and self._tts_engine else None
            tts_fallback = self._tts_engine_fallback if hasattr(self, '_tts_engine_fallback') and self._tts_engine_fallback else None
            # If a specific voice_id is provided (from pyttsx3), prefer pyttsx3
            if voice_id and tts_fallback:
                tts_engine = None
            
            if not tts_engine and not tts_fallback:
                print("⚠️  TTS engine not available")
                self._speaking_complete.set()
                return
            
            start_time = time.time()  # Track start time for duration calculation
            
            try:
                print(f"🔊 [TTS-Main] Speaking: '{text[:50]}...' " if len(text) > 50 else f"🔊 [TTS-Main] Speaking: '{text}'")
                
                def _start_speaking_visuals():
                    # Reuse unified speaking start logic so MP4 speaking videos can play
                    self._on_start_speaking()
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
                
                if tts_engine:
                    # Use Piper TTS (high-quality neural TTS)
                    # Generate audio file for playback and lip sync
                    temp_audio = tempfile.NamedTemporaryFile(delete=False, suffix='.wav', dir=self._tts_temp_dir)
                    temp_audio_path = temp_audio.name
                    temp_audio.close()
                    
                    # Synthesize speech using Piper
                    with open(temp_audio_path, 'wb') as f:
                        for audio_bytes in tts_engine.synthesize(text):
                            f.write(audio_bytes)
                    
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
                    
                    # Start visuals right before audio playback
                    _start_speaking_visuals()
                    self._lip_sync_start_time = time.time()
                    
                    # Play audio while processing Qt events for smooth animation
                    sd.play(audio_data, sample_rate)
                    
                    # Process Qt events while playing
                    while sd.get_stream().active:
                        QApplication.processEvents()
                        time.sleep(0.01)  # Small sleep to prevent CPU spinning
                    
                    sd.wait()  # Wait for playback to finish
                    
                    # Clean up temp file (after lip sync processing)
                    try:
                        os.unlink(temp_audio_path)
                    except:
                        pass
                    
                elif tts_fallback:
                    # Fallback to pyttsx3
                    if voice_id:
                        try:
                            tts_fallback.setProperty('voice', voice_id)
                        except Exception:
                            pass
                    tts_fallback.say(text)
                    # Start visuals right before playback
                    _start_speaking_visuals()
                    self._lip_sync_data = None
                    # Non-blocking loop to keep UI/animation responsive
                    try:
                        tts_fallback.startLoop(False)
                        while tts_fallback.isBusy():
                            tts_fallback.iterate()
                            QApplication.processEvents()
                            time.sleep(0.01)
                    finally:
                        try:
                            tts_fallback.endLoop()
                        except Exception:
                            pass
                
                elapsed = time.time() - start_time
                print(f"🔊 [TTS-Main] Done in {elapsed:.2f}s")
                
                # Delay stopping to allow next chunk to continue video playback
                # If another chunk comes within 500ms, it will cancel this timer
                # This allows continuous video playback across multiple TTS chunks
                self._stop_speaking_timer.start(500)  # 500ms delay before stopping
                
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

