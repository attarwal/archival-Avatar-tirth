#!/bin/bash
# Quick test script for D-ID video generation

echo "Testing D-ID Video Generation..."
echo ""

curl -X POST http://localhost:8000/ask/video \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What is democracy?",
    "persona_key": "tocqueville"
  }' | python3 -m json.tool

echo ""
echo "If successful, you'll get a video_url - open it in your browser!"
