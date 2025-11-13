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
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from flask import Flask, render_template_string, jsonify, request
import argparse

class SimulationMonitor:
    def __init__(self, base_dir="~/jl", remote_configs=None, tasks_file="simulation_tasks.json", 
                 email_recipient="csav4386@student.uibk.ac.at", email_enabled=True):
        self.base_dir = Path(base_dir).expanduser()
        self.compounds = ["anthracene", "rubrene"]
        self.sim_types = ["dimer_vac", "dimer_mof", "monomers_mof"]
        self.running = False
        self.current_data = None
        self.remote_configs = remote_configs or []
        self.tasks_file = tasks_file
        self.tasks = self.load_tasks()
        self.email_recipient = email_recipient
        self.email_enabled = email_enabled
        self.notification_history_file = "notification_history.json"
        self.notification_history = self.load_notification_history()
    
    def load_notification_history(self):
        """Load notification history to avoid duplicate emails"""
        try:
            if Path(self.notification_history_file).exists():
                with open(self.notification_history_file, 'r') as f:
                    return json.load(f)
            return {}
        except Exception as e:
            print(f"Error loading notification history: {e}")
            return {}
    
    def save_notification_history(self):
        """Save notification history"""
        try:
            with open(self.notification_history_file, 'w') as f:
                json.dump(self.notification_history, f, indent=2)
        except Exception as e:
            print(f"Error saving notification history: {e}")
    
    def send_email_notification(self, subject, body):
        """Send email notification using local mail command"""
        if not self.email_enabled:
            return False
        
        try:
            # Using the mail command (requires mailutils or similar)
            process = subprocess.Popen(
                ['mail', '-s', subject, self.email_recipient],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            process.communicate(input=body.encode())
            print(f"\u2709\ufe0f  Email sent: {subject}")
            return True
        except Exception as e:
            print(f"Warning: Could not send email: {e}")
            print(f"Subject: {subject}")
            print(f"Body: {body}")
            return False
    
    def check_and_notify(self, simulations):
        """Check for completed or stopped simulations and send notifications"""
        if not self.email_enabled:
            return
        
        for sim in simulations:
            # Create unique identifier for this simulation state
            sim_id = f"{sim['location']}_{sim['compound']}_{sim['simulation_type']}_{sim.get('simulation_name', sim['filename'])}"
            
            # Check if simulation completed (>= 1 ns)
            ns_completed = sim['steps_completed'] * 2 / 1000000
            if ns_completed >= 1.0:
                notify_key = f"{sim_id}_completed"
                if notify_key not in self.notification_history:
                    subject = f"\u2705 Simulation Completed: {sim['compound']} {sim['simulation_type']}"
                    body = f"""
Simulation has reached 1 ns target!

Compound: {sim['compound']}
Type: {sim['simulation_type']}
Location: {sim['location']} ({sim['host']})
Simulation Time: {sim.get('simulation_time', 'N/A')}
Current Step: {sim['current_step']:,}
File Size: {sim['file_size_mb']:.1f} MB

Status: COMPLETED
Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
                    if self.send_email_notification(subject, body):
                        self.notification_history[notify_key] = datetime.now().isoformat()
                        self.save_notification_history()
            
            # Check if simulation stopped unexpectedly (was running, now stopped)
            elif sim['status'] == 'stopped':
                notify_key = f"{sim_id}_stopped_{sim['last_modified']}"
                if notify_key not in self.notification_history:
                    # Only notify if it was recently active (< 24 hours since last update)
                    if sim['time_since_update_sec'] > 3600 and sim['time_since_update_sec'] < 86400:
                        subject = f"\u26a0\ufe0f  Simulation Stopped: {sim['compound']} {sim['simulation_type']}"
                        body = f"""
Simulation has stopped running.

Compound: {sim['compound']}
Type: {sim['simulation_type']}
Location: {sim['location']} ({sim['host']})
Current Step: {sim['current_step']:,}
Simulation Time: {sim.get('simulation_time', 'N/A')}
Last Modified: {sim['last_modified']}
Time Since Update: {sim['time_since_update_sec']/3600:.1f} hours

Status: STOPPED
Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
                        if self.send_email_notification(subject, body):
                            self.notification_history[notify_key] = datetime.now().isoformat()
                            self.save_notification_history()
    
    def load_tasks(self):
        """Load manual tasks from JSON file"""
        try:
            if Path(self.tasks_file).exists():
                with open(self.tasks_file, 'r') as f:
                    return json.load(f)
            return []
        except Exception as e:
            print(f"Error loading tasks: {e}")
            return []
    
    def save_tasks(self):
        """Save tasks to JSON file"""
        try:
            with open(self.tasks_file, 'w') as f:
                json.dump(self.tasks, f, indent=2)
        except Exception as e:
            print(f"Error saving tasks: {e}")
    
    def add_task(self, compound, sim_type, description, target_ns=1.0, priority="medium"):
        """Add a new simulation task"""
        task = {
            'id': str(int(time.time() * 1000)),  # Unique ID based on timestamp
            'compound': compound,
            'simulation_type': sim_type,
            'description': description,
            'target_ns': target_ns,
            'priority': priority,
            'created_at': datetime.now().isoformat(),
            'completed': False,
            'notes': []
        }
        self.tasks.append(task)
        self.save_tasks()
        return task
    
    def complete_task(self, task_id):
        """Mark a task as completed"""
        for task in self.tasks:
            if task['id'] == task_id:
                task['completed'] = True
                task['completed_at'] = datetime.now().isoformat()
                self.save_tasks()
                return True
        return False
    
    def delete_task(self, task_id):
        """Delete a task"""
        self.tasks = [t for t in self.tasks if t['id'] != task_id]
        self.save_tasks()
        return True
    
    def add_task_note(self, task_id, note):
        """Add a note to a task"""
        for task in self.tasks:
            if task['id'] == task_id:
                task['notes'].append({
                    'text': note,
                    'timestamp': datetime.now().isoformat()
                })
                self.save_tasks()
                return True
        return False
        
    def scan_directories(self):
        """Scan all simulation directories (local and remote) and extract progress"""
        simulations = []
        
        # Scan remote directories FIRST
        remote_sim_keys = set()  # Track which simulations are on remote
        for remote_config in self.remote_configs:
            print(f"Scanning remote: {remote_config['host']}:{remote_config['base_path']}")
            remote_sims = self.scan_remote_directories(remote_config)
            simulations.extend(remote_sims)
            
            # Track remote simulation keys (compound, sim_type, base_name)
            for sim in remote_sims:
                filename = sim['filename']
                base_name = filename.replace('.en', '')
                base_name = re.sub(r'-md-\d+$', '', base_name)
                key = (sim['compound'], sim['simulation_type'], base_name)
                remote_sim_keys.add(key)
        
        # Scan local directories, but exclude those found on remote
        print("Scanning local directories...")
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
            cmd = f"ssh {host} 'find {remote_path} -maxdepth 1 -name \"{pattern}\" -type f 2>/dev/null | xargs -I {{}} basename {{}}'"
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
            
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip().split('\n')
            return []
        except Exception as e:
            print(f"Error listing remote files: {e}")
            return []
    
    def get_remote_file_info(self, host, remote_path):
        """Get file info (size, mtime) from remote host"""
        try:
            cmd = f"ssh {host} 'stat -c \"%s %Y\" {remote_path} 2>/dev/null'"
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
            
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
            # Get first and last lines
            cmd = f"ssh {host} '(head -n {lines} {remote_path}; echo \"---SEPARATOR---\"; tail -n {lines} {remote_path}; echo \"---LINECOUNT---\"; wc -l < {remote_path}) 2>/dev/null'"
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
            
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
        
        # Check for notifications
        self.check_and_notify(simulations)
        
        # Create a combined list of simulations and unmatched tasks
        all_entries = []
        
        # Add all actual simulations
        for sim in simulations:
            sim['entry_type'] = 'simulation'
            all_entries.append(sim)
        
        # Check tasks and add unmatched ones as placeholder entries
        for task in self.tasks:
            if not task['completed']:
                # Look for matching simulation
                matched = False
                for sim in simulations:
                    if (sim['compound'] == task['compound'] and 
                        sim['simulation_type'] == task['simulation_type']):
                        # Mark the simulation with this task
                        sim['has_task'] = True
                        sim['task_id'] = task['id']
                        sim['task_description'] = task['description']
                        sim['task_priority'] = task.get('priority', 'medium')
                        sim['task_target_ns'] = task.get('target_ns', 1.0)
                        matched = True
                        break
                
                # If no matching simulation, add task as a placeholder entry
                if not matched:
                    placeholder = {
                        'entry_type': 'task',
                        'task_id': task['id'],
                        'compound': task['compound'],
                        'simulation_type': task['simulation_type'],
                        'simulation_name': task['description'],
                        'description': task['description'],
                        'filename': 'Not started',
                        'filepath': '',
                        'start_step': 0,
                        'current_step': 0,
                        'steps_completed': 0,
                        'simulation_time': '0 fs',
                        'current_time': '0 fs',
                        'total_data_points': 0,
                        'last_modified': task['created_at'],
                        'status': 'pending',
                        'time_since_update_sec': 0,
                        'file_size_mb': 0,
                        'steps_per_hour': 0,
                        'file_count': 0,
                        'location': 'task',
                        'host': 'N/A',
                        'task_priority': task.get('priority', 'medium'),
                        'task_target_ns': task.get('target_ns', 1.0)
                    }
                    all_entries.append(placeholder)
        
        self.current_data = {
            'last_scan': datetime.now().isoformat(),
            'total_simulations': len(simulations),
            'total_entries': len(all_entries),
            'simulations': all_entries,
            'tasks': self.tasks,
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
            'recently_active': int(len(df[df['time_since_update_sec'] < 3600])),
            'pending_tasks': len([t for t in self.tasks if not t['completed']]),
            'completed_tasks': len([t for t in self.tasks if t['completed']]),
            'email_notifications': self.email_enabled
        }
        
        return summary
    
    def monitoring_loop(self, interval=30):
        """Continuous monitoring loop"""
        self.running = True
        while self.running:
            try:
                self.update_data()
                local_count = len([s for s in self.current_data['simulations'] if s.get('location') == 'local'])
                remote_count = len([s for s in self.current_data['simulations'] if s.get('location') == 'remote'])
                task_count = len([s for s in self.current_data['simulations'] if s.get('entry_type') == 'task'])
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Updated data - "
                      f"{self.current_data['total_simulations']} simulations "
                      f"(local: {local_count}, remote: {remote_count}, tasks: {task_count}), "
                      f"{self.current_data['summary'].get('running_simulations', 0)} running")
                time.sleep(interval)
            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"Error in monitoring loop: {e}")
                time.sleep(interval)
    
    def stop_monitoring(self):
        """Stop the monitoring loop"""
        self.running = False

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
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body { 
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            margin: 0; 
            padding: 0;
            background: linear-gradient(135deg, #f5f7fa 0%, #e8edf2 100%);
            color: #2c3e50;
            line-height: 1.6;
        }
        
        .container {
            max-width: 1800px;
            margin: 0 auto;
            padding: 30px;
        }
        
        .header { 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 40px 50px;
            border-radius: 16px;
            margin-bottom: 30px;
            box-shadow: 0 8px 32px rgba(102, 126, 234, 0.15);
        }
        
        .header h1 {
            font-size: 2em;
            font-weight: 600;
            margin-bottom: 12px;
            letter-spacing: -0.5px;
        }
        
        .header p {
            font-size: 0.95em;
            opacity: 0.95;
            margin: 6px 0;
            font-weight: 400;
        }
        
        .summary { 
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        
        .summary-card {
            background: white;
            padding: 28px 32px;
            border-radius: 12px;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
            text-align: center;
            border: 1px solid #e8edf2;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        
        .summary-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
        }
        
        .summary-card h3 {
            margin: 0 0 12px 0;
            color: #6c757d;
            font-size: 0.85em;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        
        .summary-card .value {
            font-size: 2.2em;
            font-weight: 700;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }
        
        .section {
            background: white;
            border-radius: 12px;
            overflow: hidden;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
            margin-bottom: 30px;
            border: 1px solid #e8edf2;
        }
        
        .section-header {
            background: linear-gradient(135deg, #f8f9fa 0%, #f1f3f5 100%);
            color: #2c3e50;
            padding: 24px 32px;
            border-bottom: 2px solid #e8edf2;
        }
        
        .section-header h2 {
            font-size: 1.3em;
            font-weight: 600;
            letter-spacing: -0.3px;
        }
        
        .task-form {
            padding: 28px 32px;
            background: #fafbfc;
            border-bottom: 1px solid #e8edf2;
        }
        
        .task-form input, .task-form select {
            margin: 6px 8px 6px 0;
            padding: 10px 14px;
            border: 1px solid #dde2e8;
            border-radius: 8px;
            font-size: 0.95em;
            background: white;
            transition: border-color 0.2s ease, box-shadow 0.2s ease;
        }
        
        .task-form input:focus, .task-form select:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        }
        
        .task-form button {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 11px 24px;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            font-weight: 600;
            font-size: 0.95em;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
            box-shadow: 0 2px 8px rgba(102, 126, 234, 0.2);
        }
        
        .task-form button:hover {
            transform: translateY(-1px);
            box-shadow: 0 4px 12px rgba(102, 126, 234, 0.3);
        }
        
        table { 
            width: 100%; 
            border-collapse: collapse;
        }
        
        th, td { 
            padding: 16px 20px;
            text-align: left;
            font-size: 0.9em;
        }
        
        th { 
            background: #f8f9fa;
            color: #495057;
            font-weight: 600;
            text-transform: uppercase;
            font-size: 0.75em;
            letter-spacing: 0.5px;
            border-bottom: 2px solid #e8edf2;
        }
        
        td {
            border-bottom: 1px solid #f1f3f5;
        }
        
        tr:hover {
            background-color: #fafbfc;
        }
        
        tr.completed {
            background: linear-gradient(90deg, #f0f9ff 0%, #e0f2fe 100%);
        }
        
        tr.completed:hover {
            background: linear-gradient(90deg, #e0f2fe 0%, #d0ebfd 100%);
        }
        
        tr.task-pending {
            background: linear-gradient(90deg, #fffbeb 0%, #fef3c7 100%);
        }
        
        tr.task-pending:hover {
            background: linear-gradient(90deg, #fef3c7 0%, #fde68a 100%);
        }
        
        .task-badge {
            background: linear-gradient(135deg, #60a5fa 0%, #3b82f6 100%);
            color: white;
            padding: 4px 10px;
            border-radius: 6px;
            font-size: 0.75em;
            font-weight: 600;
            margin-left: 6px;
            display: inline-block;
        }
        
        .entry-type {
            padding: 4px 10px;
            border-radius: 6px;
            font-size: 0.75em;
            font-weight: 600;
            letter-spacing: 0.3px;
        }
        
        .entry-simulation {
            background: #e0f2fe;
            color: #0369a1;
        }
        
        .entry-task {
            background: #fef3c7;
            color: #92400e;
        }
        
        .status {
            padding: 6px 12px;
            border-radius: 6px;
            font-size: 0.8em;
            font-weight: 600;
            letter-spacing: 0.3px;
        }
        
        .status-running { 
            background: #d1fae5;
            color: #065f46;
        }
        
        .status-recently_stopped { 
            background: #fed7aa;
            color: #9a3412;
        }
        
        .status-stopped { 
            background: #fecaca;
            color: #991b1b;
        }
        
        .location {
            padding: 4px 10px;
            border-radius: 6px;
            font-size: 0.75em;
            font-weight: 600;
        }
        
        .location-local {
            background: #d1fae5;
            color: #065f46;
        }
        
        .location-remote {
            background: #ddd6fe;
            color: #5b21b6;
        }
        
        .progress-bar {
            width: 140px;
            height: 8px;
            background-color: #e5e7eb;
            border-radius: 4px;
            overflow: hidden;
            position: relative;
        }
        
        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #34d399, #10b981);
            transition: width 0.3s ease;
            border-radius: 4px;
        }
        
        .progress-fill.completed {
            background: linear-gradient(90deg, #60a5fa, #3b82f6);
        }
        
        .completed-badge {
            position: absolute;
            right: 2px;
            top: 50%;
            transform: translateY(-50%);
            color: white;
            font-size: 0.65em;
            font-weight: 700;
            text-shadow: 0 1px 2px rgba(0,0,0,0.2);
        }
        
        .btn-complete {
            background: linear-gradient(135deg, #34d399, #10b981);
            color: white;
            padding: 6px 14px;
            margin: 2px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-size: 0.8em;
            font-weight: 600;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        
        .btn-complete:hover {
            transform: translateY(-1px);
            box-shadow: 0 2px 8px rgba(16, 185, 129, 0.3);
        }
        
        .btn-delete {
            background: linear-gradient(135deg, #f87171, #ef4444);
            color: white;
            padding: 6px 14px;
            margin: 2px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-size: 0.8em;
            font-weight: 600;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        
        .btn-delete:hover {
            transform: translateY(-1px);
            box-shadow: 0 2px 8px rgba(239, 68, 68, 0.3);
        }
        
        .refresh-info {
            position: fixed;
            top: 24px;
            right: 24px;
            background: rgba(44, 62, 80, 0.95);
            backdrop-filter: blur(10px);
            color: white;
            padding: 12px 18px;
            border-radius: 8px;
            font-size: 0.85em;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
            font-weight: 500;
        }
        
        .time-display {
            display: flex;
            align-items: center;
            gap: 10px;
        }
    </style>
</head>
<body>
    <div class="refresh-info">
        Auto-refresh: 30s | Last update: {{ data.last_scan[:19] }}
    </div>
    
    <div class="container">
        <div class="header">
            <h1>Molecular Dynamics Simulation Monitor</h1>
            <p>Monitoring local and cluster simulations \u2022 Remote priority enabled</p>
            <p style="margin-top: 12px;">
                Simulations: {{ data.total_simulations }} \u2022 
                Running: {{ data.summary.running_simulations }} \u2022 
                Active: {{ data.summary.recently_active }} \u2022 
                Tasks: {{ data.summary.pending_tasks }}
                {% if data.summary.email_notifications %} \u2022 Email alerts enabled{% endif %}
            </p>
            <p>
                Local: {{ data.summary.by_location.get('local', 0) }} \u2022 
                Remote: {{ data.summary.by_location.get('remote', 0) }}
            </p>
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
                <h3>Active</h3>
                <div class="value">{{ data.summary.running_simulations }}</div>
            </div>
            <div class="summary-card">
                <h3>Pending</h3>
                <div class="value">{{ data.summary.pending_tasks }}</div>
            </div>
        </div>
        
        <div class="section">
            <div class="section-header">
                <h2>Add New Task</h2>
            </div>
            <div class="task-form">
                <form id="addTaskForm" onsubmit="addTask(event)">
                    <select id="taskCompound" required>
                        <option value="">Select Compound</option>
                        <option value="anthracene">Anthracene</option>
                        <option value="rubrene">Rubrene</option>
                    </select>
                    <select id="taskSimType" required>
                        <option value="">Select Type</option>
                        <option value="dimer_vac">Dimer Vac</option>
                        <option value="dimer_mof">Dimer MOF</option>
                        <option value="monomers_mof">Monomers MOF</option>
                    </select>
                    <input type="text" id="taskDescription" placeholder="Description" required style="width: 300px;">
                    <input type="number" id="taskTarget" placeholder="Target (ns)" value="1.0" step="0.1" min="0.1" style="width: 100px;">
                    <select id="taskPriority">
                        <option value="low">Low Priority</option>
                        <option value="medium" selected>Medium Priority</option>
                        <option value="high">High Priority</option>
                    </select>
                    <button type="submit">Add Task</button>
                </form>
            </div>
        </div>
        
        <div class="section">
            <div class="section-header">
                <h2>Simulations & Tasks</h2>
            </div>
            <table>
                <tr>
                    <th>Type</th>
                    <th>Location</th>
                    <th>Compound</th>
                    <th>Simulation Type</th>
                    <th>Name / Description</th>
                    <th>Files</th>
                    <th>Status</th>
                    <th>Current Step</th>
                    <th>Progress</th>
                    <th>Size</th>
                    <th>Rate</th>
                    <th>Updated</th>
                    <th>Actions</th>
                </tr>
                {% for sim in data.simulations %}
                {% set ns_completed = sim.steps_completed * 2 / 1000000 %}
                {% set progress_percent = (ns_completed / sim.get('task_target_ns', 1.0) * 100) if ns_completed < sim.get('task_target_ns', 1.0) else 100 %}
                {% set is_completed = ns_completed >= sim.get('task_target_ns', 1.0) %}
                {% set is_task_entry = sim.entry_type == 'task' %}
                <tr{% if is_completed %} class="completed"{% elif is_task_entry %} class="task-pending"{% endif %}>
                    <td>
                        <span class="entry-type entry-{{ sim.entry_type }}">
                            {% if is_task_entry %}TASK{% else %}SIM{% endif %}
                        </span>
                    </td>
                    <td>
                        {% if not is_task_entry %}
                        <span class="location location-{{ sim.location }}">
                            {{ sim.host if sim.location == 'remote' else 'LOCAL' }}
                        </span>
                        {% else %}
                        <span style="color: #9ca3af;">\u2014</span>
                        {% endif %}
                    </td>
                    <td><strong>{{ sim.compound|title }}</strong></td>
                    <td>{{ sim.simulation_type.replace('_', ' ').title() }}</td>
                    <td>
                        {{ sim.simulation_name if sim.simulation_name else sim.filename }}
                        {% if sim.get('has_task') %}
                        <span class="task-badge">
                            {{ sim.task_priority.upper() }} \u2022 {{ sim.task_target_ns }} ns
                        </span>
                        {% endif %}
                        {% if is_task_entry %}
                        <br><span style="font-size: 0.85em; color: #92400e;">{{ sim.description }}</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if not is_task_entry %}
                            {% if sim.file_count > 1 %}
                                <span style="background-color: #e0f2fe; color: #0369a1; padding: 4px 10px; border-radius: 6px; font-size: 0.8em; font-weight: 600;">
                                    {{ sim.file_count }}
                                </span>
                            {% else %}
                                <span style="color: #6b7280;">1</span>
                            {% endif %}
                        {% else %}
                            <span style="color: #9ca3af;">\u2014</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if is_task_entry %}
                        <span class="status" style="background-color: #fef3c7; color: #92400e;">To Do</span>
                        {% else %}
                        <span class="status status-{{ sim.status }}">{{ sim.status.replace('_', ' ').title() }}</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if not is_task_entry %}
                        <span style="font-family: 'SF Mono', Monaco, monospace; font-size: 0.85em;">{{ "{:,}".format(sim.current_step) }}</span>
                        {% else %}
                        <span style="color: #9ca3af;">\u2014</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if not is_task_entry %}
                        <div class="time-display">
                            <div class="progress-bar">
                                <div class="progress-fill{% if is_completed %} completed{% endif %}" style="width: {{ progress_percent }}%"></div>
                                {% if is_completed %}
                                <span class="completed-badge">\u2713</span>
                                {% endif %}
                            </div>
                            <span style="{% if is_completed %}font-weight: 600; color: #0369a1;{% else %}color: #6b7280;{% endif %} font-size: 0.9em;">
                                {{ sim.simulation_time }}
                            </span>
                        </div>
                        {% else %}
                        <div class="time-display">
                            <div class="progress-bar">
                                <div class="progress-fill" style="width: 0%"></div>
                            </div>
                            <span style="color: #92400e; font-size: 0.85em;">{{ sim.task_target_ns }} ns</span>
                        </div>
                        {% endif %}
                    </td>
                    <td>
                        {% if not is_task_entry %}
                        <span style="color: #6b7280; font-size: 0.9em;">{{ "%.1f"|format(sim.file_size_mb) }} MB</span>
                        {% else %}
                        <span style="color: #9ca3af;">\u2014</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if not is_task_entry %}
                        <span style="color: #6b7280; font-size: 0.9em;">{{ "%.0f"|format(sim.steps_per_hour) if sim.steps_per_hour else "\u2014" }}</span>
                        {% else %}
                        <span style="color: #9ca3af;">\u2014</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if not is_task_entry %}
                        <span style="color: #6b7280; font-size: 0.85em;">{{ sim.last_modified[11:19] }}</span>
                        {% else %}
                        <span style="color: #9ca3af; font-size: 0.8em;">{{ sim.last_modified[:10] }}</span>
                        {% endif %}
                    </td>
                    <td>
                        {% if is_task_entry %}
                        <button class="btn-delete" onclick="deleteTask('{{ sim.task_id }}')">Delete</button>
                        {% elif sim.get('has_task') %}
                        <button class="btn-complete" onclick="completeTask('{{ sim.task_id }}')">Complete</button>
                        {% else %}
                        <span style="color: #9ca3af;">\u2014</span>
                        {% endif %}
                    </td>
                </tr>
                {% endfor %}
            </table>
        </div>
    </div>
    
    <script>
    function addTask(event) {
        event.preventDefault();
        const compound = document.getElementById('taskCompound').value;
        const simType = document.getElementById('taskSimType').value;
        const description = document.getElementById('taskDescription').value;
        const target = document.getElementById('taskTarget').value;
        const priority = document.getElementById('taskPriority').value;
        
        fetch('/api/tasks/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({compound, sim_type: simType, description, target_ns: parseFloat(target), priority})
        }).then(() => location.reload());
    }
    
    function completeTask(taskId) {
        fetch('/api/tasks/complete', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({task_id: taskId})
        }).then(() => location.reload());
    }
    
    function deleteTask(taskId) {
        if (confirm('Delete this task?')) {
            fetch('/api/tasks/delete', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({task_id: taskId})
            }).then(() => location.reload());
        }
    }
    </script>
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

@app.route('/api/tasks/add', methods=['POST'])
def api_add_task():
    if not monitor:
        return jsonify({'error': 'Monitor not initialized'}), 500
    
    data = request.get_json()
    task = monitor.add_task(
        compound=data['compound'],
        sim_type=data['sim_type'],
        description=data['description'],
        target_ns=data.get('target_ns', 1.0),
        priority=data.get('priority', 'medium')
    )
    return jsonify({'success': True, 'task': task})

@app.route('/api/tasks/complete', methods=['POST'])
def api_complete_task():
    if not monitor:
        return jsonify({'error': 'Monitor not initialized'}), 500
    
    data = request.get_json()
    success = monitor.complete_task(data['task_id'])
    return jsonify({'success': success})

@app.route('/api/tasks/delete', methods=['POST'])
def api_delete_task():
    if not monitor:
        return jsonify({'error': 'Monitor not initialized'}), 500
    
    data = request.get_json()
    success = monitor.delete_task(data['task_id'])
    return jsonify({'success': success})

def main():
    global monitor
    
    parser = argparse.ArgumentParser(description='Integrated MD Simulation Monitor with SSH Support')
    parser.add_argument('--base-dir', default='~/jl', help='Local base directory to scan')
    parser.add_argument('--port', type=int, default=5000, help='Web server port')
    parser.add_argument('--interval', type=int, default=30, help='Update interval in seconds')
    parser.add_argument('--no-browser', action='store_true', help='Don\'t open browser automatically')
    parser.add_argument('--remote-host', action='append', help='Remote host (format: user@host)')
    parser.add_argument('--remote-path', action='append', help='Remote base path (corresponding to each remote-host)')
    parser.add_argument('--email', default='csav4386@student.uibk.ac.at', help='Email address for notifications')
    parser.add_argument('--no-email', action='store_true', help='Disable email notifications')
    
    args = parser.parse_args()
    
    print("\U0001f9ea Starting MD Simulation Monitor with SSH Support...")
    print(f"\U0001f4c1 Local directory: {Path(args.base_dir).expanduser()}")
    print(f"\U0001f310 Web interface: http://localhost:{args.port}")
    print(f"\u23f1\ufe0f  Update interval: {args.interval} seconds")
    
    # Email notification setup
    email_enabled = not args.no_email
    if email_enabled:
        print(f"\U0001f4e7 Email notifications: ON \u2192 {args.email}")
    else:
        print("\U0001f4e7 Email notifications: OFF")
    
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
    
    # Initialize monitor
    monitor = SimulationMonitor(
        args.base_dir, 
        remote_configs, 
        email_recipient=args.email,
        email_enabled=email_enabled
    )
    
    # Initial scan
    print("\U0001f4ca Performing initial scan...")
    monitor.update_data()
    
    # Start monitoring in background thread
    monitor_thread = threading.Thread(
        target=monitor.monitoring_loop, 
        args=(args.interval,),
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
