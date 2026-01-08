# D-ID Setup Guide for Talking Avatar

## Quick Steps to Get Your Talking Avatar Working

### 1. Get D-ID API Key

1. Go to https://d-id.com
2. Sign up for an account (free tier available)
3. Go to your dashboard/API settings
4. Copy your API key

### 2. Create/Upload Source Image

You need an image or video of the face for the avatar. Options:

**Option A: Use D-ID's Preset Presenters**
- Go to D-ID dashboard → "Presenters" or "Sources"
- Choose a preset presenter (they have various faces)
- Copy the source URL

**Option B: Upload Your Own Image**
- Upload a face image to D-ID
- Get the source URL from D-ID dashboard
- Must be a clear face photo (front-facing works best)

**Option C: Use a Historical Portrait**
- Find a public domain portrait of Tocqueville or Weber
- Upload to D-ID
- Get the source URL

### 3. Get Voice Preset

D-ID uses ElevenLabs voices. You can:
- Use D-ID's default voices (check their docs for voice IDs)
- Or use ElevenLabs voice IDs if you have an account

Common voice presets:
- `en-US-Adam` (male, American)
- `en-US-Alloy` (neutral, American)
- `en-US-Echo` (male, American)
- `en-US-Fable` (male, British)
- `en-US-Onyx` (male, American)
- `en-US-Nova` (female, American)

### 4. Add to .env File

Add these lines to your `.env` file:

```bash
DID_API_KEY=your_api_key_here
TOCQUEVILLE_SOURCE_URL=https://d-id-public-bucket.s3.amazonaws.com/your_source_url
TOCQUEVILLE_VOICE_PRESET=en-US-Adam
```

### 5. Test the Video Endpoint

Once configured, test with:

```bash
curl -X POST http://localhost:8000/ask/video \
  -H "Content-Type: application/json" \
  -d '{"query": "What is democracy?", "persona_key": "tocqueville"}'
```

This will:
1. Get the text answer from Tocqueville
2. Send it to D-ID
3. Generate a talking avatar video
4. Return the video URL

### 6. View the Video

The response will include a `video_url` - open that in your browser to see the talking avatar!

## Quick Test (Once Setup)

```bash
# Test video generation
python3 -c "
import requests
import json

response = requests.post(
    'http://localhost:8000/ask/video',
    json={
        'query': 'What is democracy?',
        'persona_key': 'tocqueville'
    }
)

if response.status_code == 200:
    data = response.json()
    print('✅ Video generated!')
    print(f'Video URL: {data[\"video_url\"]}')
    print(f'Job ID: {data[\"job_id\"]}')
    print(f'\nAnswer text: {data[\"answer_text\"][:200]}...')
else:
    print(f'❌ Error: {response.status_code}')
    print(response.text)
"
```

## Troubleshooting

**"D-ID API key not configured"**
- Make sure `DID_API_KEY` is in your `.env` file
- Restart the server after adding it

**"D-ID source URL not configured"**
- Add `TOCQUEVILLE_SOURCE_URL` to `.env`
- Make sure it's a valid D-ID source URL

**"D-ID error: 401 Unauthorized"**
- Check your API key is correct
- Make sure you're using the right API key format

**"D-ID error: Invalid source URL"**
- Make sure the source URL is from D-ID
- Check that the image/face is valid

## For Your Presentation

1. Set up D-ID account (5 minutes)
2. Get/create source image (5 minutes)
3. Add to `.env` (1 minute)
4. Test with a simple question
5. Show the talking avatar video!

The video generation takes 30-60 seconds, so plan accordingly for your demo.




