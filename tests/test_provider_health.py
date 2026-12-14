import pytest

from vlp.script.contract import ProviderFailure
from vlp.script.hybrid import Router


@pytest.mark.parametrize(("name", "error"), [("codex", "BINARY_MISSING"), ("codex", "AUTH_REQUIRED"),
                                            ("ollama", "MODEL_MISSING"), ("ollama", "UNREACHABLE")])
def test_safe_status(name, error):
    router = Router({})

    def fail():
        raise ProviderFailure(error)

    for client in router.clients.values():
        client.health = lambda: None
        client.generate = lambda p: pytest.fail("health must not generate")
    router.clients[name].health = fail
    assert router.status()[name] == error


def test_disabled_remote_not_contacted():
    router = Router({"ollama": {"endpoint": "https://models.example.org"}})
    router.clients["codex"].health = lambda: None
    router.clients["ollama"].health = lambda: pytest.fail("external processing disabled")
    assert router.status()["ollama"] == "POLICY_DENIED"
