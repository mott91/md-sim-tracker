# MD Simulation Monitor

A real-time web-based monitoring system for Molecular Dynamics simulations with task management, supporting both local and remote (SSH) cluster monitoring.

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.7+-blue.svg)

## Features

- \U0001f9ea **Multi-compound monitoring** - Track anthracene and rubrene MD simulations
- \U0001f310 **Live web dashboard** - Real-time updates with auto-refresh every 30 seconds
- \U0001f5a5\ufe0f **Remote cluster support** - Monitor simulations on SSH-accessible clusters
- \U0001f50c **SSH optimization** - Connection multiplexing & smart polling intervals reduce cluster load
- \U0001f4cb **Task management** - Create, track, and manage simulation to-do lists
- \u23f1\ufe0f **Time conversion** - Automatic conversion of steps to ns/ps/fs (2 fs per step)
- \u2705 **Progress tracking** - Visual progress bars with 1 ns goal indicators
- \U0001f3af **Priority system** - Organize tasks by priority (high/medium/low)
- \U0001f504 **Auto-matching** - Tasks automatically link to running simulations
- \U0001f4be **Persistent data** - Tasks and status saved to JSON files

## Screenshots

### Main Dashboard
- View all active and stopped simulations
- Color-coded status indicators (green=running, yellow=recent, red=stopped)
- Completed simulations (\u22651ns) highlighted in green

### Task Management
- Add custom simulation tasks
- Track progress against targets
- Automatic completion detection

## Installation

### Requirements

- Python 3.7 or higher
- SSH access to remote clusters (optional)
- Modern web browser (Firefox recommended)

### Dependencies

```bash
pandas>=1.3.0
flask>=2.0.0
matplotlib>=3.3.0
seaborn>=0.11.0
```

### Setup

1. **Clone the repository:**
```bash
git clone https://github.com/YOUR_USERNAME/md-simulation-monitor.git
cd md-simulation-monitor
```

2. **Install dependencies:**
```bash
pip install -r requirements.txt
```

3. **Run the setup script:**
```bash
chmod +x startup_script.sh
./startup_script.sh
```

The setup script will:
- Check all requirements
- Install Python dependencies
- Verify simulation directories
- Test SSH connections
- Start the monitoring service

## Usage

### Quick Start

Start monitoring with default settings:

```bash
python3 simulation_monitor.py
```

This will:
- Monitor local simulations at `~/jl`
- Connect to default remote cluster (`mot@tci5`)
- Launch web dashboard at `http://localhost:5000`
- Open Firefox automatically

### Command Line Options

```bash
# Custom local directory
python3 simulation_monitor.py --base-dir /path/to/simulations

# Custom remote host and path
python3 simulation_monitor.py --remote-host user@hostname --remote-path /remote/path

# Multiple remote hosts
python3 simulation_monitor.py --remote-host user@host1 --remote-host user@host2

# Custom port and scan intervals
python3 simulation_monitor.py --port 8080 --local-interval 30 --remote-interval 600

# Monitor local only (no remote)
python3 simulation_monitor.py --remote-host ""

# Don't open browser automatically
python3 simulation_monitor.py --no-browser
```

### Using the Startup Script

The startup script provides additional convenience features:

```bash
# Full setup with defaults
./startup_script.sh

# Custom settings
./startup_script.sh -d ~/my_sims -p 8080 -i 60

# With custom remote
./startup_script.sh -r user@cluster --remote-path /scratch/simulations

# Setup only (don't start monitoring)
./startup_script.sh --setup-only

# Create desktop shortcut
./startup_script.sh --desktop-shortcut

# Show help
./startup_script.sh --help
```

### Helper Scripts

After running the startup script, you'll have:

```bash
# Stop the monitor
./stop_monitor.sh

# Check monitor status
./check_status.sh
```

## Task Management

### Adding Tasks

Add simulation tasks via the web interface:

1. Select **compound** (anthracene or rubrene)
2. Select **simulation type** (dimer_vac, dimer_mof, or monomers_mof)
3. Enter a **description** (e.g., "Production run at 300K")
4. Set **target time** in nanoseconds (default: 1.0 ns)
5. Choose **priority** (low, medium, high)
6. Click **\u2795 Add Task**

### Task Features

- **Auto-matching**: Tasks automatically detect matching running simulations
- **Auto-completion**: Tasks marked as done when simulation reaches target
- **Manual completion**: Mark tasks done with \u2713 button
- **Delete tasks**: Remove tasks with \u2717 button
- **Persistent storage**: Tasks saved to `simulation_tasks.json`

