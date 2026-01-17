import os
import re
import math

# Import the working functions from existing files
import sys
sys.path.append('.')
from get_cvrp import process_routeopt_file as cvrp_process_routeopt_file
from get_cvrp import process_vrpsolver_file as cvrp_process_vrpsolver_file
from get_vrptw import process_routeopt_file as vrptw_process_routeopt_file
from get_vrptw import process_vrpsolver_file as vrptw_process_vrpsolver_file


def get_instance_group(instance_name):
    """
    Determine the group for an instance based on its name.
    If the instance name contains an underscore, it belongs to group "HG",
    otherwise it is classified as "Solomon".
    """
    if "_" in instance_name:
        return "HG"
    else:
        return "Solomon"


def get_instance_size(instance_name):
    """
    Determine instance size based on the number following 'n' in the instance name.
    According to the original specification:
       - if n < 50 we call it "Small"
       - otherwise we call it "Medium"
    """
    if not instance_name or not isinstance(instance_name, str):
        return "Unknown"
    m = re.search(r"n(\d+)", instance_name)
    if m:
        n_val = int(m.group(1))
        if n_val > 61:
            if n_val < 101:
                return "Small"
            else:
                return "Medium"
    return "Unknown"




def geometric_mean(values):
    """
    Compute the geometric mean of a list of positive values.
    Formula: GM = exp((ln(v1) + ln(v2) + ... + ln(vn)) / n)
    """
    if not values:
        return None
    return math.exp(sum(math.log(v) for v in values) / len(values))


def average(values):
    """Compute the arithmetic mean of a list of numbers."""
    if not values:
        return None
    return sum(values) / len(values)


def format_value(val, precision=1):
    if val is None:
        return "N/A"
    return f"{val:.{precision}f}"


