#!/bin/bash
# MD Simulation Monitor - Complete Setup and Launch Script with SSH Support

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
MONITOR_DIR="$HOME/jl"
PORT=5000
LOCAL_INTERVAL=30
REMOTE_INTERVAL=300

print_header() {
    echo -e "${BLUE}"
    echo "\u2554\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2557"
    echo "\u2551                  MD Simulation Monitor                       \u2551"
    echo "\u2551           Anthracene & Rubrene Tracker with SSH             \u2551"
    echo "\u255a\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u255d"
    echo -e "${NC}"
}

print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_requirements() {
    print_status "Checking requirements..."
    
    # Check if we're in the right directory
    if [ ! -d "$MONITOR_DIR" ]; then
        print_error "Directory $MONITOR_DIR does not exist!"
        print_error "Please ensure your simulation directories are at $MONITOR_DIR/{anthracene,rubrene}"
        exit 1
    fi
    
    # Check for Python 3
    if ! command -v python3 &> /dev/null; then
        print_error "Python 3 is required but not installed"
        exit 1
    fi
    
    # Check for pip
    if ! python3 -m pip --version &> /dev/null; then
        print_error "pip is required but not available"
        exit 1
    fi
    
    print_status "Requirements check passed \u2713"
}

install_dependencies() {
    print_status "Installing Python dependencies..."
    
    # Create requirements file
    cat > requirements.txt << EOF
pandas>=1.3.0
flask>=2.0.0
pathlib
EOF
    
    # Install dependencies
    python3 -m pip install --user -r requirements.txt
    
    print_status "Dependencies installed \u2713"
}

setup_monitor() {
    print_status "Setting up simulation monitor..."
    
    # Create the monitor script if it doesn't exist
    if [ ! -f "simulation_monitor.py" ]; then
        print_warning "simulation_monitor.py not found in current directory"
        print_warning "Please ensure the Python script is in the same directory as this shell script"
        exit 1
    fi
    
    # Make it executable
    chmod +x simulation_monitor.py
    
    print_status "Monitor setup complete \u2713"
}

check_ssh_connection() {
    local host="${REMOTE_HOST:-mot@tci5}"
    
    # Skip SSH check if no remote host specified
    if [ "$host" = "" ]; then
        print_status "No remote host specified, skipping SSH check"
        return 0
    fi
    
    print_status "Testing SSH connection to $host..."
    
    # Test SSH connection
    if ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" 'echo "SSH connection successful"' >/dev/null 2>&1; then
        print_status "SSH connection to $host successful \u2713"
    else
        print_warning "SSH connection to $host failed!"
        print_warning "Please ensure:"
        print_warning "  - SSH key authentication is set up"
        print_warning "  - The host is reachable"
        print_warning "  - You can run: ssh $host"
        echo ""
        read -p "Continue anyway? (y/N): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            print_error "Aborted due to SSH connection issues"
            exit 1
        fi
    fi
}

check_simulations() {
    print_status "Checking for simulation directories..."
    
    found_sims=0
    for compound in anthracene rubrene; do
        compound_dir="$MONITOR_DIR/$compound"
        if [ -d "$compound_dir" ]; then
            print_status "Found $compound directory"
            for sim_type in dimer_vac dimer_mof monomers_mof; do
                sim_dir="$compound_dir/$sim_type"
                if [ -d "$sim_dir" ]; then
                    # For dimer_vac, check in shake subdirectory
                    if [ "$sim_type" = "dimer_vac" ]; then
                        shake_dir="$sim_dir/shake"
                        if [ -d "$shake_dir" ]; then
                            en_files=$(find "$shake_dir" -name "*.en" | wc -l)
                            if [ $en_files -gt 0 ]; then
                                print_status "  - $sim_type/shake: $en_files .en files"
                                found_sims=$((found_sims + en_files))
                            fi
                        else
                            # Fallback to main directory
                            en_files=$(find "$sim_dir" -name "*.en" | wc -l)
                            if [ $en_files -gt 0 ]; then
                                print_status "  - $sim_type: $en_files .en files"
                                found_sims=$((found_sims + en_files))
                            fi
                        fi
                    else
                        # For other sim types, check main directory
                        en_files=$(find "$sim_dir" -name "*.en" | wc -l)
                        if [ $en_files -gt 0 ]; then
                            print_status "  - $sim_type: $en_files .en files"
                            found_sims=$((found_sims + en_files))
                        fi
                    fi
                fi
            done
        else
            print_warning "Directory $compound_dir not found"
        fi
    done
    
    if [ $found_sims -eq 0 ]; then
        print_error "No .en files found in simulation directories!"
        print_error "Expected structure: $MONITOR_DIR/{anthracene,rubrene}/{dimer_vac/shake,dimer_mof,monomers_mof}/*.en"
        exit 1
    fi
    
    print_status "Found $found_sims simulation files \u2713"
}

