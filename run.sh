#!/bin/bash

# =============================================================================
# Philosophy Avatar - Server Management Script
# =============================================================================
# Usage:
#   ./run.sh start       - Start both FastAPI server and Voice Interaction
#   ./run.sh server      - Start only FastAPI server (background)
#   ./run.sh voice       - Start only Voice Interaction (foreground)
#   ./run.sh stop        - Stop all running instances
#   ./run.sh status      - Check status of all components
#   ./run.sh restart     - Stop and start everything
# =============================================================================

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# PID file locations
SERVER_PID_FILE="$SCRIPT_DIR/.server.pid"
OLLAMA_STARTED_BY_US=false

# =============================================================================
# Helper Functions
# =============================================================================

print_header() {
    echo ""
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}  🎭 Philosophy Avatar Control Panel${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo ""
}

check_venv() {
    if [ ! -d "venv" ]; then
        echo -e "${RED}❌ Virtual environment not found!${NC}"
        echo -e "   Create one with: python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
        exit 1
    fi
}

activate_venv() {
    source "$SCRIPT_DIR/venv/bin/activate"
}

check_ollama() {
    if ! pgrep -x "ollama" > /dev/null && ! curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
        return 1
    fi
    return 0
}

start_ollama() {
    echo -e "${YELLOW}🔄 Checking Ollama...${NC}"
    if check_ollama; then
        echo -e "${GREEN}✅ Ollama is already running${NC}"
    else
        echo -e "${YELLOW}🚀 Starting Ollama...${NC}"
        ollama serve > /dev/null 2>&1 &
        sleep 2
        if check_ollama; then
            echo -e "${GREEN}✅ Ollama started${NC}"
            OLLAMA_STARTED_BY_US=true
        else
            echo -e "${RED}❌ Failed to start Ollama. Please start it manually: ollama serve${NC}"
            exit 1
        fi
    fi
}

check_server() {
    if curl -s http://localhost:8000/ > /dev/null 2>&1; then
        return 0
    fi
    return 1
}

# =============================================================================
# Main Functions
# =============================================================================

start_server() {
    echo -e "${YELLOW}🚀 Starting FastAPI server...${NC}"
    
    if check_server; then
        echo -e "${GREEN}✅ FastAPI server is already running on http://localhost:8000${NC}"
        return 0
    fi
    
    activate_venv
    
    # Start server in background
    nohup uvicorn src.server.main:app --host 0.0.0.0 --port 8000 > "$SCRIPT_DIR/server.log" 2>&1 &
    SERVER_PID=$!
    echo $SERVER_PID > "$SERVER_PID_FILE"
    
    # Wait for server to start
    echo -e "${YELLOW}   Waiting for server to start...${NC}"
    for i in {1..10}; do
        if check_server; then
            echo -e "${GREEN}✅ FastAPI server started on http://localhost:8000 (PID: $SERVER_PID)${NC}"
            return 0
        fi
        sleep 1
    done
    
    echo -e "${RED}❌ Failed to start FastAPI server. Check server.log for details.${NC}"
    return 1
}

start_voice() {
    echo -e "${YELLOW}🎤 Starting Voice Interaction with Avatar...${NC}"
    
    activate_venv
    
    # Run voice interaction (foreground - it has the GUI)
    python -m src.voice_interaction
}

start_meeting() {
    echo -e "${YELLOW}🎥 Starting Meeting Mode (Virtual Camera + Microphone)...${NC}"
    
    activate_venv
    
    # Run meeting mode (foreground - it has the GUI)
    python -m src.meeting_mode
}

start_zoom_meeting() {
    if [ -z "$2" ]; then
        echo -e "${RED}❌ Missing Zoom meeting ID${NC}"
        echo -e "   Usage: ./run.sh zoom-meeting <meeting-id> [password]"
        exit 1
    fi
    
    MEETING_ID="$2"
    MEETING_PASSWORD="$3"
    
    echo -e "${YELLOW}🎥 Starting Zoom Meeting Mode for meeting ${MEETING_ID}...${NC}"
    
    activate_venv
    
    # Run Zoom meeting mode
    if [ -n "$MEETING_PASSWORD" ]; then
        python -m src.meeting_platforms.zoom_meeting_mode "$MEETING_ID" --password "$MEETING_PASSWORD"
    else
        python -m src.meeting_platforms.zoom_meeting_mode "$MEETING_ID"
    fi
}

start_google_meet() {
    if [ -z "$2" ]; then
        echo -e "${RED}Missing Google Meet code${NC}"
        echo -e "   Usage: ./run.sh google-meet <meeting-code> [--no-obs] [--name \"Display Name\"]"
        exit 1
    fi

    MEETING_CODE="$2"
    shift 2

    echo -e "${YELLOW}Starting Google Meet Mode for meeting ${MEETING_CODE}...${NC}"

    activate_venv

    python -m src.meeting_platforms.google_meet_mode "$MEETING_CODE" "$@"
}

