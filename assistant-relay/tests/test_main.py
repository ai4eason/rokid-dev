from relay.main import relay_server_config

from .test_app import make_settings


def test_relay_listens_on_localhost_by_default(tmp_path):
    cfg = relay_server_config(make_settings(tmp_path), app=object())
    assert (cfg.host, cfg.port) == ("127.0.0.1", 8787)


def test_relay_host_can_open_to_lan(tmp_path):
    cfg = relay_server_config(make_settings(tmp_path, relay_host="0.0.0.0"), app=object())
    assert cfg.host == "0.0.0.0"