### Task Status Colors

- \U0001f534 **Pending** - Not yet started
- \U0001f7e1 **Running** - Matched simulation is active
- \U0001f7e2 **Done** - Target reached or manually completed
- \u26aa **Completed** - Previously marked as done

## Project Structure

```
md-simulation-monitor/
\u251c\u2500\u2500 simulation_monitor.py      # Main monitoring application
\u251c\u2500\u2500 dashboard.py               # Static report generator
\u251c\u2500\u2500 startup_script.sh          # Setup and launch script
\u251c\u2500\u2500 requirements.txt           # Python dependencies
\u251c\u2500\u2500 README.md                  # This file
\u251c\u2500\u2500 simulation_status.json     # Auto-generated: current status
\u2514\u2500\u2500 simulation_tasks.json      # Auto-generated: task list
```

## Directory Structure

The monitor expects simulations organized as follows:

```
~/jl/                          # Base directory (configurable)
\u251c\u2500\u2500 anthracene/
\u2502   \u251c\u2500\u2500 dimer_vac/
\u2502   \u2502   \u2514\u2500\u2500 shake/            # Vacuum dimer simulations here
\u2502   \u2502       \u251c\u2500\u2500 *.en          # Energy files
\u2502   \u2502       \u2514\u2500\u2500 ...
\u2502   \u251c\u2500\u2500 dimer_mof/            # MOF dimer simulations
\u2502   \u2502   \u251c\u2500\u2500 *.en
\u2502   \u2502   \u2514\u2500\u2500 ...
\u2502   \u2514\u2500\u2500 monomers_mof/         # MOF monomer simulations
\u2502       \u251c\u2500\u2500 *.en
\u2502       \u2514\u2500\u2500 ...
\u2514\u2500\u2500 rubrene/
    \u251c\u2500\u2500 dimer_vac/
    \u251c\u2500\u2500 dimer_mof/
    \u2514\u2500\u2500 monomers_mof/
```

### File Naming Convention

Energy files (`.en`) should follow the pattern:
- `compound_simtype-md-XX.en` where XX is the continuation number
- Example: `anthracene_dimer_mof-md-01.en`, `anthracene_dimer_mof-md-02.en`, etc.

Files with the same base name are automatically grouped and combined.

## Remote Monitoring

### SSH Setup

For remote cluster monitoring:

1. **Set up SSH key authentication:**
```bash
ssh-keygen -t rsa -b 4096
ssh-copy-id user@remote-host
```

2. **Test connection:**
```bash
ssh user@remote-host 'echo "Connection successful"'
```

3. **Ensure remote directory structure matches local structure**

### Remote Priority

Remote simulations take priority over local ones. If a simulation is found on a remote cluster, the local version will be hidden from the dashboard to avoid duplicates.

### SSH Optimization

The monitor uses advanced SSH techniques to minimize cluster load:

**1. Connection Multiplexing (ControlMaster)**
- Single persistent SSH connection per remote host
- All subsequent commands reuse the same connection
- Eliminates authentication overhead for each command
- Connections persist for 10 minutes after last use

**2. Smart Polling Intervals**
- Local simulations: Scanned every 30 seconds (default)
- Remote simulations: Scanned every 5 minutes (default)
- Remote results cached between scans
- Configurable via `--local-interval` and `--remote-interval`

**3. Efficient Data Collection**
- Single SSH call combines multiple operations (head, tail, wc)
- Minimal data transfer (only first/last 20 lines)
- Batch processing of all files in one scan

**Impact:** Instead of 30+ SSH connections every 30 seconds, the monitor now makes:
- 1 connection establishment per host (reused)
- 3 SSH commands per file every 5 minutes (not 30 seconds)
- ~90% reduction in SSH overhead for typical setups

**Configuration Examples:**
```bash
# Check remote every 10 minutes instead of 5
python3 simulation_monitor.py --remote-interval 600

# More frequent remote checks (every 2 minutes)
python3 simulation_monitor.py --remote-interval 120

# Very infrequent remote checks (every 30 minutes)
python3 simulation_monitor.py --remote-interval 1800
```

## Energy File Format

The monitor expects `.en` files with space-separated columns:

