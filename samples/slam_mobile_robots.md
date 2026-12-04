# Simultaneous Localization and Mapping for Mobile Robots

*Synthetic sample document written for HyperCard Reborn demonstrations. It is not a real publication.*

## Abstract

Simultaneous Localization and Mapping (SLAM) is the problem of building a map of an unknown environment while estimating the pose of the robot inside that map. SLAM is a core capability for autonomous mobile robots because navigation requires an accurate map. This paper reviews filter-based SLAM and graph-based SLAM, and evaluates three SLAM methods on the KITTI dataset.

## Background

A SLAM system combines sensor measurements with a motion model. The Extended Kalman Filter (EKF) linearises the motion model and the measurement model around the current estimate. The EKF SLAM algorithm keeps a joint state of robot pose and landmark positions, so its cost grows quadratically with the number of landmarks. The Particle Filter represents the robot pose with a set of weighted samples. The Particle Filter algorithm handles non-linear motion models, but it needs many particles in large environments.

Loop closure is the process of recognising a previously visited place and correcting accumulated drift. Loop closure is essential for consistent maps in long trajectories.

## Methods

ORB-SLAM is a feature-based method that tracks ORB features, builds a keyframe map and performs loop closure with a bag-of-words place recognition module. ORB-SLAM method relies on a monocular or stereo camera. The EKF SLAM algorithm was used as the baseline in our experiments.

Graph-based SLAM formulates the problem as a graph optimisation, where nodes are robot poses and edges are measurements. Graph-based SLAM can use sparse solvers and scales better than EKF SLAM.

## Evaluation

We evaluate all methods on the KITTI dataset, which contains stereo camera sequences recorded from a moving vehicle. The KITTI dataset provides ground truth trajectories for computing the absolute trajectory error.

We show that ORB-SLAM achieves an absolute trajectory error of 1.8 m on the KITTI dataset, while the EKF SLAM algorithm reaches an error of 6.4 m. Graph-based SLAM reduces the trajectory error by 41% compared with EKF SLAM. The Particle Filter algorithm runs at 12 fps on a laptop CPU, and ORB-SLAM runs at 30 fps.

## Conclusion

Our results indicate that graph-based SLAM and ORB-SLAM are more accurate than EKF SLAM on large outdoor sequences. The SLAM map produced by these methods can be used by path planning modules for collision-free navigation.
