"""Tanawub (تناوب): intermittent water supply zone-rotation platform.

TANAWUB (Tank-Aware Network Allocation With Uncertainty-Bounded
rotation) is an original algorithm by Sharif Ahmed Mohammed Musaed
AL-MAHMODI; development was AI-assisted (see README).
"""
from .domain import (InputContractError, Metrics, OptimiseConfig,
                     Scenario, Schedule)
from .hydraulics import RateCache, bundled_scenario, load_bundled
from .tanawub import (baseline_equal2, baseline_equal4, optimise,
                     optimise_guarded)
from .twin import Twin

__version__ = "0.5.0"
__all__ = ["InputContractError", "Metrics", "OptimiseConfig", "Scenario", "Schedule",
           "RateCache", "bundled_scenario", "load_bundled",
           "baseline_equal2", "baseline_equal4", "optimise",
           "optimise_guarded", "Twin",
           "__version__"]
