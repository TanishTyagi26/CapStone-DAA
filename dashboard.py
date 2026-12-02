"""
dashboard.py - Mini-Courier Planner Streamlit Dashboard (DAA Capstone).

Reuses the existing courier_planner modules (sorting, knapsack, graph, tsp,
parcels, benchmark). No algorithm logic is duplicated here.

Run with:  streamlit run dashboard.py
"""

import os
import sys
import time

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# Make sure the project package is importable regardless of CWD
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from courier_planner.parcels import (
    Parcel,
    load_dataset_from_json,
    generate_dataset,
    create_default_datasets,
)
from courier_planner.sorting import merge_sort
from courier_planner.knapsack import solve_knapsack
from courier_planner.graph import dijkstra, reconstruct_path, compute_all_pairs_for_nodes
from courier_planner.tsp import nearest_neighbor_tsp
from courier_planner.benchmark import run_benchmarks

DATA_DIR = os.path.join(BASE_DIR, "courier_planner", "data")
DATASETS = {"Small (10 parcels, 8 nodes)": os.path.join(DATA_DIR, "small.json"),
            "Large (500 parcels, 100 nodes)": os.path.join(DATA_DIR, "large.json")}

st.set_page_config(page_title="Mini-Courier Planner", page_icon="📦", layout="wide")

# ----------------------------- Dark theme CSS ---------------------------------
st.markdown("""
<style>
.stApp { background-color: #0e1117; color: #dfe6ee; }
[data-testid="stSidebar"] { background-color: #141a24; }
h1, h2, h3 { color: #4dd8ff; }
div[data-testid="stMetricValue"] { color: #4dd8ff; }
.stButton > button { background-color: #1f6feb; color: white; border: 1px solid #4dd8ff; }
.stButton > button:hover { background-color: #388bfd; }
code, pre { color: #9ef0ff !important; }
hr { border-color: #2a3646; }
</style>
""", unsafe_allow_html=True)


# --------------------------- Helper functions ---------------------------------
@st.cache_data(show_spinner=False)
def load_dataset(dataset_name: str):
    """Loads a dataset; generates defaults if files are missing."""
    path = DATASETS[dataset_name]
    if not os.path.exists(path):
        create_default_datasets()
    if not os.path.exists(path):
        raise FileNotFoundError(f"Dataset file not found: {path}")
    return load_dataset_from_json(path)


def parcels_to_df(parcels, rank=False):
    rows = []
    for i, p in enumerate(parcels, start=1):
        rows.append({
            "Rank": i if rank else "",
            "ID": p.id, "Weight (kg)": p.weight, "Priority": p.value,
            "Deadline": p.deadline, "Dest Node": p.dest_node,
        })
    return pd.DataFrame(rows)


def timed(fn, *args, **kwargs):
    """Runs fn and returns (result, elapsed_ms)."""
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, (time.perf_counter() - t0) * 1000.0


def dark_fig(fig):
    fig.update_layout(
        template="plotly_dark", paper_bgcolor="#0e1117", plot_bgcolor="#141a24",
        font=dict(color="#dfe6ee"), margin=dict(l=20, r=20, t=40, b=20), height=380,
    )
    return fig


def show_error(e):
    st.error(f"⚠️ Error: {type(e).__name__}: {e}")


# ------------------------------- Sidebar --------------------------------------
st.sidebar.title("📦 Mini-Courier")
section = st.sidebar.radio("Navigate", [
    "Overview", "Parcel Sorting", "Knapsack",
    "Shortest Path", "Route Optimization", "Benchmarking",
])
dataset_name = st.sidebar.selectbox("Dataset", list(DATASETS.keys()), index=0)
st.sidebar.caption("DAA Capstone · Merge Sort · 0/1 Knapsack · Dijkstra · NN-TSP")

