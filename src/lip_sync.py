"""
Rhubarb Lip Sync integration for 2D mouth animation.

Rhubarb Lip Sync takes audio and generates mouth shape timing data
for 2D avatar animation.
"""

import subprocess
import sys
import os
import json
import tempfile
from pathlib import Path
from typing import Optional, List, Dict, Tuple
from src.config import settings


def find_rhubarb_binary() -> Optional[str]:
    """Find Rhubarb Lip Sync binary on the system."""
    # Check if path is explicitly set in config
    if settings.rhubarb_path and os.path.exists(settings.rhubarb_path):
        return settings.rhubarb_path
    
    # Common installation paths
    possible_paths = [
        "/usr/local/bin/rhubarb",
        "/opt/homebrew/bin/rhubarb",
        os.path.expanduser("~/bin/rhubarb"),
        "./rhubarb",  # Local to project
    ]
    
    # Check PATH
    import shutil
    rhubarb_in_path = shutil.which("rhubarb")
    if rhubarb_in_path:
        return rhubarb_in_path
    
    # Check common paths
    for path in possible_paths:
        if os.path.exists(path) and os.access(path, os.X_OK):
            return path
    
    return None


def generate_lip_sync(audio_path: str, output_format: str = "json") -> Optional[Dict]:
    """
    Generate lip sync data from audio using Rhubarb Lip Sync.
    
    Args:
        audio_path: Path to audio file (WAV format)
        output_format: Output format ("json", "tsv", or "xml")
        
    Returns:
        Dictionary with lip sync data (mouth shapes and timings), or None if failed
    """
    if not settings.enable_lip_sync:
        return None
    
    rhubarb_path = find_rhubarb_binary()
    if not rhubarb_path:
        print("⚠️  Rhubarb Lip Sync not found. Install from: https://github.com/DanielSWolf/rhubarb-lip-sync")
        print("   Or set rhubarb_path in config.py")
        return None
    
    if not os.path.exists(audio_path):
        print(f"⚠️  Audio file not found: {audio_path}")
        return None
    
    # Create temp file for output
    output_file = tempfile.NamedTemporaryFile(delete=False, suffix=f'.{output_format}')
    output_path = output_file.name
    output_file.close()
    
    try:
        # Run Rhubarb
        # -f: input audio file
        # -o: output file
        # -d: dialog file (optional, can be empty for automatic detection)
        cmd = [
            rhubarb_path,
            "-f", audio_path,
            "-o", output_path,
            "-d", "",  # Empty dialog file = automatic phoneme detection
        ]
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30  # 30 second timeout
        )
        
        if result.returncode != 0:
            print(f"⚠️  Rhubarb error: {result.stderr}")
            return None
        
        # Read output file
        if output_format == "json":
            with open(output_path, 'r') as f:
                data = json.load(f)
        else:
            # For TSV/XML, parse manually or return file path
            print(f"✅ Lip sync data saved to: {output_path}")
            return {"file": output_path, "format": output_format}
        
        # Clean up temp file
        try:
            os.unlink(output_path)
        except:
            pass
        
        return data
        
    except subprocess.TimeoutExpired:
        print("⚠️  Rhubarb timed out")
        return None
    except Exception as e:
        print(f"⚠️  Rhubarb error: {e}")
        return None
    finally:
        # Clean up output file if still exists
        try:
            if os.path.exists(output_path):
                os.unlink(output_path)
        except:
            pass


def get_mouth_shape_at_time(lip_sync_data: Dict, time_seconds: float) -> str:
    """
    Get mouth shape for a given time from lip sync data.
    
    Args:
        lip_sync_data: Lip sync data from Rhubarb (JSON format)
        time_seconds: Time in seconds
        
    Returns:
        Mouth shape string (e.g., "A", "B", "C", "D", "E", "F", "G", "H", "X")
    """
    if not lip_sync_data or "metadata" not in lip_sync_data:
        return "X"  # Default: closed mouth
    
    # Rhubarb JSON format has "mouthCues" array with {start, end, value}
    mouth_cues = lip_sync_data.get("mouthCues", [])
    
    # Find the mouth cue that contains this time
    for cue in mouth_cues:
        start = cue.get("start", 0)
        end = cue.get("end", 0)
        if start <= time_seconds <= end:
            return cue.get("value", "X")
    
    # Default to closed mouth if no cue found
    return "X"


# Mouth shape to frame mapping (customize based on your avatar frames)
MOUTH_SHAPE_MAP = {
    "A": "mouth_open",  # Wide open
    "B": "mouth_partial_open",  # Partially open
    "C": "mouth_closed",  # Closed
    "D": "mouth_slight_open",  # Slight open
    "E": "mouth_wide_open",  # Very wide
    "F": "mouth_partial_closed",  # Partially closed
    "G": "mouth_closed",  # Closed (variant)
    "H": "mouth_open",  # Open (variant)
    "X": "mouth_closed",  # Silent/closed
}


def map_mouth_shape_to_frame(mouth_shape: str) -> str:
    """
    Map Rhubarb mouth shape to avatar frame name.
    
    Args:
        mouth_shape: Rhubarb mouth shape (A, B, C, D, E, F, G, H, X)
        
    Returns:
        Frame name or pattern to match
    """
    return MOUTH_SHAPE_MAP.get(mouth_shape, "mouth_closed")