start_monitor() {
    print_status "Starting simulation monitor..."

    # Kill any existing instances
    pkill -f "simulation_monitor.py" 2>/dev/null || true

    # Build command line arguments
    MONITOR_ARGS="--base-dir $MONITOR_DIR --port $PORT --local-interval $LOCAL_INTERVAL --remote-interval $REMOTE_INTERVAL"

    # Add remote settings if specified
    if [ -n "$REMOTE_HOST" ] && [ "$REMOTE_HOST" != "" ]; then
        MONITOR_ARGS="$MONITOR_ARGS --remote-host $REMOTE_HOST --remote-path $REMOTE_PATH"
    fi

    # Add no-browser flag if requested
    if [ "$NO_BROWSER" = true ]; then
        MONITOR_ARGS="$MONITOR_ARGS --no-browser"
    fi

    # Start the monitor
    echo -e "${BLUE}"
    echo "Monitor Configuration (SSH Optimized):"
    echo "  Local Directory: $MONITOR_DIR"
    if [ -n "$REMOTE_HOST" ] && [ "$REMOTE_HOST" != "" ]; then
        echo "  Remote Host: $REMOTE_HOST"
        echo "  Remote Path: $REMOTE_PATH"
    else
        echo "  Remote Host: mot@tci5 (default)"
        echo "  Remote Path: /scratch_rune03a/mot/calculations/jl (default)"
    fi
    echo "  Web Interface: http://localhost:$PORT"
    echo "  Local Scan Interval: ${LOCAL_INTERVAL}s"
    echo "  Remote Scan Interval: ${REMOTE_INTERVAL}s ($(($REMOTE_INTERVAL / 60)) minutes)"
    echo "  SSH Multiplexing: Enabled (connection reuse)"
    echo "  Browser: Will attempt to open Firefox"
    echo -e "${NC}"

    print_status "Launching monitor (press Ctrl+C to stop)..."
    sleep 2

    python3 simulation_monitor.py $MONITOR_ARGS
}

create_desktop_shortcut() {
    DESKTOP_FILE="$HOME/Desktop/MD_Simulation_Monitor.desktop"
    SCRIPT_PATH="$(pwd)/start_monitor.sh"
    
    cat > "$DESKTOP_FILE" << EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=MD Simulation Monitor
Comment=Monitor molecular dynamics simulations
Exec=$SCRIPT_PATH
Icon=applications-science
Terminal=true
Categories=Science;Education;
EOF
    
    chmod +x "$DESKTOP_FILE"
    print_status "Desktop shortcut created at $DESKTOP_FILE"
}

