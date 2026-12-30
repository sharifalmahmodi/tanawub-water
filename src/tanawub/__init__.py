"""Tanawub (تناوب): intermittent water supply zone-rotation platform.

TANAWUB (Tank-Aware Network Allocation With Uncertainty-Bounded
rotation) is an original algorithm by Sharif Ahmed Mohammed Musaed
AL-MAHMODI; development was AI-assisted (see README).
"""
from .domain import (MAX_WEEKS, MAX_ZONES, InputContractError,
                     Metrics, OptimiseConfig, Scenario, Schedule)
from .hydraulics import RateCache, bundled_scenario, load_bundled
from .tanawub import (DEFAULT_CHURN_PENALTY, baseline_equal2,
                     baseline_equal4, optimise, optimise_guarded,
                     optimise_stable, schedule_churn)
from .twin import Twin

__version__ = "0.9.0"
__all__ = ["MAX_WEEKS", "MAX_ZONES", "InputContractError", "Metrics", "OptimiseConfig", "Scenario", "Schedule",
           "RateCache", "bundled_scenario", "load_bundled",
           "baseline_equal2", "baseline_equal4", "optimise",
           "optimise_guarded", "optimise_stable", "schedule_churn",
           "DEFAULT_CHURN_PENALTY", "Twin",
           "__version__"]
