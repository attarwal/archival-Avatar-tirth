"""
Meeting Platform Integration - Virtual Camera and Microphone

This module enables avatars to join Zoom, Google Meet, and other meeting platforms
by creating virtual camera and microphone devices that stream the avatar's video
and audio output.

Requirements:
- macOS: OBS Virtual Camera (free) or pyvirtualcam (Python library)
- Audio: BlackHole (free virtual audio driver) or pyvirtualaudio
"""

import sys
import threading
import time
import numpy as np
from typing import Optional, Callable
from pathlib import Path

try:
    import sounddevice as sd
    import soundfile as sf
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    SOUNDDEVICE_AVAILABLE = False
    print("⚠️  sounddevice not available. Install with: pip install sounddevice soundfile")

try:
    from PyQt5.QtWidgets import QWidget
    from PyQt5.QtGui import QPixmap, QImage
    PYQT5_AVAILABLE = True
except ImportError:
    PYQT5_AVAILABLE = False
    print("⚠️  PyQt5 not available for virtual camera")


class VirtualCamera:
    """
    Virtual camera that streams avatar window frames to meeting platforms.
    
    On macOS, this can use:
    1. OBS Virtual Camera (recommended - free, stable)
    2. pyvirtualcam (Python library - may require additional setup)
    """
    
    def __init__(self, width: int = 640, height: int = 480, fps: int = 30):
        """
        Initialize virtual camera.
        
        Args:
            width: Camera width in pixels
            height: Camera height in pixels
            fps: Frames per second
        """
        self.width = width
        self.height = height
        self.fps = fps
        self.is_streaming = False
        self._stream_thread = None
        self._frame_callback: Optional[Callable] = None
        
        # Try to initialize pyvirtualcam
        self._pyvirtualcam = None
        try:
            import pyvirtualcam
            self._pyvirtualcam = pyvirtualcam
            print("✅ pyvirtualcam available")
        except ImportError:
            print("⚠️  pyvirtualcam not installed")
            print("   Install with: pip install pyvirtualcam")
            print("   OR use OBS Virtual Camera (see README.md)")
    
    def set_frame_callback(self, callback: Callable[[], Optional[np.ndarray]]):
        """
        Set callback function that returns current frame as numpy array.
        
        Args:
            callback: Function that returns (height, width, 3) uint8 RGB array, or None
        """
        self._frame_callback = callback
    
    def start_streaming(self):
        """Start streaming to virtual camera."""
        if self.is_streaming:
            return
        
        if self._pyvirtualcam is None:
            print("⚠️  Virtual camera not available. Using OBS Virtual Camera method.")
            print("   See README.md for OBS setup instructions.")
            return
        
        try:
            # Start pyvirtualcam stream
            self._cam = self._pyvirtualcam.Camera(
                width=self.width,
                height=self.height,
                fps=self.fps,
                fmt=self._pyvirtualcam.PixelFormat.RGB
            )
            self.is_streaming = True
            print(f"✅ Virtual camera streaming started ({self.width}x{self.height} @ {self.fps}fps)")
            
            # Start streaming thread
            self._stream_thread = threading.Thread(target=self._stream_loop, daemon=True)
            self._stream_thread.start()
            
        except Exception as e:
            print(f"❌ Failed to start virtual camera: {e}")
            print("   Falling back to OBS Virtual Camera method (see README.md)")
            self.is_streaming = False
    
    def _stream_loop(self):
        """Stream frames to virtual camera."""
        frame_time = 1.0 / self.fps
        
        while self.is_streaming:
            start_time = time.time()
            
            if self._frame_callback:
                frame = self._frame_callback()
                if frame is not None:
                    try:
                        # Ensure frame is correct format
                        if frame.shape != (self.height, self.width, 3):
                            # Resize if needed
                            from PIL import Image
                            img = Image.fromarray(frame)
                            img = img.resize((self.width, self.height))
                            frame = np.array(img)
                        
                        # Send frame to virtual camera
                        self._cam.send(frame)
                        self._cam.sleep_until_next_frame()
                    except Exception as e:
                        print(f"⚠️  Frame send error: {e}")
            
            # Maintain frame rate
            elapsed = time.time() - start_time
            sleep_time = max(0, frame_time - elapsed)
            if sleep_time > 0:
                time.sleep(sleep_time)
    
    def stop_streaming(self):
        """Stop streaming to virtual camera."""
        if not self.is_streaming:
            return
        
        self.is_streaming = False
        if self._stream_thread:
            self._stream_thread.join(timeout=1.0)
        
        if hasattr(self, '_cam'):
            try:
                self._cam.close()
            except:
                pass
        
        print("✅ Virtual camera streaming stopped")


