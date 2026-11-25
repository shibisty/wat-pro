import uuid

import pytest

from src.core.single_instance import SingleInstance, server_name

pytestmark = pytest.mark.ui


def test_second_start_of_same_project_activates_the_first(qtbot):
    pid = str(uuid.uuid4())
    first = SingleInstance(pid)
    assert first.notify_running_instance() is False  # nobody yet
    assert first.listen()
    with qtbot.waitSignal(first.activationRequested, timeout=3000):
        assert SingleInstance(pid).notify_running_instance() is True
    first.server.close()


def test_other_projects_are_independent(qtbot):
    a = SingleInstance(str(uuid.uuid4()))
    a.listen()
    assert SingleInstance(str(uuid.uuid4())).notify_running_instance() is False
    a.server.close()


def test_server_name_is_safe():
    assert server_name("a/b\\c:d") == "WATPro.Project.a_b_c_d"
