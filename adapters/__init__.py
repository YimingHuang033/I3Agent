"""Benchmark worker adapters.

Each module is executed inside its benchmark's own Python environment via
``python -m adapters.<benchmark> --config <worker_config.json>``. The controller
package is on ``PYTHONPATH`` for the RPC client only; adapters do not import the
controller's methods.
"""
