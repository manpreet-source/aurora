"""training: dataset validation/provenance/dedup/split, jobs, checkpoints, registry, rollback, Trainer plugins.

Demonstration scale only: the one real trainer is a numpy softmax text classifier. GPU trainers report `unavailable`.
Nothing here touches a gateway/production model: registry `active` is a pointer that needs a bound human approval.
"""

MATURITY = "partial"