def aggregate_data_with_speedup(routeopt_data, vrpsolver_data, group_func, apply_time_filter=False):
    """
    Group data and compute aggregated statistics including speedup.
    Only considers instances solved by both solvers for speedup calculation.
    Excludes timeout instances (>= 3600s) from speedup calculation.
    If apply_time_filter=True, also excludes instances where both solvers took < 60 seconds.
    """
    # Build maps keyed by instance name
    routeopt_map = {d.get('instance'): d for d in routeopt_data if d and d.get('instance')}
    vrpsolver_map = {d.get('instance'): d for d in vrpsolver_data if d and d.get('instance')}

    # Find instances solved by both
    common_instances = set(routeopt_map.keys()).intersection(set(vrpsolver_map.keys()))

    # Apply time filter if requested (exclude instances where both solvers took < 60s)
    if apply_time_filter:
        filtered_common = []
        filtered_routeopt_data = []
        filtered_vrpsolver_data = []

        for instance in common_instances:
            ro_time = routeopt_map[instance].get('cpu_time', float('inf'))
            vrp_time = vrpsolver_map[instance].get('cpu_time', float('inf'))

            # Only exclude if both times are < 60 seconds
            if ro_time < 60 and vrp_time < 60:
                continue
            filtered_common.append(instance)

        # Filter data for aggregation
        for data in routeopt_data:
            if data and data.get('instance'):
                instance = data.get('instance')
                if instance in common_instances:
                    ro_time = data.get('cpu_time', float('inf'))
                    vrp_time = vrpsolver_map.get(instance, {}).get('cpu_time', float('inf'))
                    if ro_time < 60 and vrp_time < 60:
                        continue
                filtered_routeopt_data.append(data)

        for data in vrpsolver_data:
            if data and data.get('instance'):
                instance = data.get('instance')
                if instance in common_instances:
                    vrp_time = data.get('cpu_time', float('inf'))
                    ro_time = routeopt_map.get(instance, {}).get('cpu_time', float('inf'))
                    if ro_time < 60 and vrp_time < 60:
                        continue
                filtered_vrpsolver_data.append(data)

        common_instances = filtered_common
        routeopt_data = filtered_routeopt_data
        vrpsolver_data = filtered_vrpsolver_data

    groups = {}
    speedup_by_group = {}

    # Group all data for general statistics
    for data in routeopt_data:
        if data and data.get('instance'):
            group = group_func(data.get('instance'))
            groups.setdefault(group, {'routeopt': [], 'vrpsolver': []}).setdefault('routeopt', []).append(data)

    for data in vrpsolver_data:
        if data and data.get('instance'):
            group = group_func(data.get('instance'))
            groups.setdefault(group, {'routeopt': [], 'vrpsolver': []}).setdefault('vrpsolver', []).append(data)

    # Calculate speedups for common instances (exclude timeouts and apply time filter)
    debug_count = 0
    speedup_total_instances = len(common_instances)
    speedup_filtered_instances = 0
    speedup_timeout_filtered = 0
    speedup_60s_filtered = 0

    for instance in common_instances:
        ro_data = routeopt_map[instance]
        vrp_data = vrpsolver_map[instance]

        ro_time = ro_data.get('cpu_time')
        vrp_time = vrp_data.get('cpu_time')

        if ro_time is not None and vrp_time is not None and ro_time > 0:
            # Filter out timeout instances (>= 3600s for either solver)
            if ro_time >= 3600 or vrp_time >= 3600:
                speedup_timeout_filtered += 1
                continue

            # Apply 60s filter for VRPTW if requested
            if apply_time_filter and ro_time < 60 and vrp_time < 60:
                speedup_60s_filtered += 1
                continue

            speedup = vrp_time / ro_time
            group = group_func(instance)
            speedup_by_group.setdefault(group, []).append(speedup)
            speedup_filtered_instances += 1

            # Debug: show first few speedup calculations
            if debug_count < 5:
                print(f"  {instance} ({group}): VRP={vrp_time:.1f}s, RO={ro_time:.1f}s → Speedup={speedup:.2f}")
                debug_count += 1

    print(f"\nSpeedup calculation summary:")
    print(f"  Total common instances: {speedup_total_instances}")
    print(f"  Filtered out timeouts (>=3600s): {speedup_timeout_filtered}")
    if apply_time_filter:
        print(f"  Filtered out fast instances (<60s both): {speedup_60s_filtered}")
    print(f"  Used for speedup calculation: {speedup_filtered_instances}")

    # Print speedup counts by group
    for group, speedups in speedup_by_group.items():
        print(f"  {group} group: {len(speedups)} instances for speedup")

    aggregates = {}
    for group, data in groups.items():
        ro_items = data.get('routeopt', [])
        vrp_items = data.get('vrpsolver', [])

        # RouteOpt aggregates
        ro_total = len(ro_items)
        ro_opt_count = sum(item['opt'] for item in ro_items if item['opt'] is not None)
        ro_root_times = [item['root_time'] for item in ro_items if item['root_time'] is not None]
        ro_cpu_times = [item['cpu_time'] for item in ro_items if item['cpu_time'] is not None]
        ro_nodes_list = [item['nodes'] for item in ro_items if item['nodes'] is not None]
        ro_root_gaps = [item['root_gap'] for item in ro_items if item['root_gap'] is not None]
        ro_gaps = [item['gap'] for item in ro_items if item['gap'] is not None]

        # Debug: Show RouteOpt CPU time calculation for groups
        if group in ['Small', 'Medium', 'Solomon', 'HG'] and ro_cpu_times:
            print(f"\n{group} Group - RouteOpt CPU times:")
            print(f"  Individual times: {[f'{t:.1f}' for t in ro_cpu_times[:10]]}")
            if len(ro_cpu_times) > 10:
                print(f"  ... and {len(ro_cpu_times)-10} more")

            # Check for timeout instances (3600s)
            timeouts = [t for t in ro_cpu_times if t >= 3600]
            if timeouts:
                print(f"  Timeout instances (3600s): {len(timeouts)} out of {len(ro_cpu_times)}")

            gm_cpu = geometric_mean(ro_cpu_times)
            print(f"  Geometric Mean CPU time: {gm_cpu:.1f}s")

        # VRPSolver aggregates
        vrp_total = len(vrp_items)
        vrp_opt_count = sum(item['opt'] for item in vrp_items if item['opt'] is not None)
        vrp_root_times = [item['root_time'] for item in vrp_items if item['root_time'] is not None]
        vrp_cpu_times = [item['cpu_time'] for item in vrp_items if item['cpu_time'] is not None]
        vrp_nodes_list = [item['nodes'] for item in vrp_items if item['nodes'] is not None]
        vrp_root_gaps = [item['root_gap'] for item in vrp_items if item['root_gap'] is not None]
        vrp_gaps = [item['gap'] for item in vrp_items if item['gap'] is not None]

        # Speedup (geometric mean of ratios for common instances)
        speedup_gm = geometric_mean(speedup_by_group.get(group, []))

        aggregates[group] = {
            'routeopt': {
                "#Opt": f"{ro_opt_count}/{ro_total}",
                "Root/s": geometric_mean(ro_root_times) if ro_root_times else None,
                "Root Gap": average(ro_root_gaps) if ro_root_gaps else None,
                "CPU/s": geometric_mean(ro_cpu_times) if ro_cpu_times else None,
                "#Nodes": geometric_mean(ro_nodes_list) if ro_nodes_list else None,
                "Gap": average(ro_gaps) if ro_gaps else None
            },
            'vrpsolver': {
                "#Opt": f"{vrp_opt_count}/{vrp_total}",
                "Root/s": geometric_mean(vrp_root_times) if vrp_root_times else None,
                "Root Gap": average(vrp_root_gaps) if vrp_root_gaps else None,
                "CPU/s": geometric_mean(vrp_cpu_times) if vrp_cpu_times else None,
                "#Nodes": geometric_mean(vrp_nodes_list) if vrp_nodes_list else None,
                "Gap": average(vrp_gaps) if vrp_gaps else None
            },
            'speedup': speedup_gm
        }

    return aggregates


