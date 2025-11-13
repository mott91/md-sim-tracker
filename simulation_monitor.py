#!/usr/bin/env python3
"""
Integrated Simulation Monitor with SSH Cluster Support
Monitors local and remote MD simulations with live web interface
Remote simulations take priority over local ones (local duplicates are hidden)
"""

import os
import glob
import pandas as pd
import json
import time
import threading
import webbrowser
import re
import subprocess
import tempfile
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from flask import Flask, render_template_string, jsonify
import argparse

class SimulationMonitor:
    def __init__(self, base_dir="~/jl", remote_configs=None, local_interval=30, remote_interval=300):
        self.base_dir = Path(base_dir).expanduser()
        self.compounds = ["anthracene", "rubrene"]
        self.sim_types = ["dimer_vac", "dimer_mof", "monomers_mof"]
        self.running = False
        self.current_data = None
        self.remote_configs = remote_configs or []
        self.local_interval = local_interval  # Check local every 30 seconds
        self.remote_interval = remote_interval  # Check remote every 5 minutes by default
        self.last_remote_scan = 0  # Timestamp of last remote scan
        self.ssh_control_dir = None
        self._setup_ssh_multiplexing()

    def _setup_ssh_multiplexing(self):
        """Set up SSH connection multiplexing for efficient remote connections"""
        # Create a temporary directory for SSH control sockets
        self.ssh_control_dir = tempfile.mkdtemp(prefix="md_monitor_ssh_")
        print(f"SSH multiplexing enabled: {self.ssh_control_dir}")

    def _get_ssh_command_prefix(self, host):
        """Get SSH command with multiplexing options"""
        control_path = os.path.join(self.ssh_control_dir, f"ssh-{host.replace('@', '_').replace(':', '_')}")
        # ControlMaster=auto: automatically use existing connection or create new one
        # ControlPersist=10m: keep connection alive for 10 minutes after last use
        return [
            'ssh',
            '-o', 'ControlMaster=auto',
            '-o', f'ControlPath={control_path}',
            '-o', 'ControlPersist=10m',
            '-o', 'ConnectTimeout=10',
            '-o', 'ServerAliveInterval=60',
            '-o', 'ServerAliveCountMax=3',
            host
        ]

    def _cleanup_ssh_connections(self):
        """Clean up SSH control sockets"""
        if self.ssh_control_dir and os.path.exists(self.ssh_control_dir):
            try:
                import shutil
                shutil.rmtree(self.ssh_control_dir)
                print("SSH connections cleaned up")
            except Exception as e:
                print(f"Error cleaning up SSH: {e}")

    def scan_directories(self):
        """Scan all simulation directories (local and remote) and extract progress"""
        simulations = []
        current_time = time.time()

        # Check if it's time to scan remote (only scan every remote_interval seconds)
        should_scan_remote = (current_time - self.last_remote_scan) >= self.remote_interval

        # Scan remote directories FIRST (but only if interval has passed)
        remote_sim_keys = set()  # Track which simulations are on remote
        if should_scan_remote and self.remote_configs:
            for remote_config in self.remote_configs:
                print(f"Scanning remote: {remote_config['host']}:{remote_config['base_path']} "
                      f"(every {self.remote_interval}s)")
                remote_sims = self.scan_remote_directories(remote_config)
                simulations.extend(remote_sims)

                # Track remote simulation keys (compound, sim_type, base_name)
                for sim in remote_sims:
                    filename = sim['filename']
                    base_name = filename.replace('.en', '')
                    base_name = re.sub(r'-md-\d+$', '', base_name)
                    key = (sim['compound'], sim['simulation_type'], base_name)
                    remote_sim_keys.add(key)

            self.last_remote_scan = current_time

            # Cache remote results for next local-only scans
            self.cached_remote_sims = simulations.copy()
            self.cached_remote_keys = remote_sim_keys.copy()
        else:
            # Use cached remote results
            if hasattr(self, 'cached_remote_sims'):
                simulations.extend(self.cached_remote_sims)
                remote_sim_keys = self.cached_remote_keys

        # Always scan local directories (but exclude those found on remote)
        local_sims = self.scan_local_directories(exclude_keys=remote_sim_keys)
        simulations.extend(local_sims)
        
        # Group simulations by base name (remove -md-XX part)
        grouped_simulations = self.group_simulations(simulations)
        return grouped_simulations
    
    def scan_local_directories(self, exclude_keys=None):
        """Scan local simulation directories, excluding those in exclude_keys"""
        if exclude_keys is None:
            exclude_keys = set()
        
        simulations = []
        
        for compound in self.compounds:
            compound_dir = self.base_dir / compound
            if not compound_dir.exists():
                continue
                
            for sim_type in self.sim_types:
                sim_dir = compound_dir / sim_type
                if not sim_dir.exists():
                    continue
                
                # For dimer_vac, look in the shake subdirectory
                if sim_type == "dimer_vac":
                    shake_dir = sim_dir / "shake"
                    if shake_dir.exists():
                        en_files = list(shake_dir.glob("*.en"))
                    else:
                        en_files = list(sim_dir.glob("*.en"))  # Fallback to main dir
                else:
                    en_files = list(sim_dir.glob("*.en"))
                
                for en_file in en_files:
                    # Check if this simulation should be excluded
                    filename = en_file.name
                    base_name = filename.replace('.en', '')
                    base_name = re.sub(r'-md-\d+$', '', base_name)
                    key = (compound, sim_type, base_name)
                    
                    if key in exclude_keys:
                        print(f"  Skipping local {filename} (found on remote)")
                        continue
                    
                    sim_info = self.analyze_local_simulation(en_file, compound, sim_type)
                    if sim_info:
                        sim_info['location'] = 'local'
                        sim_info['host'] = 'localhost'
                        simulations.append(sim_info)
        
        return simulations
    
    def scan_remote_directories(self, remote_config):
        """Scan remote simulation directories via SSH"""
        simulations = []
        host = remote_config['host']
        base_path = remote_config['base_path']
        
        try:
            for compound in self.compounds:
                for sim_type in self.sim_types:
                    # Build remote path
                    if sim_type == "dimer_vac":
                        # Check for shake subdirectory first
                        remote_path = f"{base_path}/{compound}/{sim_type}/shake"
                        en_files = self.list_remote_files(host, remote_path, "*.en")
                        
                        if not en_files:
                            # Fallback to main dimer_vac directory
                            remote_path = f"{base_path}/{compound}/{sim_type}"
                            en_files = self.list_remote_files(host, remote_path, "*.en")
                    else:
                        remote_path = f"{base_path}/{compound}/{sim_type}"
                        en_files = self.list_remote_files(host, remote_path, "*.en")
                    
                    for en_file in en_files:
                        full_remote_path = f"{remote_path}/{en_file}"
                        sim_info = self.analyze_remote_simulation(host, full_remote_path, compound, sim_type)
                        if sim_info:
                            sim_info['location'] = 'remote'
                            sim_info['host'] = host
                            simulations.append(sim_info)
        
        except Exception as e:
            print(f"Error scanning remote {host}: {e}")
        
        return simulations
    
    def list_remote_files(self, host, remote_path, pattern):
        """List files matching pattern on remote host"""
        try:
            ssh_cmd = self._get_ssh_command_prefix(host)
            ssh_cmd.append(f'find {remote_path} -maxdepth 1 -name "{pattern}" -type f 2>/dev/null | xargs -I {{}} basename {{}}')
            result = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=30)

            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip().split('\n')
            return []
        except Exception as e:
            print(f"Error listing remote files: {e}")
            return []
    
    def get_remote_file_info(self, host, remote_path):
        """Get file info (size, mtime) from remote host"""
        try:
            ssh_cmd = self._get_ssh_command_prefix(host)
            ssh_cmd.append(f'stat -c "%s %Y" {remote_path} 2>/dev/null')
            result = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=30)

            if result.returncode == 0 and result.stdout.strip():
                size_str, mtime_str = result.stdout.strip().split()
                return int(size_str), int(mtime_str)
            return None, None
        except Exception as e:
            print(f"Error getting remote file info: {e}")
            return None, None
    
    def read_remote_file_sample(self, host, remote_path, lines=20):
        """Read first and last few lines from remote file"""
        try:
            # Get first and last lines in a single SSH call
            ssh_cmd = self._get_ssh_command_prefix(host)
            ssh_cmd.append(f'(head -n {lines} {remote_path}; echo "---SEPARATOR---"; tail -n {lines} {remote_path}; echo "---LINECOUNT---"; wc -l < {remote_path}) 2>/dev/null')
            result = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=30)

            if result.returncode == 0 and result.stdout.strip():
                content = result.stdout.strip()
                parts = content.split('---SEPARATOR---')
                if len(parts) >= 2:
                    first_lines = parts[0].strip().split('\n')
                    tail_and_count = parts[1].split('---LINECOUNT---')
                    last_lines = tail_and_count[0].strip().split('\n')
                    line_count = int(tail_and_count[1].strip()) if len(tail_and_count) > 1 else len(first_lines)

                    return first_lines, last_lines, line_count
            return [], [], 0
        except Exception as e:
            print(f"Error reading remote file: {e}")
            return [], [], 0
    
    def steps_to_time(self, steps):
        """Convert steps to simulation time (2 fs per step)"""
        # 2 femtoseconds per step
        femtoseconds = steps * 2
        picoseconds = femtoseconds / 1000
        nanoseconds = picoseconds / 1000
        
        if nanoseconds >= 1:
            return f"{nanoseconds:.2f} ns"
        elif picoseconds >= 1:
            return f"{picoseconds:.2f} ps"
        else:
            return f"{femtoseconds:.0f} fs"
    
    def analyze_remote_simulation(self, host, remote_path, compound, sim_type):
        """Analyze remote simulation file for progress"""
        try:
            # Get file info
            file_size, mtime = self.get_remote_file_info(host, remote_path)
            if file_size is None:
                return None
            
            last_modified = datetime.fromtimestamp(mtime)
            
            # Read file sample
            first_lines, last_lines, line_count = self.read_remote_file_sample(host, remote_path)
            
            if not first_lines or not last_lines:
                return None
            
            # Parse first and last lines
            first_line = first_lines[0].strip().split()
            last_line = last_lines[-1].strip().split()
            
            if len(first_line) < 1 or len(last_line) < 1:
                return None
            
            start_step = int(first_line[0])
            current_step = int(last_line[0])
            steps_completed = current_step - start_step
            
            # Determine status
            current_time = datetime.now()
            time_since_update = (current_time - last_modified).total_seconds()
            
            if time_since_update < 300:  # 5 minutes
                status = "running"
            elif time_since_update < 3600:  # 1 hour
                status = "recently_stopped"
            else:
                status = "stopped"
            
            # Parse energy values
            energy_data = {}
            if len(last_line) >= 12:
                try:
                    energy_data = {
                        'kinetic_energy': float(last_line[1]),
                        'potential_energy': float(last_line[2]),
                        'total_energy_1': float(last_line[3]),
                        'total_energy_2': float(last_line[4]),
                        'temperature': float(last_line[6]),
                        'pressure': float(last_line[11]) if len(last_line) > 11 else 0.0
                    }
                except (ValueError, IndexError):
                    energy_data = {}
            
            filename = Path(remote_path).name
            
            return {
                'compound': compound,
                'simulation_type': sim_type,
                'filename': filename,
                'filepath': remote_path,
                'start_step': start_step,
                'current_step': current_step,
                'steps_completed': steps_completed,
                'simulation_time': self.steps_to_time(steps_completed),
                'current_time': self.steps_to_time(current_step),
                'total_data_points': line_count,
                'last_modified': last_modified.isoformat(),
                'status': status,
                'time_since_update_sec': time_since_update,
                'file_size_mb': file_size / (1024*1024),
                'steps_per_hour': self.calculate_remote_rate(first_lines, last_lines),
                **energy_data
            }
            
        except Exception as e:
            print(f"Error analyzing remote {remote_path}: {e}")
            return None
    
    def calculate_remote_rate(self, first_lines, last_lines):
        """Calculate steps per hour for remote file"""
        try:
            if len(first_lines) < 5 or len(last_lines) < 5:
                return 0
            
            # Use sample from both ends to estimate rate
            first_step = int(first_lines[0].split()[0])
            first_end_step = int(first_lines[-1].split()[0])
            last_start_step = int(last_lines[0].split()[0])
            last_step = int(last_lines[-1].split()[0])
            
            # Estimate total steps and time progression
            steps_per_line = (first_end_step - first_step) / len(first_lines) if len(first_lines) > 1 else 2
            time_diff_hours = steps_per_line * len(first_lines) * 2 / 3600  # Assuming 2fs timestep
            
            return steps_per_line * 3600 / 2 if time_diff_hours > 0 else 0  # steps per hour
        except:
            return 0
    
    def analyze_local_simulation(self, en_file, compound, sim_type):
        """Analyze local simulation file for progress"""
        try:
            stat = en_file.stat()
            last_modified = datetime.fromtimestamp(stat.st_mtime)
            
            with open(en_file, 'r') as f:
                lines = f.readlines()
            
            if not lines:
                return None
            
            # Parse first and last lines
            first_line = lines[0].strip().split()
            last_line = lines[-1].strip().split()
            
            if len(first_line) < 1 or len(last_line) < 1:
                return None
            
            start_step = int(first_line[0])
            current_step = int(last_line[0])
            total_lines = len(lines)
            steps_completed = current_step - start_step
            
            # Determine status
            current_time = datetime.now()
            time_since_update = (current_time - last_modified).total_seconds()
            
            if time_since_update < 300:  # 5 minutes
                status = "running"
            elif time_since_update < 3600:  # 1 hour
                status = "recently_stopped"
            else:
                status = "stopped"
            
            # Parse energy values
            energy_data = {}
            if len(last_line) >= 12:
                try:
                    energy_data = {
                        'kinetic_energy': float(last_line[1]),
                        'potential_energy': float(last_line[2]),
                        'total_energy_1': float(last_line[3]),
                        'total_energy_2': float(last_line[4]),
                        'temperature': float(last_line[6]),
                        'pressure': float(last_line[11]) if len(last_line) > 11 else 0.0
                    }
                except (ValueError, IndexError):
                    energy_data = {}
            
            return {
                'compound': compound,
                'simulation_type': sim_type,
                'filename': en_file.name,
                'filepath': str(en_file),
                'start_step': start_step,
                'current_step': current_step,
                'steps_completed': steps_completed,
                'simulation_time': self.steps_to_time(steps_completed),
                'current_time': self.steps_to_time(current_step),
                'total_data_points': total_lines,
                'last_modified': last_modified.isoformat(),
                'status': status,
                'time_since_update_sec': time_since_update,
                'file_size_mb': stat.st_size / (1024*1024),
                'steps_per_hour': self.calculate_rate(en_file, lines) if lines else 0,
                **energy_data
            }
            
        except Exception as e:
            print(f"Error analyzing {en_file}: {e}")
            return None
    
    def calculate_rate(self, en_file, lines):
        """Calculate steps per hour based on recent progress"""
        if len(lines) < 10:
            return 0
        
        try:
            # Look at last 10 lines to estimate rate
            recent_lines = lines[-10:]
            first_recent = recent_lines[0].strip().split()
            last_recent = recent_lines[-1].strip().split()
            
            step_diff = int(last_recent[0]) - int(first_recent[0])
            time_diff_hours = len(recent_lines) * 2 / 3600  # Assuming 2fs timestep
            
            return step_diff / time_diff_hours if time_diff_hours > 0 else 0
        except:
            return 0
    
    def group_simulations(self, simulations):
        """Group simulations by base name (remove -md-XX suffixes)"""
        groups = defaultdict(list)
        
        for sim in simulations:
            # Extract base name by removing -md-XX pattern
            filename = sim['filename']
            # Remove .en extension first
            base_name = filename.replace('.en', '')
            # Remove -md-XX pattern (where XX is one or more digits)
            base_name = re.sub(r'-md-\d+$', '', base_name)
            
            # Create group key including location
            group_key = f"{sim['location']}_{sim['host']}_{sim['compound']}_{sim['simulation_type']}_{base_name}"
            groups[group_key].append(sim)
        
        grouped_results = []
        for group_key, sim_list in groups.items():
            # Combine multiple simulations into one entry
            grouped_sim = self.combine_simulations(sim_list, group_key)
            grouped_results.append(grouped_sim)
        
        return grouped_results
    
    def combine_simulations(self, sim_list, group_key):
        """Combine multiple simulation files into a single entry"""
        if len(sim_list) == 1:
            # Single file, just return as is but update display name
            sim = sim_list[0].copy()
            parts = group_key.split('_')
            sim['simulation_name'] = '_'.join(parts[4:])  # Remove location_host_compound_simtype prefix
            sim['file_count'] = 1
            return sim
        
        # Multiple files - combine them
        # Sort by current step to get the most recent one
        sim_list.sort(key=lambda x: x['current_step'], reverse=True)
        latest_sim = sim_list[0]
        
        # Calculate combined statistics
        total_steps = sum(sim['steps_completed'] for sim in sim_list)
        total_file_size = sum(sim['file_size_mb'] for sim in sim_list)
        total_data_points = sum(sim['total_data_points'] for sim in sim_list)
        
        # Find the most recent status
        status_priority = {'running': 3, 'recently_stopped': 2, 'stopped': 1}
        best_status = max(sim_list, key=lambda x: status_priority.get(x['status'], 0))['status']
        
        # Calculate average rate
        rates = [sim['steps_per_hour'] for sim in sim_list if sim['steps_per_hour']]
        avg_rate = sum(rates) / len(rates) if rates else 0
        
        # Create combined entry
        parts = group_key.split('_')
        combined = {
            'compound': latest_sim['compound'],
            'simulation_type': latest_sim['simulation_type'],
            'simulation_name': '_'.join(parts[4:]),  # Remove location_host_compound_simtype prefix
            'filename': f"{len(sim_list)} files ({latest_sim['filename']} + {len(sim_list)-1} more)",
            'filepath': latest_sim['filepath'],  # Use latest file path
            'start_step': min(sim['start_step'] for sim in sim_list),
            'current_step': latest_sim['current_step'],  # Use latest step
            'steps_completed': total_steps,
            'simulation_time': self.steps_to_time(total_steps),
            'current_time': latest_sim['current_time'],  # Use latest time
            'total_data_points': total_data_points,
            'last_modified': latest_sim['last_modified'],  # Use latest modification
            'status': best_status,
            'time_since_update_sec': min(sim['time_since_update_sec'] for sim in sim_list),
            'file_size_mb': total_file_size,
            'steps_per_hour': avg_rate,
            'file_count': len(sim_list),
            'location': latest_sim['location'],
            'host': latest_sim['host']
        }
        
        # Add energy data from the most recent/active simulation
        for key in ['kinetic_energy', 'potential_energy', 'total_energy_1', 'total_energy_2', 'temperature', 'pressure']:
            if key in latest_sim:
                combined[key] = latest_sim[key]
        
        return combined
    
    def update_data(self):
        """Update simulation data"""
        simulations = self.scan_directories()
        self.current_data = {
            'last_scan': datetime.now().isoformat(),
            'total_simulations': len(simulations),
            'simulations': simulations,
            'summary': self.generate_summary(simulations)
        }
        
        # Save to file for backup with error handling
        try:
            with open('simulation_status.json', 'w') as f:
                json.dump(self.current_data, f, indent=2, default=str)
        except Exception as e:
            print(f"Warning: Could not save status to JSON: {e}")
    
    def generate_summary(self, simulations):
        """Generate summary statistics"""
        if not simulations:
            return {}
        
        df = pd.DataFrame(simulations)
        
        # Convert numpy types to Python native types for JSON serialization
        summary = {
            'by_status': {k: int(v) for k, v in df['status'].value_counts().to_dict().items()},
            'by_compound': {k: int(v) for k, v in df['compound'].value_counts().to_dict().items()},
            'by_sim_type': {k: int(v) for k, v in df['simulation_type'].value_counts().to_dict().items()},
            'by_location': {k: int(v) for k, v in df['location'].value_counts().to_dict().items()},
            'by_host': {k: int(v) for k, v in df['host'].value_counts().to_dict().items()},
            'total_steps': int(df['steps_completed'].sum()),
            'total_file_size_mb': float(df['file_size_mb'].sum()),
            'avg_steps_per_hour': float(df['steps_per_hour'].mean()) if not df['steps_per_hour'].isna().all() else 0.0,
            'running_simulations': int(len(df[df['status'] == 'running'])),
            'recently_active': int(len(df[df['time_since_update_sec'] < 3600]))
        }
        
        return summary
    
    def monitoring_loop(self):
        """Continuous monitoring loop - local checked every local_interval, remote every remote_interval"""
        self.running = True
        while self.running:
            try:
                self.update_data()
                local_count = len([s for s in self.current_data['simulations'] if s['location'] == 'local'])
                remote_count = len([s for s in self.current_data['simulations'] if s['location'] == 'remote'])
                next_remote_in = int(self.remote_interval - (time.time() - self.last_remote_scan))
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Updated data - "
                      f"{self.current_data['total_simulations']} simulations "
                      f"(local: {local_count}, remote: {remote_count}), "
                      f"{self.current_data['summary'].get('running_simulations', 0)} running "
                      f"| Next remote scan in {next_remote_in}s")
                time.sleep(self.local_interval)  # Use local_interval for loop frequency
            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"Error in monitoring loop: {e}")
                time.sleep(self.local_interval)

    def stop_monitoring(self):
        """Stop the monitoring loop and clean up SSH connections"""
        self.running = False
        self._cleanup_ssh_connections()

