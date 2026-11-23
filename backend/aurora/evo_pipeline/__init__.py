"""evo_pipeline: improvement pipeline (observation -> ... -> monitoring) as an explicit, gated state machine.

Proposals derive from REAL failures only. Only prompt/config/routing candidates are deployable (via evo_release);
code candidates reach the sandbox only. Nothing here deploys anything.
"""

MATURITY = "partial"
