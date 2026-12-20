import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def own_config_dir(hass, tmp_path):
    """Each test its own config folder, so diagram files don't stay between tests."""
    hass.config.config_dir = str(tmp_path / "config")
    yield