def generate_cvrp_summary_table(routeopt_data, vrpsolver_data):
    """Generate CVRP summary table with speedup column."""
    aggregates = aggregate_data_with_speedup(routeopt_data, vrpsolver_data, get_instance_size, apply_time_filter=False)

    # Filter only Small and Medium groups
    groups = [g for g in ["Small", "Medium"] if g in aggregates]

    table = []
    table.append(r"\begin{table}[htbp]")
    table.append(r"\centering")
    table.append(r"")
    table.append(r"\resizebox{\textwidth}{!}{")
    table.append(r"\begin{tabular}{lccccccccccccc}")
    table.append(r"\toprule")
    table.append(r" & \multicolumn{6}{c}{RouteOpt} & \multicolumn{6}{c}{VRPSolver} & \\")
    table.append(r"\cmidrule(lr){2-7}\cmidrule(lr){8-13}")
    table.append(r"Group & Opt & Root/s & Root Gap (\%) & CPU/s & \#Nodes & Gap (\%) & Opt & Root/s & Root Gap (\%) & CPU/s & \#Nodes & Gap (\%) & Speedup \\")
    table.append(r"\midrule")

    for group in groups:
        if group in aggregates:
            data = aggregates[group]
            ro = data['routeopt']
            vrp = data['vrpsolver']
            speedup = data['speedup']

            row = f"{group} & "
            row += f"{ro.get('#Opt', 'N/A')} & {format_value(ro.get('Root/s'))} & {format_value(ro.get('Root Gap'), 2)} & {format_value(ro.get('CPU/s'))} & {format_value(ro.get('#Nodes'), 1)} & {format_value(ro.get('Gap'), 2)} & "
            row += f"{vrp.get('#Opt', 'N/A')} & {format_value(vrp.get('Root/s'))} & {format_value(vrp.get('Root Gap'), 2)} & {format_value(vrp.get('CPU/s'))} & {format_value(vrp.get('#Nodes'), 1)} & {format_value(vrp.get('Gap'), 2)} & "
            row += f"{format_value(speedup, 2)} \\\\"
            table.append(row)

    table.append(r"\bottomrule")
    table.append(r"\end{tabular}")
    table.append(r"}")
    table.append(r"\vspace{3pt}")
    table.append(r"\caption{Summary of performance on CVRP: RouteOpt vs. VRPSolver}\label{tab_summary_performance_comparison}")
    table.append(r"\end{table}")

    return "\n".join(table)


def generate_vrptw_summary_table(routeopt_data, vrpsolver_data):
    """Generate VRPTW summary table with speedup column."""
    aggregates = aggregate_data_with_speedup(routeopt_data, vrpsolver_data, get_instance_group, apply_time_filter=True)

    # Sort groups: Solomon first, then HG
    groups = sorted(aggregates.keys(), key=lambda x: (x != "Solomon", x))

    table = []
    table.append(r"\begin{table}[htbp]")
    table.append(r"\centering")
    table.append(r"")
    table.append(r"\resizebox{\textwidth}{!}{")
    table.append(r"\begin{tabular}{lccccccccccccc}")
    table.append(r"\toprule")
    table.append(r" & \multicolumn{6}{c}{RouteOpt} & \multicolumn{6}{c}{VRPSolver} & \\")
    table.append(r"\cmidrule(lr){2-7}\cmidrule(lr){8-13}")
    table.append(r"Group & Opt & Root/s & Root Gap (\%) & CPU/s & \#Nodes & Gap (\%) & Opt & Root/s & Root Gap (\%) & CPU/s & \#Nodes & Gap (\%) & Speedup \\")
    table.append(r"\midrule")

    for group in groups:
        if group in aggregates:
            data = aggregates[group]
            ro = data['routeopt']
            vrp = data['vrpsolver']
            speedup = data['speedup']

            row = f"{group} & "
            row += f"{ro.get('#Opt', 'N/A')} & {format_value(ro.get('Root/s'))} & {format_value(ro.get('Root Gap'), 2)} & {format_value(ro.get('CPU/s'))} & {format_value(ro.get('#Nodes'), 1)} & {format_value(ro.get('Gap'), 2)} & "
            row += f"{vrp.get('#Opt', 'N/A')} & {format_value(vrp.get('Root/s'))} & {format_value(vrp.get('Root Gap'), 2)} & {format_value(vrp.get('CPU/s'))} & {format_value(vrp.get('#Nodes'), 1)} & {format_value(vrp.get('Gap'), 2)} & "
            row += f"{format_value(speedup, 2)} \\\\"
            table.append(row)

    table.append(r"\bottomrule")
    table.append(r"\end{tabular}")
    table.append(r"}")
    table.append(r"\vspace{3pt}")
    table.append(r"\caption{Summary of performance on VRPTW: RouteOpt vs. VRPSolver}\label{tab_summary_performance_solomon_hg}")
    table.append(r"\end{table}")

    return "\n".join(table)


