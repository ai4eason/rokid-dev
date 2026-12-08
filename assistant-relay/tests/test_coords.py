from relay.coords import wgs84_to_gcj02


def test_gcj02_known_point():
    lat, lon = wgs84_to_gcj02(39.908, 116.397)
    assert abs(lat - 39.90940) < 0.0005
    assert abs(lon - 116.40324) < 0.0005


def test_gcj02_hangzhou_offset_is_hundreds_of_meters():
    lat, lon = wgs84_to_gcj02(30.2590, 120.1300)
    assert 0.001 < abs(lat - 30.2590) + abs(lon - 120.1300) < 0.01


def test_gcj02_outside_china_unchanged():
    assert wgs84_to_gcj02(48.85, 2.35) == (48.85, 2.35)
