"""
Sample test script for the Avatar Teaching Agent system.
Demonstrates basic functionality and provides testing utilities.
"""

import asyncio
import json
import time
from typing import Dict, Any
import requests
import websockets
import numpy as np
import cv2

from src.core.config import Settings
from src.core.pipeline import AvatarPipeline

class AvatarSystemTester:
    """Test suite for the Avatar Teaching Agent system."""
    
    def __init__(self):
        self.settings = Settings()
        self.pipeline = None
        self.base_url = "http://localhost:8000"
        self.ws_url = "ws://localhost:8000/ws/avatar"
        
    async def initialize(self):
        """Initialize the test environment."""
        print("Initializing Avatar System Tester...")
        self.pipeline = AvatarPipeline(self.settings)
        await self.pipeline.initialize()
        print("✓ System initialized successfully")
    
    async def test_asr(self):
        """Test ASR functionality."""
        print("\n--- Testing ASR ---")
        
        # Create dummy audio data (in practice, use real audio)
        dummy_audio = np.random.randn(16000).astype(np.float32).tobytes()
        
        start_time = time.time()
        transcript = await self.pipeline.asr.transcribe(dummy_audio)
        latency = time.time() - start_time
        
        print(f"✓ ASR completed in {latency:.2f}s")
        print(f"  Transcript: '{transcript}'")
        
        return latency < self.settings.target_asr_latency
    
    async def test_rag(self):
        """Test RAG functionality."""
        print("\n--- Testing RAG ---")
        
        test_query = "What is machine learning?"
        
        start_time = time.time()
        context = await self.pipeline.rag.retrieve_context(test_query)
        latency = time.time() - start_time
        
        print(f"✓ RAG completed in {latency:.2f}s")
        print(f"  Context length: {len(context)} characters")
        
        return latency < self.settings.target_rag_latency
    
    async def test_llm(self):
        """Test LLM functionality."""
        print("\n--- Testing LLM ---")
        
        test_input = "Explain photosynthesis"
        test_context = "Photosynthesis is the process by which plants convert light energy into chemical energy."
        
        start_time = time.time()
        response = await self.pipeline.llm.generate_response(test_input, test_context)
        latency = time.time() - start_time
        
        print(f"✓ LLM completed in {latency:.2f}s")
        print(f"  Response: '{response}'")
        
        return latency < self.settings.target_llm_latency
    
    async def test_tts(self):
        """Test TTS functionality."""
        print("\n--- Testing TTS ---")
        
        test_text = "Hello, I am your AI teaching assistant."
        
        start_time = time.time()
        audio_output = await self.pipeline.tts.synthesize(test_text)
        latency = time.time() - start_time
        
        print(f"✓ TTS completed in {latency:.2f}s")
        print(f"  Audio size: {len(audio_output)} bytes")
        
        return latency < self.settings.target_tts_latency
    
    async def test_avatar(self):
        """Test avatar generation."""
        print("\n--- Testing Avatar ---")
        
        # Create dummy audio and text
        dummy_audio = np.random.randn(16000).astype(np.float32).tobytes()
        test_text = "Welcome to our lesson today."
        
        start_time = time.time()
        video_output = await self.pipeline.avatar.generate_talking_head(dummy_audio, test_text)
        latency = time.time() - start_time
        
        print(f"✓ Avatar generation completed in {latency:.2f}s")
        print(f"  Video size: {len(video_output)} bytes")
        
        return latency < self.settings.target_avatar_latency
    
    async def test_full_pipeline(self):
        """Test the complete pipeline."""
        print("\n--- Testing Full Pipeline ---")
        
        # Create dummy audio input
        dummy_audio = np.random.randn(16000).astype(np.float32).tobytes()
        
        start_time = time.time()
        video_output = await self.pipeline.process_realtime_input(dummy_audio)
        total_latency = time.time() - start_time
        
        print(f"✓ Full pipeline completed in {total_latency:.2f}s")
        print(f"  Output size: {len(video_output)} bytes")
        
        # Check if latency target is met
        target_met = total_latency < 3.0
        print(f"  Target (<3s): {'✓ PASSED' if target_met else '✗ FAILED'}")
        
        return target_met
    
    async def test_api_endpoints(self):
        """Test REST API endpoints."""
        print("\n--- Testing API Endpoints ---")
        
        try:
            # Test health endpoint
            response = requests.get(f"{self.base_url}/health")
            print(f"✓ Health check: {response.status_code}")
            
            # Test avatar status
            response = requests.get(f"{self.base_url}/api/v1/avatar/status")
            print(f"✓ Avatar status: {response.status_code}")
            
            # Test knowledge search
            response = requests.get(f"{self.base_url}/api/v1/knowledge/search?query=test")
            print(f"✓ Knowledge search: {response.status_code}")
            
            return True
            
        except Exception as e:
            print(f"✗ API test failed: {e}")
            return False
    
    async def test_websocket(self):
        """Test WebSocket connection."""
        print("\n--- Testing WebSocket ---")
        
        try:
            async with websockets.connect(self.ws_url) as websocket:
                print("✓ WebSocket connected")
                
                # Send test data
                test_data = b"test audio data"
                await websocket.send(test_data)
                print("✓ Test data sent")
                
                # Wait for response (with timeout)
                try:
                    response = await asyncio.wait_for(websocket.recv(), timeout=5.0)
                    print(f"✓ Response received: {len(response)} bytes")
                    return True
                except asyncio.TimeoutError:
                    print("✗ Response timeout")
                    return False
                    
        except Exception as e:
            print(f"✗ WebSocket test failed: {e}")
            return False
    
    async def run_performance_benchmark(self, num_iterations: int = 10):
        """Run performance benchmark."""
        print(f"\n--- Performance Benchmark ({num_iterations} iterations) ---")
        
        latencies = []
        
        for i in range(num_iterations):
            print(f"  Iteration {i+1}/{num_iterations}...")
            
            # Create dummy audio
            dummy_audio = np.random.randn(16000).astype(np.float32).tobytes()
            
            start_time = time.time()
            await self.pipeline.process_realtime_input(dummy_audio)
            latency = time.time() - start_time
            
            latencies.append(latency)
        
        # Calculate statistics
        mean_latency = np.mean(latencies)
        std_latency = np.std(latencies)
        p95_latency = np.percentile(latencies, 95)
        
        print(f"✓ Benchmark completed:")
        print(f"  Mean latency: {mean_latency:.2f}s")
        print(f"  Std deviation: {std_latency:.2f}s")
        print(f"  P95 latency: {p95_latency:.2f}s")
        print(f"  Target met: {'✓ YES' if mean_latency < 3.0 else '✗ NO'}")
        
        return {
            "mean": mean_latency,
            "std": std_latency,
            "p95": p95_latency,
            "target_met": mean_latency < 3.0
        }
    
    async def run_all_tests(self):
        """Run all tests."""
        print("=" * 50)
        print("AVATAR TEACHING AGENT - SYSTEM TEST")
        print("=" * 50)
        
        await self.initialize()
        
        tests = [
            ("ASR", self.test_asr),
            ("RAG", self.test_rag),
            ("LLM", self.test_llm),
            ("TTS", self.test_tts),
            ("Avatar", self.test_avatar),
            ("Full Pipeline", self.test_full_pipeline),
            ("API Endpoints", self.test_api_endpoints),
            ("WebSocket", self.test_websocket),
        ]
        
        results = {}
        
        for test_name, test_func in tests:
            try:
                result = await test_func()
                results[test_name] = result
            except Exception as e:
                print(f"✗ {test_name} failed with error: {e}")
                results[test_name] = False
        
        # Run performance benchmark
        benchmark_results = await self.run_performance_benchmark(5)
        results["Performance"] = benchmark_results["target_met"]
        
        # Print summary
        print("\n" + "=" * 50)
        print("TEST SUMMARY")
        print("=" * 50)
        
        passed = sum(1 for result in results.values() if result)
        total = len(results)
        
        for test_name, result in results.items():
            status = "✓ PASSED" if result else "✗ FAILED"
            print(f"{test_name:20} {status}")
        
        print(f"\nOverall: {passed}/{total} tests passed")
        
        await self.cleanup()
        return results
    
    async def cleanup(self):
        """Cleanup test resources."""
        if self.pipeline:
            await self.pipeline.cleanup()
        print("\n✓ Test cleanup completed")

async def main():
    """Main test function."""
    tester = AvatarSystemTester()
    results = await tester.run_all_tests()
    
    # Save results to file
    with open("test_results.json", "w") as f:
        json.dump(results, f, indent=2)
    
    print(f"\nTest results saved to test_results.json")

if __name__ == "__main__":
    asyncio.run(main())
