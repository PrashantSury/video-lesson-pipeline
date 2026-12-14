import sys
import threading

import pytest

from vlp.script import transport
from vlp.script.contract import ProviderFailure


@pytest.mark.parametrize("cancel", [True, False])
def test_worker_reaped_before_return(monkeypatch, cancel):
    children = []
    original = transport.subprocess.Popen

    def spawn(*args, **kwargs):
        children.append(original(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(transport.subprocess, "Popen", spawn)
    event = threading.Event()
    if cancel:
        threading.Timer(0.1, event.set).start()
    with pytest.raises(ProviderFailure, match="CANCELLED" if cancel else "TIMEOUT"):
        transport.run([sys.executable, "-c", "import time; time.sleep(8); print('late')"],
                      b"x" * 200_000, 4 if cancel else 0.25, event)
    assert children[0].poll() is not None
