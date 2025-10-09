"""
Core pipeline orchestrator for the Avatar Teaching Agent.
Coordinates all AI modules for real-time processing.
"""

import asyncio
import time
from typing import Optional, Dict, Any
import numpy as np
from loguru import logger

from src.core.asr import ASRProcessor
from src.core.rag import RAGEngine
from src.core.llm import LLMProcessor
from src.core.tts import TTSProcessor
from src.core.avatar import AvatarGenerator
from src.core.config import Settings

class AvatarPipeline:
    """Main pipeline orchestrating all AI modules."""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.asr = None
        self.rag = None
        self.llm = None
        self.tts = None
        self.avatar = None
        
        # Performance tracking
        self.latency_stats = {
            "asr": [],
            "rag": [],
            "llm": [],
            "tts": [],
            "avatar": [],
            "total": []
        }
        
    async def initialize(self):
        """Initialize all AI modules."""
        logger.info("Initializing AI modules...")
        
        # Initialize modules in parallel for faster startup
        tasks = [
            self._init_asr(),
            self._init_rag(),
            self._init_llm(),
            self._init_tts(),
            self._init_avatar()
        ]
        
        await asyncio.gather(*tasks)
        logger.info("All AI modules initialized successfully")
    
    async def _init_asr(self):
        """Initialize ASR processor."""
        self.asr = ASRProcessor(self.settings)
        await self.asr.initialize()
        logger.info("ASR processor initialized")
    
    async def _init_rag(self):
        """Initialize RAG engine."""
        self.rag = RAGEngine(self.settings)
        await self.rag.initialize()
        logger.info("RAG engine initialized")
    
    async def _init_llm(self):
        """Initialize LLM processor."""
        self.llm = LLMProcessor(self.settings)
        await self.llm.initialize()
        logger.info("LLM processor initialized")
    
    async def _init_tts(self):
        """Initialize TTS processor."""
        self.tts = TTSProcessor(self.settings)
        await self.tts.initialize()
        logger.info("TTS processor initialized")
    
    async def _init_avatar(self):
        """Initialize avatar generator."""
        self.avatar = AvatarGenerator(self.settings)
        await self.avatar.initialize()
        logger.info("Avatar generator initialized")
    
    async def process_realtime_input(self, audio_data: bytes) -> bytes:
        """
        Process real-time audio input through the complete pipeline.
        
        Args:
            audio_data: Raw audio bytes from microphone
            
        Returns:
            Avatar video bytes for streaming
        """
        start_time = time.time()
        
        try:
            # Step 1: ASR - Convert audio to text
            asr_start = time.time()
            transcript = await self.asr.transcribe(audio_data)
            asr_latency = time.time() - asr_start
            self.latency_stats["asr"].append(asr_latency)
            
            if not transcript.strip():
                logger.warning("Empty transcript, skipping processing")
                return b""
            
            # Step 2: RAG - Retrieve relevant content
            rag_start = time.time()
            context = await self.rag.retrieve_context(transcript)
            rag_latency = time.time() - rag_start
            self.latency_stats["rag"].append(rag_latency)
            
            # Step 3: LLM - Generate response
            llm_start = time.time()
            response = await self.llm.generate_response(transcript, context)
            llm_latency = time.time() - llm_start
            self.latency_stats["llm"].append(llm_latency)
            
            # Step 4: TTS - Convert response to speech
            tts_start = time.time()
            audio_output = await self.tts.synthesize(response)
            tts_latency = time.time() - tts_start
            self.latency_stats["tts"].append(tts_latency)
            
            # Step 5: Avatar - Generate talking head video
            avatar_start = time.time()
            video_output = await self.avatar.generate_talking_head(
                audio_output, response
            )
            avatar_latency = time.time() - avatar_start
            self.latency_stats["avatar"].append(avatar_latency)
            
            # Track total latency
            total_latency = time.time() - start_time
            self.latency_stats["total"].append(total_latency)
            
            logger.info(f"Pipeline completed in {total_latency:.2f}s "
                       f"(ASR: {asr_latency:.2f}s, RAG: {rag_latency:.2f}s, "
                       f"LLM: {llm_latency:.2f}s, TTS: {tts_latency:.2f}s, "
                       f"Avatar: {avatar_latency:.2f}s)")
            
            return video_output
            
        except Exception as e:
            logger.error(f"Pipeline processing error: {e}")
            # Return empty video frame or error frame
            return await self._generate_error_frame()
    
    async def _generate_error_frame(self) -> bytes:
        """Generate an error frame when processing fails."""
        # Return a simple error frame or silence
        return b""
    
    def get_latency_stats(self) -> Dict[str, Any]:
        """Get current latency statistics."""
        stats = {}
        for component, latencies in self.latency_stats.items():
            if latencies:
                stats[component] = {
                    "mean": np.mean(latencies),
                    "median": np.median(latencies),
                    "p95": np.percentile(latencies, 95),
                    "p99": np.percentile(latencies, 99),
                    "count": len(latencies)
                }
            else:
                stats[component] = {"mean": 0, "median": 0, "p95": 0, "p99": 0, "count": 0}
        
        return stats
    
    async def cleanup(self):
        """Cleanup resources."""
        logger.info("Cleaning up pipeline resources...")
        
        cleanup_tasks = []
        if self.asr:
            cleanup_tasks.append(self.asr.cleanup())
        if self.rag:
            cleanup_tasks.append(self.rag.cleanup())
        if self.llm:
            cleanup_tasks.append(self.llm.cleanup())
        if self.tts:
            cleanup_tasks.append(self.tts.cleanup())
        if self.avatar:
            cleanup_tasks.append(self.avatar.cleanup())
        
        if cleanup_tasks:
            await asyncio.gather(*cleanup_tasks)
        
        logger.info("Pipeline cleanup complete")