class VirtualMicrophone:
    """
    Virtual microphone that outputs avatar TTS audio to meeting platforms.
    
    On macOS, this uses BlackHole virtual audio driver or pyvirtualaudio.
    """
    
    def __init__(self, sample_rate: int = 48000, channels: int = 2):
        """
        Initialize virtual microphone.
        
        Args:
            sample_rate: Audio sample rate (48000 is standard for meetings)
            channels: Number of audio channels (2 for stereo)
        """
        self.sample_rate = sample_rate
        self.channels = channels
        self.is_streaming = False
        self._audio_queue = []
        self._stream_thread = None
        self._audio_device = None
        
        # Check for BlackHole (macOS virtual audio driver)
        self._blackhole_available = self._check_blackhole()
    
    def _check_blackhole(self) -> bool:
        """Check if BlackHole virtual audio driver is available."""
        try:
            devices = sd.query_devices()
            for device in devices:
                if 'blackhole' in device['name'].lower():
                    return True
            return False
        except:
            return False
    
    def start_streaming(self, device_name: Optional[str] = None):
        """
        Start streaming audio to virtual microphone.
        
        Args:
            device_name: Optional specific audio device name (e.g., "BlackHole 2ch")
        """
        if self.is_streaming:
            return
        
        if not SOUNDDEVICE_AVAILABLE:
            print("⚠️  sounddevice not available for virtual microphone")
            return
        
        # Find audio output device
        try:
            devices = sd.query_devices()
            target_device = None
            
            if device_name:
                # Look for specific device
                for i, device in enumerate(devices):
                    if device_name.lower() in device['name'].lower() and device['max_output_channels'] > 0:
                        target_device = i
                        break
            else:
                # Auto-detect BlackHole or similar virtual audio device
                for i, device in enumerate(devices):
                    name_lower = device['name'].lower()
                    if ('blackhole' in name_lower or 'virtual' in name_lower) and device['max_output_channels'] > 0:
                        target_device = i
                        break
            
            if target_device is None:
                print("⚠️  Virtual audio device not found")
                print("   Install BlackHole: https://github.com/ExistentialAudio/BlackHole")
                print("   Or see README.md for setup instructions")
                return
            
            self._audio_device = target_device
            self.is_streaming = True
            print(f"✅ Virtual microphone streaming started (device: {devices[target_device]['name']})")
            
            # Start streaming thread
            self._stream_thread = threading.Thread(target=self._stream_loop, daemon=True)
            self._stream_thread.start()
            
        except Exception as e:
            print(f"❌ Failed to start virtual microphone: {e}")
            self.is_streaming = False
    
    def queue_audio(self, audio_data: np.ndarray, sample_rate: int):
        """
        Queue audio data to be played through virtual microphone.
        
        Args:
            audio_data: Audio data as numpy array (mono or stereo)
            sample_rate: Sample rate of audio data
        """
        if not self.is_streaming:
            return
        
        # Resample if needed
        if sample_rate != self.sample_rate:
            audio_data = self._resample(audio_data, sample_rate, self.sample_rate)
        
        # Convert to stereo if needed
        if audio_data.ndim == 1:
            audio_data = np.column_stack([audio_data, audio_data])
        elif audio_data.shape[1] == 1:
            audio_data = np.column_stack([audio_data[:, 0], audio_data[:, 0]])
        
        # Ensure correct dtype
        if audio_data.dtype != np.float32:
            audio_data = audio_data.astype(np.float32)
        
        # Clip to valid range
        audio_data = np.clip(audio_data, -1.0, 1.0)
        
        self._audio_queue.append(audio_data)
    
    def _resample(self, audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        """Simple linear resampling."""
        if orig_sr == target_sr:
            return audio
        
        orig_len = len(audio)
        target_len = int(orig_len * target_sr / orig_sr)
        
        x_old = np.linspace(0, 1, orig_len, endpoint=False)
        x_new = np.linspace(0, 1, target_len, endpoint=False)
        
        if audio.ndim == 1:
            return np.interp(x_new, x_old, audio).astype(np.float32)
        else:
            resampled = np.zeros((target_len, audio.shape[1]), dtype=np.float32)
            for ch in range(audio.shape[1]):
                resampled[:, ch] = np.interp(x_new, x_old, audio[:, ch])
            return resampled
    
    def _stream_loop(self):
        """Stream audio to virtual microphone device."""
        while self.is_streaming:
            if self._audio_queue:
                audio_chunk = self._audio_queue.pop(0)
                try:
                    sd.play(audio_chunk, samplerate=self.sample_rate, device=self._audio_device)
                    sd.wait()  # Wait for playback to finish
                except Exception as e:
                    print(f"⚠️  Audio playback error: {e}")
            else:
                time.sleep(0.01)  # Small sleep when queue is empty
    
    def stop_streaming(self):
        """Stop streaming audio."""
        if not self.is_streaming:
            return
        
        self.is_streaming = False
        if self._stream_thread:
            self._stream_thread.join(timeout=1.0)
        
        print("✅ Virtual microphone streaming stopped")


def capture_avatar_frame(avatar_window: QWidget) -> Optional[np.ndarray]:
    """
    Capture current frame from avatar window as numpy array.
    
    Args:
        avatar_window: AvatarWindow instance
        
    Returns:
        RGB numpy array (height, width, 3) uint8, or None if capture fails
    """
    if not PYQT5_AVAILABLE:
        return None
    
    try:
        # Get the QLabel that displays the avatar
        label = avatar_window.label
        
        # Get the current pixmap
        pixmap = label.pixmap()
        if pixmap is None:
            return None
        
        # Convert QPixmap to QImage
        image = pixmap.toImage()
        
        # Convert to numpy array
        width = image.width()
        height = image.height()
        ptr = image.bits()
        ptr.setsize(image.byteCount())
        arr = np.array(ptr).reshape((height, width, 4))  # RGBA
        
        # Convert RGBA to RGB
        rgb = arr[:, :, :3]
        
        # Flip vertically (Qt uses top-left origin, numpy uses bottom-left)
        rgb = np.flipud(rgb)
        
        return rgb.astype(np.uint8)
        
    except Exception as e:
        print(f"⚠️  Frame capture error: {e}")
        return None


def capture_multiple_avatar_frames(avatar_windows: list, layout: str = "side_by_side") -> Optional[np.ndarray]:
    """
    Capture multiple avatar windows and combine into single frame.
    
    Args:
        avatar_windows: List of avatar window dicts with 'window' key
        layout: "side_by_side" or "grid"
        
    Returns:
        Combined RGB numpy array, or None if capture fails
    """
    if not avatar_windows:
        return None
    
    try:
        from PIL import Image
        
        frames = []
        for av in avatar_windows:
            frame = capture_avatar_frame(av['window'])
            if frame is not None:
                frames.append(frame)
        
        if not frames:
            return None
        
        if len(frames) == 1:
            return frames[0]
        
        # Combine frames based on layout
        if layout == "side_by_side":
            # Arrange horizontally
            total_width = sum(f.shape[1] for f in frames)
            max_height = max(f.shape[0] for f in frames)
            
            combined = np.zeros((max_height, total_width, 3), dtype=np.uint8)
            x_offset = 0
            for frame in frames:
                h, w = frame.shape[:2]
                combined[:h, x_offset:x_offset+w] = frame
                x_offset += w
            
            return combined
        
        elif layout == "grid":
            # Arrange in 2x2 grid (for up to 4 avatars)
            if len(frames) <= 2:
                # 1x2 grid
                return capture_multiple_avatar_frames(avatar_windows, "side_by_side")
            else:
                # 2x2 grid
                max_w = max(f.shape[1] for f in frames)
                max_h = max(f.shape[0] for f in frames)
                
                combined = np.zeros((max_h * 2, max_w * 2, 3), dtype=np.uint8)
                
                positions = [(0, 0), (0, 1), (1, 0), (1, 1)]
                for i, frame in enumerate(frames[:4]):
                    row, col = positions[i]
                    h, w = frame.shape[:2]
                    y_start = row * max_h
                    x_start = col * max_w
                    combined[y_start:y_start+h, x_start:x_start+w] = frame
                
                return combined
        
    except Exception as e:
        print(f"⚠️  Multi-avatar frame capture error: {e}")
        # Fallback to first avatar
        if avatar_windows:
            return capture_avatar_frame(avatar_windows[0]['window'])
        return None


def setup_meeting_integration(avatar_windows: list, show_multiple: bool = True) -> tuple:
    """
    Set up virtual camera and microphone for meeting integration.
    
    Args:
        avatar_windows: List of avatar window dicts with 'window' key
        show_multiple: If True and multiple avatars, combine them in one frame
        
    Returns:
        Tuple of (virtual_camera, virtual_microphone) instances
    """
    virtual_camera = VirtualCamera(width=640, height=480, fps=30)
    virtual_microphone = VirtualMicrophone(sample_rate=48000, channels=2)
    
    # Set up frame capture callback
    if avatar_windows and len(avatar_windows) > 0:
        if show_multiple and len(avatar_windows) > 1:
            # Multiple avatars: combine frames
            def frame_callback():
                return capture_multiple_avatar_frames(avatar_windows, layout="side_by_side")
            
            # Adjust camera width for multiple avatars
            virtual_camera.width = 640 * len(avatar_windows)  # Wider for side-by-side
            virtual_camera.height = 480
        else:
            # Single avatar: use first one
            first_avatar = avatar_windows[0]['window']
            
            def frame_callback():
                return capture_avatar_frame(first_avatar)
        
        virtual_camera.set_frame_callback(frame_callback)
    
    return virtual_camera, virtual_microphone

