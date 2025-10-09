# Avatar Teaching Agent - Development Setup Guide

## Quick Start

### Prerequisites
- Python 3.9+
- CUDA-capable GPU (recommended)
- 16GB+ RAM
- 50GB+ free disk space

### Installation

1. **Clone and setup environment:**
```bash
git clone <your-repo-url>
cd zoom-avatar
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

2. **Configure environment:**
```bash
cp env.example .env
# Edit .env with your API keys
```

3. **Download models:**
```bash
python scripts/download_models.py
```

4. **Run the system:**
```bash
python main.py
```

5. **Test the system:**
```bash
python test_system.py
```

## API Usage

### REST API Endpoints

**Initialize Avatar:**
```bash
curl -X POST "http://localhost:8000/api/v1/avatar/initialize" \
  -F "user_id=test_user" \
  -F "consent_given=true" \
  -F "voice_samples=@voice_sample1.wav" \
  -F "face_image=@face_image.jpg"
```

**Search Knowledge Base:**
```bash
curl "http://localhost:8000/api/v1/knowledge/search?query=machine%20learning&top_k=5"
```

**Get System Status:**
```bash
curl "http://localhost:8000/api/v1/avatar/status"
```

### WebSocket API

```javascript
const ws = new WebSocket('ws://localhost:8000/ws/avatar');

ws.onopen = function() {
    console.log('Connected to avatar system');
};

ws.onmessage = function(event) {
    // Receive avatar video data
    const videoBlob = new Blob([event.data], {type: 'video/mp4'});
    const videoUrl = URL.createObjectURL(videoBlob);
    // Display video
};

// Send audio data
ws.send(audioData);
```

## Model Configuration

### ASR Models
- **Default**: OpenAI Whisper (whisper-1)
- **Fast**: whisper-tiny
- **Accurate**: whisper-large-v2

### TTS Models
- **Default**: Coqui TTS (tacotron2-DDC)
- **Fast**: fast_pitch
- **High Quality**: ElevenLabs API

### Avatar Models
- **Default**: SadTalker
- **Real-time**: MediaPipe + Wav2Lip
- **High Quality**: First Order Motion Model

## Performance Tuning

### GPU Optimization
```python
# Enable TensorRT optimization
ENABLE_TENSORRT=true

# Set GPU memory fraction
GPU_MEMORY_FRACTION=0.8
```

### Latency Optimization
```python
# Target latencies (seconds)
TARGET_ASR_LATENCY=0.5
TARGET_RAG_LATENCY=0.3
TARGET_LLM_LATENCY=1.0
TARGET_TTS_LATENCY=0.8
TARGET_AVATAR_LATENCY=0.4
```

## Docker Deployment

### Build and Run
```bash
docker-compose up -d
```

### Monitor Logs
```bash
docker-compose logs -f avatar-system
```

### Scale Services
```bash
docker-compose up -d --scale avatar-system=3
```

## Troubleshooting

### Common Issues

**1. CUDA Out of Memory**
- Reduce `GPU_MEMORY_FRACTION`
- Use smaller models
- Enable model caching

**2. High Latency**
- Enable TensorRT optimization
- Use faster model variants
- Implement response caching

**3. Poor Audio Quality**
- Check audio sample rate (16kHz recommended)
- Verify TTS model configuration
- Test with different voice samples

**4. Avatar Sync Issues**
- Ensure audio and video are synchronized
- Check face landmark detection
- Verify lip-sync model accuracy

### Debug Mode
```bash
LOG_LEVEL=DEBUG python main.py
```

## Security Considerations

### API Keys
- Never commit API keys to version control
- Use environment variables
- Rotate keys regularly

### Data Privacy
- Enable consent verification
- Implement data retention policies
- Use local processing when possible

### Content Watermarking
```python
# Enable watermarking
ENABLE_WATERMARKING=true
```

## Monitoring

### Health Checks
```bash
curl http://localhost:8000/health
```

### Metrics
```bash
curl http://localhost:8000/api/v1/avatar/metrics
```

### Performance Dashboard
Access the built-in dashboard at `http://localhost:8000/dashboard`

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests
5. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.
