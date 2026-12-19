import server


def test_origin_allowlist_is_localhost_only_by_default():
    assert server._origin_allowed("http://localhost:8080")
    assert server._origin_allowed("http://127.0.0.1:8080")
    assert not server._origin_allowed("https://attacker.example")
    assert not server._origin_allowed("null")


def test_explicit_allowed_origin_is_supported(monkeypatch):
    monkeypatch.setattr(server, "EXTRA_ALLOWED_ORIGINS", {"https://studio.example"})
    assert server._origin_allowed("https://studio.example/")
    assert not server._origin_allowed("https://studio.example.attacker.example")