def pass_file_cvrp(filename):
    """Filter function for CVRP files - include only n >= 61."""
    if not re.search(r"n(\d+)", filename):
        return True  # Skip files without n pattern
    n = int(re.search(r"n(\d+)", filename).group(1))
    if n < 61:
        return True  # Skip files with n < 61
    return False  # Include files with n >= 61


def pass_file_vrptw(filename):
    """Filter function for VRPTW files (currently returns False to include all)."""
    return False


def main():
    print("=" * 60)
    print("CVRP SUMMARY TABLE")
    print("=" * 60)

    # CVRP Processing
    routeopt_folder_cvrp = "cvrp/RouteOpt"
    vrpsolver_folder_cvrp = "cvrp/VRPSolver"

    routeopt_data_cvrp = []
    vrpsolver_data_cvrp = []

    # Process CVRP RouteOpt files
    if os.path.isdir(routeopt_folder_cvrp):
        processed_count = 0
        for filename in os.listdir(routeopt_folder_cvrp):
            if filename.endswith(".txt"):
                filepath = os.path.join(routeopt_folder_cvrp, filename)
                if pass_file_cvrp(filename):
                    continue
                processed_count += 1
                try:
                    data = cvrp_process_routeopt_file(filepath)
                    if data:
                        routeopt_data_cvrp.append(data)
                        if processed_count <= 2:  # Debug first few instances
                            print(f"RouteOpt: {data.get('instance')} -> Size: {get_instance_size(data.get('instance'))}")
                except Exception as e:
                    print(f"Error processing {filepath}: {e}")
        print(f"Processed {processed_count} CVRP RouteOpt files, got {len(routeopt_data_cvrp)} valid records")

    # Process CVRP VRPSolver files
    if os.path.isdir(vrpsolver_folder_cvrp):
        processed_count = 0
        for filename in os.listdir(vrpsolver_folder_cvrp):
            if filename.endswith(".txt"):
                filepath = os.path.join(vrpsolver_folder_cvrp, filename)
                if pass_file_cvrp(filename):
                    continue
                processed_count += 1
                try:
                    data = cvrp_process_vrpsolver_file(filepath)
                    if data:
                        vrpsolver_data_cvrp.append(data)
                        if processed_count <= 2:  # Debug first few instances
                            print(f"VRPSolver: {data.get('instance')} -> Size: {get_instance_size(data.get('instance'))}")
                except Exception as e:
                    print(f"Error processing {filepath}: {e}")
        print(f"Processed {processed_count} CVRP VRPSolver files, got {len(vrpsolver_data_cvrp)} valid records")

    # Generate CVRP table
    cvrp_table = generate_cvrp_summary_table(routeopt_data_cvrp, vrpsolver_data_cvrp)
    print(cvrp_table)

    print("\n" + "=" * 60)
    print("VRPTW SUMMARY TABLE")
    print("=" * 60)

    # VRPTW Processing
    routeopt_folder_vrptw = "vrptw/RouteOpt"
    vrpsolver_folder_vrptw = "vrptw/VRPSolver"

    routeopt_data_vrptw = []
    vrpsolver_data_vrptw = []

    # Process VRPTW RouteOpt files
    if os.path.isdir(routeopt_folder_vrptw):
        for filename in os.listdir(routeopt_folder_vrptw):
            if filename.endswith(".txt"):
                filepath = os.path.join(routeopt_folder_vrptw, filename)
                if pass_file_vrptw(filename):
                    continue
                try:
                    data = vrptw_process_routeopt_file(filepath)
                    routeopt_data_vrptw.append(data)
                except Exception as e:
                    print(f"Error processing {filepath}: {e}")

    # Process VRPTW VRPSolver files
    if os.path.isdir(vrpsolver_folder_vrptw):
        for filename in os.listdir(vrpsolver_folder_vrptw):
            if filename.endswith(".txt"):
                filepath = os.path.join(vrpsolver_folder_vrptw, filename)
                if pass_file_vrptw(filename):
                    continue
                try:
                    data = vrptw_process_vrpsolver_file(filepath)
                    vrpsolver_data_vrptw.append(data)
                except Exception as e:
                    print(f"Error processing {filepath}: {e}")

    # Generate VRPTW table
    vrptw_table = generate_vrptw_summary_table(routeopt_data_vrptw, vrpsolver_data_vrptw)
    print(vrptw_table)


if __name__ == "__main__":
    main()