```
step kinetic_energy potential_energy total_energy_1 total_energy_2 ... temperature ... pressure
2    354.60         7.73              -34742.66      -34785.29      ... 42.63       ... 0.25
4    355.12         7.85              -34743.10      -34786.01      ... 42.70       ... 0.26
...
```

Minimum required columns:
- Column 0: Step number
- Column 1: Kinetic energy
- Column 2: Potential energy
- Column 3: Total energy (primary)
- Column 6: Temperature
- Column 11: Pressure

## API Endpoints

The web server provides REST API endpoints:

### GET Endpoints

- `GET /` - Main dashboard (HTML)
- `GET /api/data` - Complete simulation data (JSON)
- `GET /api/status` - Monitor status and timestamp (JSON)

### POST Endpoints

- `POST /api/tasks/add` - Add new task
  ```json
  {
    "compound": "anthracene",
    "sim_type": "dimer_mof",
    "description": "Production run",
    "target_ns": 1.0,
    "priority": "high"
  }
  ```

- `POST /api/tasks/complete` - Mark task complete
  ```json
  {
    "task_id": "1696789012345"
  }
  ```

- `POST /api/tasks/delete` - Delete task
  ```json
  {
    "task_id": "1696789012345"
  }
  ```

## Static Reports

Generate static HTML reports and plots:

```bash
# Generate HTML report
python3 dashboard.py

# Generate plots
python3 dashboard.py --update-plots

# Custom output
python3 dashboard.py --status-file custom_status.json --html-report custom_report.html

# Set up automated scanning with cron
python3 dashboard.py --setup-cron
```

## Configuration

### Time Conversion

- 1 step = 2 femtoseconds
- Automatic unit selection (fs \u2192 ps \u2192 ns)
- Progress bars target 1 ns by default

### Status Detection

Simulations are classified as:
- **Running**: Modified within last 5 minutes
- **Recently Stopped**: Modified within last hour
- **Stopped**: Modified over an hour ago

### Update Intervals

- **Local scans**: Every 30 seconds by default (configurable via `--local-interval`)
- **Remote scans**: Every 5 minutes (300 seconds) by default (configurable via `--remote-interval`)
- Remote results are cached and reused between scans for efficiency
- Legacy `--interval` option is deprecated but still supported for backward compatibility

## Troubleshooting

### Monitor won't start

```bash
# Check if port is already in use
lsof -i :5000

# Kill existing process
pkill -f simulation_monitor.py

# Try a different port
python3 simulation_monitor.py --port 8080
```

### SSH connection fails

```bash
# Test SSH manually
ssh user@remote-host

# Check SSH config
cat ~/.ssh/config

# Verify remote path exists
ssh user@remote-host "ls -la /remote/path"
```

### No simulations found

```bash
# Verify directory structure
ls -R ~/jl

# Check for .en files
find ~/jl -name "*.en"

# Verify file permissions
ls -l ~/jl/anthracene/dimer_mof/*.en
```

### Tasks not persisting

```bash
# Check file permissions
ls -l simulation_tasks.json

# Verify JSON is valid
python3 -m json.tool simulation_tasks.json
```

## Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

### Development Setup

```bash
# Clone your fork
git clone https://github.com/YOUR_USERNAME/md-simulation-monitor.git

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install in development mode
pip install -e .
```

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

- Built for monitoring LAMMPS/GROMACS molecular dynamics simulations
- Designed for organic semiconductor research (anthracene, rubrene)
- Inspired by the need for efficient cluster + local monitoring

## Citation

If you use this software in your research, please cite:

```bibtex
@software{md_simulation_monitor,
  title = {MD Simulation Monitor},
  author = {Your Name},
  year = {2025},
  url = {https://github.com/YOUR_USERNAME/md-simulation-monitor}
}
```

## Support

- \U0001f4e7 Email: your.email@example.com
- \U0001f41b Issues: [GitHub Issues](https://github.com/YOUR_USERNAME/md-simulation-monitor/issues)
- \U0001f4ac Discussions: [GitHub Discussions](https://github.com/YOUR_USERNAME/md-simulation-monitor/discussions)

## Roadmap

Future features under consideration:

- [ ] Performance analytics and graphs
- [ ] Email/Slack notifications
- [ ] Resource monitoring (CPU/memory)
- [ ] Advanced task dependencies
- [ ] Energy visualization plots
- [ ] Remote simulation control
- [ ] Multi-user collaboration
- [ ] PDF report generation

---

**Made with \u2764\ufe0f for the computational chemistry community**
