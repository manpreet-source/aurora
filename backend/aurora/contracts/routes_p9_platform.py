"""Phase 9 route tables: object_storage, notifications, telemetry, hf_integration, rls, backups, core_auth extensions."""

from __future__ import annotations

from . import auth as a
from . import backups as bk
from . import hf_integration as hf
from . import notifications as nt
from . import object_storage as os_
from . import rls as rl
from . import telemetry as tm
from .common import Ok, Page
from .routes_base import R, Route

ROUTES: tuple[Route, ...] = (
    # ---- core_auth extensions (auth_ext) ---------------------------------------------------------------------
    R("core_auth", "GET", "/auth/mfa", "Own MFA status", resp=a.MfaStatusOut, ext=True),
    R("core_auth", "POST", "/auth/mfa/enroll", "Begin TOTP enrolment (inactive until verified)", resp=a.MfaEnrollOut, status=201, ext=True),
    R("core_auth", "POST", "/auth/mfa/verify", "Verify first code -> MFA enabled; returns recovery codes once", req=a.MfaVerifyIn, resp=a.MfaVerifyOut, ext=True),
    R("core_auth", "POST", "/auth/mfa/disable", "Disable MFA (password + code)", req=a.MfaDisableIn, status=204, ext=True),
    R("core_auth", "POST", "/auth/mfa/recovery-codes", "Regenerate recovery codes (needs a valid TOTP code)", req=a.MfaVerifyIn, resp=a.RecoveryCodesOut, ext=True),
    R("core_auth", "POST", "/auth/password/forgot", "Request reset (always 202; no user enumeration; delivered via notifications, no real email)", req=a.ForgotPasswordIn, resp=Ok, status=202, public=True, ext=True),
    R("core_auth", "POST", "/auth/password/reset", "Reset with single-use expiring token", req=a.ResetPasswordIn, status=204, public=True, ext=True),
    R("core_auth", "GET", "/auth/sessions", "Own sessions", resp=list[a.SessionInfoOut], ext=True),
    R("core_auth", "DELETE", "/auth/sessions/{id}", "Revoke own session", status=204, ext=True),
    R("core_auth", "GET", "/users/{id}/sessions", "A user's sessions", perm="users:manage", resp=list[a.SessionInfoOut], ext=True),
    R("core_auth", "POST", "/users/{id}/sessions/revoke-all", "Revoke all of a user's sessions", perm="users:manage", status=204, ext=True),
    R("core_auth", "GET", "/auth/lockouts", "Accounts/IPs currently throttled (review)", perm="users:manage", resp=list[a.LockoutOut], ext=True),
    R("core_auth", "POST", "/auth/lockouts/{id}/clear", "Clear a lockout (audited)", perm="users:manage", status=204, ext=True),
    # ---- object_storage --------------------------------------------------------------------------------------
    R("object_storage", "GET", "/storage/status", "Backend status (S3 = unverified)", perm="storage:read", resp=os_.StorageStatusOut),
    R("object_storage", "GET", "/storage/objects", "List objects (tenant prefix)", perm="storage:read", resp=Page[os_.StorageObjectOut], query="limit,cursor,namespace"),
    R("object_storage", "POST", "/storage/objects", "Put object (base64)", perm="storage:manage", req=os_.PutObjectIn, resp=os_.StorageObjectOut, status=201),
    R("object_storage", "POST", "/storage/verify", "Verify checksums of stored objects", perm="storage:manage", resp=os_.StorageVerifyOut),
    R("object_storage", "GET", "/storage/objects/{id}", "Object metadata", perm="storage:read", resp=os_.StorageObjectOut),
    R("object_storage", "GET", "/storage/objects/{id}/download", "Download (raw, attachment, nosniff)", perm="storage:read"),
    R("object_storage", "DELETE", "/storage/objects/{id}", "Delete", perm="storage:manage", status=204),
    # ---- notifications ---------------------------------------------------------------------------------------
    R("notifications", "GET", "/notifications", "Own inbox", resp=Page[nt.NotificationOut], query="limit,cursor,unread,kind"),
    R("notifications", "GET", "/notifications/unread-count", "Own unread count", resp=nt.UnreadCountOut),
    R("notifications", "POST", "/notifications/read-all", "Mark all own as read", resp=Ok),
    R("notifications", "GET", "/notifications/preferences", "Own preferences", resp=nt.PreferencesOut),
    R("notifications", "PUT", "/notifications/preferences", "Update own preferences", req=nt.PreferencesIn, resp=nt.PreferencesOut),
    R("notifications", "GET", "/notifications/webhooks", "Webhooks (secrets never returned)", perm="notifications:manage", resp=list[nt.WebhookOut]),
    R("notifications", "POST", "/notifications/webhooks", "Create webhook (SSRF-checked, HMAC-signed deliveries)", perm="notifications:manage", req=nt.WebhookCreate, resp=nt.WebhookOut, status=201),
    R("notifications", "POST", "/notifications/{id}/read", "Mark one own notification read", resp=nt.NotificationOut),
    R("notifications", "DELETE", "/notifications/webhooks/{id}", "Delete webhook", perm="notifications:manage", status=204),
    R("notifications", "POST", "/notifications/webhooks/{id}/test", "Send a signed test delivery", perm="notifications:manage", resp=nt.WebhookTestOut),
    # ---- telemetry -------------------------------------------------------------------------------------------
    R("telemetry", "GET", "/telemetry/status", "OTel/Prometheus/GPU status (no-op when unset)", perm="observability:read", resp=tm.TelemetryStatusOut),
    R("telemetry", "GET", "/telemetry/gpu", "GPU metrics (unavailable without nvidia-smi)", perm="observability:read", resp=tm.GpuMetricsOut),
    R("telemetry", "GET", "/telemetry/metrics", "Prometheus text incl. extension metrics (text/plain)", perm="observability:read"),
    # ---- hf_integration --------------------------------------------------------------------------------------
    R("hf_integration", "GET", "/hf/status", "Hub status (live = unverified)", perm="hf:read", resp=hf.HFStatusOut),
    R("hf_integration", "GET", "/hf/models/search", "Search model metadata", perm="hf:read", resp=list[hf.HFModelOut], query="q,pipeline_tag,limit"),
    R("hf_integration", "GET", "/hf/models/detail", "One repo's metadata + licence warnings", perm="hf:read", resp=hf.HFModelOut, query="repo_id"),
    R("hf_integration", "POST", "/hf/download-plans", "Create a download PLAN (no download; approval required before any future fetch)", perm="hf:manage", req=hf.DownloadPlanCreate, resp=hf.DownloadPlanOut, status=201),
    R("hf_integration", "GET", "/hf/download-plans", "List plans", perm="hf:read", resp=Page[hf.DownloadPlanOut], query="limit,cursor"),
    R("hf_integration", "POST", "/hf/endpoints/check", "Check an HF inference endpoint through the gateway adapter", perm="hf:manage", req=hf.HFEndpointCheckIn, resp=hf.HFEndpointCheckOut),
    # ---- rls -------------------------------------------------------------------------------------------------
    R("rls", "GET", "/rls/status", "RLS coverage (UNEXECUTED against Postgres)", perm="security:read", resp=rl.RlsStatusOut),
    R("rls", "GET", "/rls/script", "Generated policy SQL", perm="security:manage", resp=rl.RlsScriptOut),
    # ---- backups ---------------------------------------------------------------------------------------------
    R("backups", "GET", "/backups", "List backups", perm="backups:read", resp=Page[bk.BackupOut], query="limit,cursor,status"),
    R("backups", "POST", "/backups", "Create backup (SQLite online backup; encrypted by default)", perm="backups:create", req=bk.BackupCreateIn, resp=bk.BackupOut, status=201),
    R("backups", "GET", "/backups/retention", "Retention policy", perm="backups:read", resp=bk.RetentionOut),
    R("backups", "PUT", "/backups/retention", "Set retention", perm="backups:manage", req=bk.RetentionIn, resp=bk.RetentionOut),
    R("backups", "POST", "/backups/rotate", "Apply retention now", perm="backups:manage", resp=bk.RotateOut),
    R("backups", "GET", "/backups/{id}", "Get backup", perm="backups:read", resp=bk.BackupOut),
    R("backups", "POST", "/backups/{id}/verify", "Restore into scratch DB and compare row counts", perm="backups:create", resp=bk.BackupVerifyOut),
    R("backups", "POST", "/backups/{id}/restore", "Restore (scratch default; in_place needs bound approval + STOP)", perm="backups:restore", req=bk.RestoreIn, resp=bk.RestoreOut),
    R("backups", "DELETE", "/backups/{id}", "Delete backup", perm="backups:manage", status=204),
)
