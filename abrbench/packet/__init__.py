"""Packet-level validation layer.

Runs the same players and algorithms in real time over real TCP (HTTPS/1.1)
and QUIC (HTTP/3) connections through an emulated network (Linux network
namespaces, netem for delay / loss / reordering, tbf for the bandwidth trace),
then compares each session with the chunk-level simulator. Runs inside a
Linux container: see abrbench/packet/run.py.
"""
