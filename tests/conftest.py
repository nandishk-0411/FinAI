import pytest

from finai import egress


@pytest.fixture(autouse=True)
def _restore_egress_policy():
    """`create_app` binds the process policy; no test may leave it open for the next one."""
    before = egress._policy
    egress._policy = egress._from_env
    yield
    egress._policy = before


@pytest.fixture()
def external_ai_allowed():
    """For tests whose hosted model is a mock transport: state plainly that external AI is on."""
    egress.bind_policy(lambda: True)
