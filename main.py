"""
Main entry point for the Avatar-Based Conversational Teaching Agent.
Orchestrates the real-time pipeline: Audio → ASR → RAG → LLM → TTS → Avatar → Video
"""

import asyncio
import logging
from typing import Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from src.core.pipeline import AvatarPipeline
from src.core.config import Settings
from src.api.routes import router
from src.utils.logger import setup_logger

# Initialize settings and logger
settings = Settings()
logger = setup_logger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Avatar Teaching Agent",
    description="Real-time AI avatar for conversational teaching",
    version="1.0.0"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routes
app.include_router(router)

# Global pipeline instance
pipeline: Optional[AvatarPipeline] = None

@app.on_event("startup")
async def startup_event():
    """Initialize the avatar pipeline on startup."""
    global pipeline
    logger.info("Initializing Avatar Pipeline...")
    pipeline = AvatarPipeline(settings)
    await pipeline.initialize()
    logger.info("Avatar Pipeline initialized successfully")

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup resources on shutdown."""
    global pipeline
    if pipeline:
        await pipeline.cleanup()
    logger.info("Avatar Pipeline shutdown complete")

@app.websocket("/ws/avatar")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time avatar interaction."""
    await websocket.accept()
    logger.info("WebSocket connection established")
    
    try:
        while True:
            # Receive audio data from client
            data = await websocket.receive_bytes()
            
            # Process through pipeline
            if pipeline:
                response = await pipeline.process_realtime_input(data)
                
                # Send avatar video back to client
                await websocket.send_bytes(response)
            else:
                logger.error("Pipeline not initialized")
                await websocket.close(code=1011, reason="Pipeline not ready")
                
    except WebSocketDisconnect:
        logger.info("WebSocket connection closed")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        await websocket.close(code=1011, reason="Internal error")

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "pipeline_ready": pipeline is not None,
        "version": "1.0.0"
    }

def main():
    """Main function to run the application."""
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )

if __name__ == "__main__":
    main()
