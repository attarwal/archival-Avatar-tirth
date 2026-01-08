"""Quick test script for presentation demo."""

import requests
import json

BASE_URL = "http://localhost:8000"

def test_text_answer():
    """Test text answer endpoint."""
    print("Testing /ask endpoint...")
    response = requests.post(
        f"{BASE_URL}/ask",
        json={
            "query": "What is democracy?",
            "persona": {"key": "tocqueville"}
        }
    )
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        print(f"Answer: {data.get('answer', 'No answer')[:200]}...")
    else:
        print(f"Error: {response.text}")
    print()


def test_video_answer():
    """Test video generation endpoint."""
    print("Testing /ask/video endpoint...")
    response = requests.post(
        f"{BASE_URL}/ask/video",
        json={
            "query": "What is democracy?",
            "persona_key": "tocqueville"
        }
    )
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        print(f"Video URL: {data.get('video_url')}")
        print(f"Job ID: {data.get('job_id')}")
    else:
        print(f"Error: {response.text}")
    print()


if __name__ == "__main__":
    print("=" * 50)
    print("Philosophy Avatar Demo Test")
    print("=" * 50)
    print()
    
    try:
        test_text_answer()
        # Uncomment to test video (requires D-ID setup)
        # test_video_answer()
    except requests.exceptions.ConnectionError:
        print("ERROR: Server not running!")
        print("Start server with: uvicorn src.server.main:app --reload")
    except Exception as e:
        print(f"Error: {e}")




