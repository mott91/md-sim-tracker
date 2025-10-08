#!/usr/bin/env python3
"""
Simple Web Dashboard for Simulation Monitoring
"""

import json
import pandas as pd
from datetime import datetime, timedelta
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path
import subprocess
import sys

def install_requirements():
    """Install required packages"""
    packages = ['pandas', 'matplotlib', 'seaborn', 'flask']
    for package in packages:
        try:
            __import__(package)
        except ImportError:
            print(f"Installing {package}...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", package])

def load_simulation_data(status_file="simulation_status.json"):
    """Load simulation data from JSON status file"""
    try:
        with open(status_file, 'r') as f:
            data = json.load(f)
        return data
    except FileNotFoundError:
        print(f"Status file {status_file} not found. Run the tracker first.")
        return None

def create_plots(simulations, output_dir="plots"):
    """Create various plots for simulation analysis"""
    if not simulations:
        return
    
    Path(output_dir).mkdir(exist_ok=True)
    df = pd.DataFrame(simulations)
    
    # Set up the plotting style
    plt.style.use('default')
    sns.set_palette("husl")
    
    # 1. Status overview
    fig, axes = plt.subplots(2, 2, figsize=(15, 10))
    
    # Status counts
    status_counts = df['status'].value_counts()
    axes[0,0].pie(status_counts.values, labels=status_counts.index, autopct='%1.1f%%')
    axes[0,0].set_title('Simulation Status Distribution')
    
    # Progress by compound and type
    compound_type = df.groupby(['compound', 'simulation_type']).size().unstack(fill_value=0)
    compound_type.plot(kind='bar', ax=axes[0,1])
    axes[0,1].set_title('Simulations by Compound and Type')
    axes[0,1].tick_params(axis='x', rotation=45)
    
    # File sizes
    df['file_size_mb'].hist(bins=20, ax=axes[1,0])
    axes[1,0].set_title('File Size Distribution (MB)')
    axes[1,0].set_xlabel('File Size (MB)')
    
    # Steps completed
    df['steps_completed'] = df['current_step'] - df['start_step']
    df['steps_completed'].hist(bins=20, ax=axes[1,1])
    axes[1,1].set_title('Steps Completed Distribution')
    axes[1,1].set_xlabel('Steps Completed')
    
    plt.tight_layout()
    plt.savefig(f"{output_dir}/overview.png", dpi=300, bbox_inches='tight')
    plt.close()
    
    # 2. Energy analysis for each compound
    for compound in df['compound'].unique():
        compound_data = df[df['compound'] == compound]
        
        if 'total_energy_1' not in compound_data.columns:
            continue
            
        fig, axes = plt.subplots(2, 2, figsize=(15, 10))
        
        for i, sim_type in enumerate(compound_data['simulation_type'].unique()):
            if i >= 4:  # Only plot first 4 simulation types
                break
            
            type_data = compound_data[compound_data['simulation_type'] == sim_type]
            
            ax = axes[i//2, i%2]
            ax.scatter(type_data['current_step'], type_data['total_energy_1'], alpha=0.7)
            ax.set_title(f'{compound} - {sim_type}')
            ax.set_xlabel('Current Step')
            ax.set_ylabel('Total Energy')
        
        plt.suptitle(f'Energy vs Progress - {compound}')
        plt.tight_layout()
        plt.savefig(f"{output_dir}/energy_{compound}.png", dpi=300, bbox_inches='tight')
        plt.close()

def generate_html_report(data, output_file="simulation_report.html"):
    """Generate an HTML report"""
    if not data or not data['simulations']:
        return
    
    simulations = data['simulations']
    df = pd.DataFrame(simulations)
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Simulation Progress Report</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 40px; }}
            .header {{ background-color: #f0f0f0; padding: 20px; border-radius: 5px; }}
            .summary {{ margin: 20px 0; }}
            .simulation {{ border: 1px solid #ddd; margin: 10px 0; padding: 15px; border-radius: 5px; }}
            .running {{ background-color: #e8f5e8; }}
            .stopped {{ background-color: #fff2e8; }}
            .error {{ background-color: #ffeaea; }}
            table {{ border-collapse: collapse; width: 100%; }}
            th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
            th {{ background-color: #f2f2f2; }}
            .status-running {{ color: green; font-weight: bold; }}
            .status-stopped {{ color: orange; font-weight: bold; }}
        </style>
    </head>
    <body>
        <div class="header">
            <h1>Molecular Dynamics Simulation Progress Report</h1>
            <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
            <p>Last scan: {data['last_scan']}</p>
            <p>Total simulations: {len(simulations)}</p>
        </div>
        
        <div class="summary">
            <h2>Summary Statistics</h2>
            <ul>
                <li>Running simulations: {len(df[df['status'] == 'running'])}</li>
                <li>Stopped simulations: {len(df[df['status'] == 'stopped'])}</li>
                <li>Total data points: {df['total_data_points'].sum():,}</li>
                <li>Total file size: {df['file_size_mb'].sum():.1f} MB</li>
            </ul>
        </div>
        
        <h2>Simulation Details</h2>
        <table>
            <tr>
                <th>Compound</th>
                <th>Type</th>
                <th>Filename</th>
                <th>Status</th>
                <th>Current Step</th>
                <th>Data Points</th>
                <th>File Size (MB)</th>
                <th>Last Modified</th>
            </tr>
    """
    
    for _, sim in df.iterrows():
        status_class = f"status-{sim['status']}"
        last_modified = datetime.fromisoformat(sim['last_modified']).strftime('%Y-%m-%d %H:%M')
        
        html_content += f"""
            <tr>
                <td>{sim['compound']}</td>
                <td>{sim['simulation_type']}</td>
                <td>{sim['filename']}</td>
                <td><span class="{status_class}">{sim['status']}</span></td>
                <td>{sim['current_step']:,}</td>
                <td>{sim['total_data_points']:,}</td>
                <td>{sim['file_size_mb']:.1f}</td>
                <td>{last_modified}</td>
            </tr>
        """
    
    html_content += """
        </table>
    </body>
    </html>
    """
    
    with open(output_file, 'w') as f:
        f.write(html_content)
    
    print(f"HTML report saved to {output_file}")

def setup_cron_job():
    """Helper to set up automated scanning"""
    cron_script = """#!/bin/bash
# Add this to your crontab to run every 5 minutes:
# */5 * * * * /path/to/your/scan_simulations.sh

cd ~/jl
python3 simulation_tracker.py --output simulation_status.json
python3 dashboard.py --update-plots
"""
    
    with open("scan_simulations.sh", "w") as f:
        f.write(cron_script)
    
    print("Created scan_simulations.sh")
    print("To set up automated scanning every 5 minutes, run:")
    print("chmod +x scan_simulations.sh")
    print("crontab -e")
    print("Then add this line:")
    print("*/5 * * * * /full/path/to/scan_simulations.sh")

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Generate simulation dashboard and reports')
    parser.add_argument('--status-file', default='simulation_status.json', help='Input status file')
    parser.add_argument('--html-report', default='simulation_report.html', help='Output HTML report file')
    parser.add_argument('--update-plots', action='store_true', help='Generate/update plots')
    parser.add_argument('--setup-cron', action='store_true', help='Create cron job setup script')
    
    args = parser.parse_args()
    
    if args.setup_cron:
        setup_cron_job()
        return
    
    # Load data
    data = load_simulation_data(args.status_file)
    if not data:
        return
    
    # Generate HTML report
    generate_html_report(data, args.html_report)
    
    # Generate plots if requested
    if args.update_plots:
        try:
            install_requirements()
            create_plots(data['simulations'])
            print("Plots generated in ./plots/ directory")
        except Exception as e:
            print(f"Error generating plots: {e}")

if __name__ == "__main__":
    main()