# Flask Web App
app = Flask(__name__)
monitor = None

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>MD Simulation Monitor</title>
    <meta charset="utf-8">
    <meta http-equiv="refresh" content="30">
    <style>
        body { 
            font-family: 'Segoe UI', Arial, sans-serif; 
            margin: 0; 
            padding: 20px; 
            background-color: #f5f5f5; 
        }
        .header { 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px; 
            border-radius: 10px; 
            margin-bottom: 20px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }
        .summary { 
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        .summary-card {
            background: white;
            padding: 20px;
            border-radius: 8px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            text-align: center;
        }
        .summary-card h3 {
            margin: 0 0 10px 0;
            color: #333;
        }
        .summary-card .value {
            font-size: 2em;
            font-weight: bold;
            color: #667eea;
        }
        .simulations {
            background: white;
            border-radius: 10px;
            overflow: hidden;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }
        .simulations h2 {
            background: #667eea;
            color: white;
            margin: 0;
            padding: 20px;
        }
        table { 
            width: 100%; 
            border-collapse: collapse; 
        }
        th, td { 
            border-bottom: 1px solid #eee; 
            padding: 12px; 
            text-align: left; 
        }
        th { 
            background-color: #f8f9fa; 
            font-weight: 600;
        }
        tr:hover {
            background-color: #f8f9fa;
        }
        tr.completed {
            background-color: #d4edda;
        }
        tr.completed:hover {
            background-color: #c3e6cb;
        }
        .status {
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 0.85em;
            font-weight: bold;
        }
        .status-running { 
            background-color: #d4edda; 
            color: #155724; 
        }
        .status-recently_stopped { 
            background-color: #fff3cd; 
            color: #856404; 
        }
        .status-stopped { 
            background-color: #f8d7da; 
            color: #721c24; 
        }
        .location {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 0.8em;
            font-weight: bold;
        }
        .location-local {
            background-color: #e8f5e8;
            color: #2d5a2d;
        }
        .location-remote {
            background-color: #e3f2fd;
            color: #1565c0;
        }
        .progress-bar {
            width: 150px;
            height: 20px;
            background-color: #e9ecef;
            border-radius: 10px;
            overflow: hidden;
            position: relative;
        }
        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #28a745, #20c997);
            transition: width 0.3s ease;
        }
        .progress-fill.completed {
            background: linear-gradient(90deg, #218838, #17a2b8);
        }
        .completed-badge {
            position: absolute;
            right: 5px;
            top: 50%;
            transform: translateY(-50%);
            color: white;
            font-size: 0.75em;
            font-weight: bold;
            text-shadow: 0 0 3px rgba(0,0,0,0.3);
        }
        .refresh-info {
            position: fixed;
            top: 20px;
            right: 20px;
            background: rgba(0,0,0,0.8);
            color: white;
            padding: 10px 15px;
            border-radius: 5px;
            font-size: 0.9em;
        }
    </style>
</head>
<body>
    <div class="refresh-info">
        Auto-refresh: 30s | Last update: {{ data.last_scan[:19] }}
    </div>
    
    <div class="header">
        <h1>\U0001f9ea Molecular Dynamics Simulation Monitor</h1>
        <p>Monitoring local and cluster simulations (remote takes priority)</p>
        <p>Total simulations: {{ data.total_simulations }} | 
           Running: {{ data.summary.running_simulations }} |
           Recently active: {{ data.summary.recently_active }}</p>
        <p>Local: {{ data.summary.by_location.get('local', 0) }} | 
           Remote: {{ data.summary.by_location.get('remote', 0) }}</p>
    </div>
    
    <div class="summary">
        <div class="summary-card">
            <h3>Total Steps</h3>
            <div class="value">{{ "{:,}".format(data.summary.total_steps) }}</div>
        </div>
        <div class="summary-card">
            <h3>Data Size</h3>
            <div class="value">{{ "%.1f"|format(data.summary.total_file_size_mb) }} MB</div>
        </div>
        <div class="summary-card">
            <h3>Avg Rate</h3>
            <div class="value">{{ "%.0f"|format(data.summary.avg_steps_per_hour) }}/hr</div>
        </div>
        <div class="summary-card">
            <h3>Active Sims</h3>
            <div class="value">{{ data.summary.running_simulations }}</div>
        </div>
    </div>
    
    <div class="simulations">
        <h2>\U0001f4ca Simulation Details</h2>
        <table>
            <tr>
                <th>Location</th>
                <th>Compound</th>
                <th>Type</th>
                <th>Simulation</th>
                <th>Files</th>
                <th>Status</th>
                <th>Current Step</th>
                <th>Current Time</th>
                <th>Simulation Time</th>
                <th>File Size</th>
                <th>Rate (steps/hr)</th>
                <th>Last Update</th>
            </tr>
            {% for sim in data.simulations %}
            {% set ns_completed = sim.steps_completed * 2 / 1000000 %}
            {% set progress_percent = (ns_completed / 1.0 * 100) if ns_completed < 1.0 else 100 %}
            {% set is_completed = ns_completed >= 1.0 %}
            <tr{% if is_completed %} class="completed"{% endif %}>
                <td>
                    <span class="location location-{{ sim.location }}">
                        {{ sim.host if sim.location == 'remote' else 'local' }}
                    </span>
                </td>
                <td><strong>{{ sim.compound }}</strong></td>
                <td>{{ sim.simulation_type.replace('_', ' ').title() }}</td>
                <td>{{ sim.simulation_name if sim.simulation_name else sim.filename }}</td>
                <td>
                    {% if sim.file_count > 1 %}
                        <span style="background-color: #e3f2fd; padding: 2px 6px; border-radius: 12px; font-size: 0.85em;">
                            {{ sim.file_count }} files
                        </span>
                    {% else %}
                        1 file
                    {% endif %}
                </td>
                <td><span class="status status-{{ sim.status }}">{{ sim.status.replace('_', ' ').title() }}</span></td>
                <td>{{ "{:,}".format(sim.current_step) }}</td>
                <td>{{ sim.current_time }}</td>
                <td>
                    <div style="display: flex; align-items: center; gap: 10px;">
                        <div class="progress-bar">
                            <div class="progress-fill{% if is_completed %} completed{% endif %}" style="width: {{ progress_percent }}%"></div>
                            {% if is_completed %}
                            <span class="completed-badge">\u2713 DONE</span>
                            {% endif %}
                        </div>
                        <span style="{% if is_completed %}font-weight: bold; color: #28a745;{% endif %}">
                            {{ sim.simulation_time }}
                            {% if is_completed %}
                            <span style="font-size: 0.9em;"> ({{ "%.2f"|format(ns_completed) }} ns)</span>
                            {% endif %}
                        </span>
                    </div>
                </td>
                <td>{{ "%.1f"|format(sim.file_size_mb) }} MB</td>
                <td>{{ "%.0f"|format(sim.steps_per_hour) if sim.steps_per_hour else "N/A" }}</td>
                <td>{{ sim.last_modified[11:19] }}</td>
            </tr>
            {% endfor %}
        </table>
    </div>
</body>
</html>
"""

@app.route('/')
def dashboard():
    if monitor and monitor.current_data:
        return render_template_string(HTML_TEMPLATE, data=monitor.current_data)
    else:
        return "<h1>Loading...</h1><p>Scanning simulations, please wait...</p>"

@app.route('/api/data')
def api_data():
    if monitor and monitor.current_data:
        return jsonify(monitor.current_data)
    else:
        return jsonify({'error': 'No data available'})

@app.route('/api/status')
def api_status():
    return jsonify({
        'running': monitor.running if monitor else False,
        'timestamp': datetime.now().isoformat()
    })

def main():
    global monitor

    parser = argparse.ArgumentParser(description='Integrated MD Simulation Monitor with SSH Support')
    parser.add_argument('--base-dir', default='~/jl', help='Local base directory to scan')
    parser.add_argument('--port', type=int, default=5000, help='Web server port')
    parser.add_argument('--local-interval', type=int, default=30, help='Local update interval in seconds (default: 30)')
    parser.add_argument('--remote-interval', type=int, default=300, help='Remote update interval in seconds (default: 300/5min)')
    parser.add_argument('--interval', type=int, help='(Deprecated) Use --local-interval instead')
    parser.add_argument('--no-browser', action='store_true', help='Don\'t open browser automatically')
    parser.add_argument('--remote-host', action='append', help='Remote host (format: user@host)')
    parser.add_argument('--remote-path', action='append', help='Remote base path (corresponding to each remote-host)')

    args = parser.parse_args()

    # Support legacy --interval argument
    if args.interval:
        print(f"Warning: --interval is deprecated, use --local-interval and --remote-interval instead")
        args.local_interval = args.interval

    print("\U0001f9ea Starting MD Simulation Monitor with SSH Support (Optimized)...")
    print(f"\U0001f4c1 Local directory: {Path(args.base_dir).expanduser()}")
    print(f"\U0001f310 Web interface: http://localhost:{args.port}")
    print(f"\u23f1\ufe0f  Local scan interval: {args.local_interval} seconds")
    print(f"\U0001f5a5\ufe0f  Remote scan interval: {args.remote_interval} seconds ({args.remote_interval//60} minutes)")
    print(f"\U0001f50c SSH multiplexing: Enabled (reuses connections for efficiency)")
    
    # Setup remote configurations
    remote_configs = []
    if args.remote_host:
        remote_hosts = args.remote_host
        remote_paths = args.remote_path or []
        
        # If no paths provided, use default
        if not remote_paths:
            remote_paths = ['/scratch_rune03a/mot/calculations/jl'] * len(remote_hosts)
        
        # Ensure we have equal number of hosts and paths
        while len(remote_paths) < len(remote_hosts):
            remote_paths.append(remote_paths[0])  # Use first path as default
        
        for host, path in zip(remote_hosts, remote_paths):
            remote_configs.append({
                'host': host,
                'base_path': path
            })
            print(f"\U0001f5a5\ufe0f  Remote: {host}:{path}")
    
    # Add default cluster if no remote specified
    if not remote_configs:
        remote_configs.append({
            'host': 'mot@tci5',
            'base_path': '/scratch_rune03a/mot/calculations/jl'
        })
        print(f"\U0001f5a5\ufe0f  Default remote: mot@tci5:/scratch_rune03a/mot/calculations/jl")
    
    print("\u2139\ufe0f  Remote simulations take priority (local duplicates hidden)")

    # Initialize monitor with separate intervals
    monitor = SimulationMonitor(
        base_dir=args.base_dir,
        remote_configs=remote_configs,
        local_interval=args.local_interval,
        remote_interval=args.remote_interval
    )

    # Initial scan
    print("\U0001f4ca Performing initial scan...")
    monitor.update_data()

    # Start monitoring in background thread
    monitor_thread = threading.Thread(
        target=monitor.monitoring_loop,
        daemon=True
    )
    monitor_thread.start()
    
    # Start web server in background thread
    def start_web_server_wrapper():
        app.run(host='0.0.0.0', port=args.port, debug=False, use_reloader=False)
    
    web_thread = threading.Thread(
        target=start_web_server_wrapper,
        daemon=True
    )
    web_thread.start()
    
    # Wait a moment for server to start
    time.sleep(2)
    
    # Open browser
    if not args.no_browser:
        try:
            webbrowser.get('firefox').open(f'http://localhost:{args.port}')
            print("\U0001f98a Opened Firefox browser")
        except:
            try:
                webbrowser.open(f'http://localhost:{args.port}')
                print("\U0001f310 Opened default browser")
            except:
                print("\u274c Could not open browser automatically")
    
    print("\n\u2705 Monitor started successfully!")
    print("Monitoring both local and remote simulations (remote priority)")
    print("Press Ctrl+C to stop monitoring\n")
    
    try:
        # Keep main thread alive
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\U0001f6d1 Stopping monitor...")
        monitor.stop_monitoring()
        print("\u2705 Monitor stopped")

if __name__ == "__main__":
    main()