show_usage() {
    echo "Usage: $0 [OPTIONS]"
    echo ""
    echo "Options:"
    echo "  -h, --help                   Show this help message"
    echo "  -d, --dir DIR                Set local monitoring directory (default: $HOME/jl)"
    echo "  -p, --port PORT              Set web server port (default: 5000)"
    echo "  -l, --local-interval SEC     Local scan interval in seconds (default: 30)"
    echo "  --remote-interval SEC        Remote scan interval in seconds (default: 300/5min)"
    echo "  -i, --interval SEC           (Deprecated) Set local interval"
    echo "  -r, --remote HOST            Add remote host (format: user@hostname)"
    echo "  --remote-path PATH           Remote base path (default: /scratch_rune03a/mot/calculations/jl)"
    echo "  --setup-only                 Only setup dependencies, don't start monitor"
    echo "  --no-browser                 Don't open browser automatically"
    echo "  --desktop-shortcut           Create desktop shortcut"
    echo ""
    echo "Examples:"
    echo "  $0                                              # Monitor local + default cluster"
    echo "  $0 -r mot@tci5                                  # Monitor local + mot@tci5"
    echo "  $0 -r mot@tci5 --remote-path /path              # Monitor with custom remote path"
    echo "  $0 -d ~/my_sims -p 8080 -l 60                   # Custom local settings"
    echo "  $0 --local-interval 30 --remote-interval 600    # Check remote every 10 minutes"
    echo "  $0 -r \"\"                                        # Monitor only local (no cluster)"
    echo ""
    echo "SSH Optimization:"
    echo "  This monitor now uses SSH connection multiplexing to reduce cluster load."
    echo "  Remote systems are scanned less frequently (default: every 5 minutes)."
    echo "  Local systems are scanned more frequently (default: every 30 seconds)."
}

# Parse command line arguments
SETUP_ONLY=false
NO_BROWSER=false
CREATE_SHORTCUT=false
REMOTE_HOST=""
REMOTE_PATH="/scratch_rune03a/mot/calculations/jl"

while [[ $# -gt 0 ]]; do
    case $1 in
        -h|--help)
            show_usage
            exit 0
            ;;
        -d|--dir)
            MONITOR_DIR="$2"
            shift 2
            ;;
        -p|--port)
            PORT="$2"
            shift 2
            ;;
        -l|--local-interval)
            LOCAL_INTERVAL="$2"
            shift 2
            ;;
        --remote-interval)
            REMOTE_INTERVAL="$2"
            shift 2
            ;;
        -i|--interval)
            print_warning "The -i/--interval option is deprecated. Use -l/--local-interval instead."
            LOCAL_INTERVAL="$2"
            shift 2
            ;;
        -r|--remote)
            REMOTE_HOST="$2"
            shift 2
            ;;
        --remote-path)
            REMOTE_PATH="$2"
            shift 2
            ;;
        --setup-only)
            SETUP_ONLY=true
            shift
            ;;
        --no-browser)
            NO_BROWSER=true
            shift
            ;;
        --desktop-shortcut)
            CREATE_SHORTCUT=true
            shift
            ;;
        *)
            print_error "Unknown option: $1"
            show_usage
            exit 1
            ;;
    esac
done

# Main execution
main() {
    print_header
    
    check_requirements
    install_dependencies
    setup_monitor
    check_ssh_connection
    check_simulations
    
    if [ "$CREATE_SHORTCUT" = true ]; then
        create_desktop_shortcut
    fi
    
    if [ "$SETUP_ONLY" = true ]; then
        print_status "Setup complete! Run without --setup-only to start monitoring."
        exit 0
    fi
    
    start_monitor
}

# Trap to clean up on exit
trap 'echo -e "\n${YELLOW}Cleaning up...${NC}"; pkill -f "simulation_monitor.py" 2>/dev/null || true; exit 0' INT TERM

# Run main function
main "$@"

# Additional helper scripts
cat > stop_monitor.sh << 'EOF'
#!/bin/bash
echo "Stopping MD Simulation Monitor..."
pkill -f "simulation_monitor.py" 2>/dev/null || true
echo "Monitor stopped."
EOF

chmod +x stop_monitor.sh

cat > check_status.sh << 'EOF'
#!/bin/bash
if pgrep -f "simulation_monitor.py" > /dev/null; then
    echo "\u2705 MD Simulation Monitor is running"
    echo "\U0001f310 Web interface: http://localhost:5000"
    echo "\U0001f4ca Process info:"
    ps aux | grep simulation_monitor.py | grep -v grep
else
    echo "\u274c MD Simulation Monitor is not running"
    echo "Run ./start_monitor.sh to start"
fi
EOF

chmod +x check_status.sh

print_status "Additional scripts created:"
print_status "  - stop_monitor.sh: Stop the monitor"
print_status "  - check_status.sh: Check if monitor is running"
print_status "  - requirements.txt: Python dependencies list"