stop_all() {
    echo -e "${YELLOW}🛑 Stopping all Philosophy Avatar processes...${NC}"
    
    # Kill FastAPI server
    if [ -f "$SERVER_PID_FILE" ]; then
        SERVER_PID=$(cat "$SERVER_PID_FILE")
        if ps -p $SERVER_PID > /dev/null 2>&1; then
            kill $SERVER_PID 2>/dev/null
            echo -e "${GREEN}✅ Stopped FastAPI server (PID: $SERVER_PID)${NC}"
        fi
        rm -f "$SERVER_PID_FILE"
    fi
    
    # Kill any uvicorn processes for this project
    pkill -f "uvicorn src.server.main:app" 2>/dev/null && echo -e "${GREEN}✅ Killed uvicorn processes${NC}"
    
    # Kill voice interaction processes
    pkill -f "python -m src.voice_interaction" 2>/dev/null && echo -e "${GREEN}✅ Killed voice interaction processes${NC}"
    
    # Kill meeting mode processes
    pkill -f "python -m src.meeting_mode" 2>/dev/null && echo -e "${GREEN}✅ Killed meeting mode processes${NC}"
    
    # Kill Google Meet mode processes
    pkill -f "python -m src.meeting_platforms.google_meet_mode" 2>/dev/null && echo -e "${GREEN}✅ Killed Google Meet mode processes${NC}"
    
    # Kill any Python processes with avatar_window
    pkill -f "avatar_window" 2>/dev/null && echo -e "${GREEN}✅ Killed avatar window processes${NC}"
    
    # Kill any orphaned pyttsx3 processes
    pkill -f "pyttsx3" 2>/dev/null
    
    echo -e "${GREEN}✅ All processes stopped${NC}"
}

show_status() {
    echo -e "${BLUE}📊 Status:${NC}"
    echo ""
    
    # Ollama status
    if check_ollama; then
        echo -e "   Ollama:      ${GREEN}✅ Running${NC}"
    else
        echo -e "   Ollama:      ${RED}❌ Not running${NC}"
    fi
    
    # FastAPI server status
    if check_server; then
        echo -e "   FastAPI:     ${GREEN}✅ Running on http://localhost:8000${NC}"
    else
        echo -e "   FastAPI:     ${RED}❌ Not running${NC}"
    fi
    
    # Voice interaction status
    if pgrep -f "python -m src.voice_interaction" > /dev/null 2>&1; then
        echo -e "   Voice/Avatar: ${GREEN}✅ Running${NC}"
    elif pgrep -f "python -m src.meeting_mode" > /dev/null 2>&1; then
        echo -e "   Meeting Mode: ${GREEN}✅ Running${NC}"
    elif pgrep -f "python -m src.meeting_platforms.google_meet_mode" > /dev/null 2>&1; then
        echo -e "   Google Meet:  ${GREEN}✅ Running${NC}"
    else
        echo -e "   Voice/Avatar: ${YELLOW}⚪ Not running${NC}"
    fi
    
    echo ""
}

# =============================================================================
# Command Handler
# =============================================================================

print_header
check_venv

case "$1" in
    start)
        start_ollama
        start_server
        start_voice
        ;;
    server)
        start_ollama
        start_server
        echo ""
        echo -e "${GREEN}Server running in background. Use './run.sh stop' to stop.${NC}"
        ;;
    voice)
        start_ollama
        if ! check_server; then
            echo -e "${YELLOW}⚠️  FastAPI server not running. Starting it first...${NC}"
            start_server
        fi
        start_voice
        ;;
    meeting)
        start_ollama
        if ! check_server; then
            echo -e "${YELLOW}⚠️  FastAPI server not running. Starting it first...${NC}"
            start_server
        fi
        start_meeting
        ;;
    zoom-meeting)
        start_ollama
        if ! check_server; then
            echo -e "${YELLOW}⚠️  FastAPI server not running. Starting it first...${NC}"
            start_server
        fi
        start_zoom_meeting "$@"
        ;;
    google-meet)
        start_ollama
        if ! check_server; then
            echo -e "${YELLOW}⚠️  FastAPI server not running. Starting it first...${NC}"
            start_server
        fi
        start_google_meet "$@"
        ;;
    stop)
        stop_all
        ;;
    status)
        show_status
        ;;
    restart)
        stop_all
        sleep 2
        start_ollama
        start_server
        start_voice
        ;;
    *)
        echo -e "${YELLOW}Usage:${NC}"
        echo "  ./run.sh start           - Start everything (server + voice interaction)"
        echo "  ./run.sh server          - Start only FastAPI server (background)"
        echo "  ./run.sh voice           - Start voice interaction with avatar"
        echo "  ./run.sh meeting         - Start meeting mode (virtual camera + microphone)"
        echo "  ./run.sh zoom-meeting <id> [password] - Join Zoom meeting with avatars"
        echo "  ./run.sh google-meet <code> [--no-obs] [--name \"Name\"] - Join Google Meet (--no-obs = no OBS)"
        echo "  ./run.sh stop            - Stop all running instances"
        echo "  ./run.sh status          - Check status of all components"
        echo "  ./run.sh restart         - Restart everything"
        echo ""
        echo -e "${BLUE}Quick Start:${NC}"
        echo "  1. ./run.sh server  # Start the backend"
        echo "  2. ./run.sh voice   # Start talking to the avatar"
        echo ""
        ;;
esac