# ================================ OVERVIEW ====================================
if section == "Overview":
    st.title("🗺️ Overview")
    st.markdown("""
    End-to-end courier delivery planning pipeline using classic DAA algorithms:

    | Stage | Algorithm | Complexity | Purpose |
    |---|---|---|---|
    | 1 | Merge Sort | O(N log N) | Prioritize parcels by deadline & value |
    | 2 | 0/1 Knapsack DP | O(N·W) | Maximize payload value within capacity |
    | 3 | Dijkstra | O((V+E) log V) | Shortest paths between depot & stops |
    | 4 | Nearest-Neighbor TSP | O(K²) | Order delivery stops into a tour |
    """)
    try:
        parcels, graph, capacity = load_dataset(dataset_name)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Parcels", len(parcels))
        c2.metric("Network Nodes", len(graph))
        c3.metric("Vehicle Capacity", f"{capacity} kg")
        c4.metric("Total Edges", sum(len(v) for v in graph.values()) // 2)
        st.subheader("Parcel Inventory")
        st.dataframe(parcels_to_df(parcels), use_container_width=True, hide_index=True)
    except Exception as e:
        show_error(e)

# ============================== PARCEL SORTING ================================
elif section == "Parcel Sorting":
    st.title("🔃 Merge Sort — Parcel Priority Sorting")
    st.caption("Custom divide-and-conquer sort: deadline ascending, priority descending.")
    try:
        parcels, _, _ = load_dataset(dataset_name)
        if st.button("Run Merge Sort", key="btn_sort"):
            sorted_parcels, ms = timed(merge_sort, parcels)
            st.success(f"Sorted {len(sorted_parcels)} parcels in **{ms:.3f} ms**")
            st.dataframe(parcels_to_df(sorted_parcels, rank=True),
                         use_container_width=True, hide_index=True)
            df = pd.DataFrame({"Deadline": [p.deadline for p in sorted_parcels],
                               "Priority": [p.value for p in sorted_parcels]})
            fig = go.Figure()
            fig.add_bar(x=df["Deadline"], y=df["Priority"], marker_color="#4dd8ff",
                        name="Priority per parcel (sorted order)")
            fig.update_layout(xaxis_title="Deadline slot", yaxis_title="Priority value")
            st.plotly_chart(dark_fig(fig), use_container_width=True)
    except Exception as e:
        show_error(e)

# ================================= KNAPSACK ===================================
elif section == "Knapsack":
    st.title("🎒 0/1 Knapsack — Payload Selection")
    st.caption("Dynamic programming picks the max-value parcel subset fitting the vehicle.")
    try:
        parcels, _, default_capacity = load_dataset(dataset_name)
        cap = st.number_input("Vehicle capacity (kg)", min_value=1,
                              max_value=1000, value=default_capacity)
        limit = st.slider("Max parcels to consider", 5, len(parcels), min(15, len(parcels)))
        items = merge_sort(parcels)[:limit]
        if st.button("Run Knapsack", key="btn_knap"):
            selected, total_value, total_weight = None, 0, 0
            t0 = time.perf_counter()
            selected, total_value, total_weight = solve_knapsack(items, int(cap))
            ms = (time.perf_counter() - t0) * 1000.0
            st.success(f"Solved in **{ms:.3f} ms**")
            m1, m2, m3 = st.columns(3)
            m1.metric("Selected Parcels", f"{len(selected)} / {len(items)}")
            m2.metric("Total Priority Value", total_value)
            m3.metric("Weight Used", f"{total_weight} / {cap} kg")
            st.dataframe(parcels_to_df(selected), use_container_width=True, hide_index=True)
            fig = go.Figure(go.Bar(
                x=[f"P#{p.id}" for p in items],
                y=[p.value for p in items],
                marker_color=["#1f6feb" if p in selected else "#2a3646" for p in items]))
            fig.update_layout(title="Blue = loaded, Grey = left behind",
                              yaxis_title="Priority value")
            st.plotly_chart(dark_fig(fig), use_container_width=True)
    except Exception as e:
        show_error(e)

# =============================== SHORTEST PATH ================================
elif section == "Shortest Path":
    st.title("🛤️ Dijkstra — Shortest Delivery Path")
    st.caption("Min-heap Dijkstra over the road network from the depot (node 0).")
    try:
        _, graph, _ = load_dataset(dataset_name)
        nodes = sorted(graph.keys())
        target = st.selectbox("Destination node", [n for n in nodes if n != 0])
        if st.button("Run Dijkstra", key="btn_dij"):
            (distances, predecessors), ms = timed(dijkstra, graph, 0)
            path = reconstruct_path(predecessors, 0, target)
            st.success(f"Computed in **{ms:.3f} ms**")
            if not path:
                st.warning(f"Node {target} is unreachable from the depot.")
            else:
                st.info(f"Shortest path: {' → '.join(map(str, path))}  |  "
                        f"Distance: **{distances[target]} km**")
            dist_df = pd.DataFrame({
                "Node": nodes,
                "Dist from Depot (km)": [distances[n] for n in nodes],
                "Predecessor": ["-" if predecessors[n] is None else str(predecessors[n]) for n in nodes],
            })
            st.dataframe(dist_df, use_container_width=True, hide_index=True)
            fig = go.Figure(go.Scatter(
                x=nodes, y=[distances[n] for n in nodes], mode="lines+markers",
                line=dict(color="#4dd8ff", width=2), marker=dict(size=8)))
            fig.update_layout(title="Shortest distance from depot to every node",
                              xaxis_title="Node", yaxis_title="Distance (km)")
            st.plotly_chart(dark_fig(fig), use_container_width=True)
    except Exception as e:
        show_error(e)

# ============================ ROUTE OPTIMIZATION ==============================
elif section == "Route Optimization":
    st.title("🚚 Nearest-Neighbor TSP — Route Planning")
    st.caption("Full pipeline: sort → knapsack → Dijkstra all-pairs → greedy tour.")
    try:
        parcels, graph, capacity = load_dataset(dataset_name)
        stop_limit = st.slider("Max delivery stops", 3, min(20, len(graph) - 1),
                               min(8, len(graph) - 1))
        if st.button("Optimize Route", key="btn_tsp"):
            timings = {}
            t0 = time.perf_counter()
            sorted_p = merge_sort(parcels)
            timings["Merge Sort"] = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            selected, total_value, total_weight = solve_knapsack(sorted_p, capacity)
            timings["Knapsack"] = (time.perf_counter() - t0) * 1000.0

            dest_nodes = sorted({p.dest_node for p in selected})[:stop_limit]
            nodes_of_interest = [0] + [n for n in dest_nodes if n != 0]
            t0 = time.perf_counter()
            dist_matrix, path_matrix = compute_all_pairs_for_nodes(graph, nodes_of_interest)
            timings["Dijkstra"] = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            tour_stops, full_path, total_distance = nearest_neighbor_tsp(
                0, dest_nodes, dist_matrix, path_matrix)
            timings["TSP"] = (time.perf_counter() - t0) * 1000.0

            st.success(f"Route planned! Total pipeline: **{sum(timings.values()):.3f} ms**")
            c1, c2, c3 = st.columns(3)
            c1.metric("Tour Distance", f"{total_distance} km")
            c2.metric("Delivery Stops", len(tour_stops) - 2)
            c3.metric("Payload Value", total_value)
            st.markdown("**Tour:** " + " → ".join(
                f"Depot({s})" if s == 0 else f"Node {s}" for s in tour_stops))
            st.caption("Stage times: " + " | ".join(f"{k}: {v:.2f} ms" for k, v in timings.items()))

            legs = pd.DataFrame({
                "Leg": range(1, len(tour_stops)),
                "From": tour_stops[:-1], "To": tour_stops[1:],
                "Distance (km)": [dist_matrix[u][v] for u, v in zip(tour_stops[:-1], tour_stops[1:])],
            })
            st.dataframe(legs, use_container_width=True, hide_index=True)

            # Simple grid layout of nodes; edges colored by tour order
            pos = {n: (2 * (n % 6), 2 * (n // 6)) for n in graph}
            fig = go.Figure()
            for u, nbrs in graph.items():
                for v in nbrs:
                    if v > u:
                        fig.add_trace(go.Scatter(
                            x=[pos[u][0], pos[v][0]], y=[pos[u][1], pos[v][1]],
                            mode="lines", line=dict(color="#2a3646", width=1),
                            hoverinfo="skip", showlegend=False))
            tx = [pos[s][0] for s in tour_stops]
            ty = [pos[s][1] for s in tour_stops]
            fig.add_trace(go.Scatter(x=tx, y=ty, mode="lines+markers+text",
                                     text=[str(s) for s in tour_stops],
                                     textposition="top center",
                                     line=dict(color="#4dd8ff", width=3),
                                     marker=dict(size=12, color="#1f6feb"),
                                     name="Delivery tour"))
            fig.update_layout(title="Road network with optimized tour",
                              xaxis_visible=False, yaxis_visible=False,
                              xaxis_title=None, yaxis_title=None)
            st.plotly_chart(dark_fig(fig), use_container_width=True)
    except Exception as e:
        show_error(e)

# =============================== BENCHMARKING =================================
elif section == "Benchmarking":
    st.title("⏱️ Benchmarking — Execution Time Comparison")
    st.caption("Runtime of each algorithm across increasing problem sizes (avg of 5 trials).")
    if st.button("Run Benchmarks", key="btn_bench"):
        st.info("Running benchmarks across sizes 10–500... this can take a minute.")
        try:
            results = run_benchmarks([10, 50, 100, 200, 500])
            df = pd.DataFrame(results)[["size", "sort_ms", "knapsack_ms",
                                         "dijkstra_ms", "tsp_ms", "total_ms"]]
            df.columns = ["Size", "Merge Sort", "Knapsack", "Dijkstra", "TSP", "Total"]
            st.dataframe(df.round(4), use_container_width=True, hide_index=True)
            fig = go.Figure()
            for col, color in [("Merge Sort", "#4dd8ff"), ("Knapsack", "#1f6feb"),
                               ("Dijkstra", "#ff9f43"), ("TSP", "#2ecc71")]:
                fig.add_trace(go.Scatter(x=df["Size"], y=df[col], mode="lines+markers",
                                         name=col, line=dict(color=color, width=2)))
            fig.update_layout(title="Average runtime vs problem size",
                              xaxis_title="Number of parcels (N)",
                              yaxis_title="Time (ms)")
            st.plotly_chart(dark_fig(fig), use_container_width=True)
        except Exception as e:
            show_error(e)
