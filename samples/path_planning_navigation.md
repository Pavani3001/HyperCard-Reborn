# Path Planning for Autonomous Navigation

*Synthetic sample document written for HyperCard Reborn demonstrations. It is not a real publication.*

## Abstract

Path planning is the problem of finding a collision-free route from a start position to a goal position. Path planning depends on a map of the environment, which is usually produced by SLAM. This paper compares grid-based search and sampling-based planning on a grid benchmark.

## Algorithms

The A* algorithm is a graph search method that expands nodes in order of the cost so far plus a heuristic estimate of the remaining cost. The A* algorithm is optimal when the heuristic is admissible. The Dijkstra algorithm is the special case of A* with a zero heuristic, and the Dijkstra algorithm explores more nodes.

Rapidly-exploring Random Tree (RRT*) is a sampling-based planner that grows a tree from the start position by sampling random points. The RRT* algorithm converges to the optimal path as the number of samples increases. RRT* is suitable for high-dimensional configuration spaces.

A costmap is a grid in which every cell stores the cost of traversing it. Path planning uses the costmap to avoid obstacles. The costmap is updated from the SLAM map and from live sensor data.

## Experiments

All planners were evaluated on the Grid Benchmark, a dataset of 200 randomly generated occupancy grids. The Grid Benchmark dataset includes both sparse and cluttered environments.

The A* algorithm outperformed RRT* in planning time, achieving a planning time of 12 ms on the Grid Benchmark. The RRT* algorithm found paths that were 8% shorter than A* paths in cluttered environments. The Dijkstra algorithm needed 31 ms on the same benchmark.

## Conclusion

We show that A* is the better choice for fast planning on grids, while RRT* is better when path length matters. Path planning quality depends on the accuracy of the SLAM map, because errors in the map produce unsafe paths.
