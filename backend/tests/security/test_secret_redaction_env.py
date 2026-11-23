from aurora.security.scanners import redact_secrets


def test_env_style_and_json_secrets_redacted() -> None:
    for line in ("AURORA_SECRET_KEY=abcdefghijklmnopqrstuvwxyz0123456789", "POSTGRES_PASSWORD=hunter2hunter2",
                 "OPENAI_API_KEY=sk-testtesttest", "HF_TOKEN=hf_abcdefgh12345", 'export AURORA_SECRET_KEY="abcdefghijkl"',
                 '{"password": "hunter2hunter2"}', "AURORA_S3_SECRET_ACCESS_KEY=abcdefghijkl"):
        out = redact_secrets(line)
        assert "hunter2hunter2" not in out and "abcdefghijkl" not in out and "hf_abcdefgh" not in out, line
