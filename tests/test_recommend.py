from eirgrid.recommend import recommend_mode


def test_flexible_when_the_gap_is_large_and_the_weather_is_weak():
    # Demand 4000, wind 800, solar 0 → other share 0.8. Calm and dark.
    assert recommend_mode(4000, 800, 0, wind_speed_kmh=10, shortwave_wm2=0) == "flexible"


def test_wind_when_it_is_blowing_and_wind_is_still_a_small_share():
    assert recommend_mode(4000, 1000, 0, wind_speed_kmh=30, shortwave_wm2=20) == "wind"


def test_solar_in_strong_sun_with_little_solar_on_the_grid():
    assert recommend_mode(4000, 2000, 50, wind_speed_kmh=10, shortwave_wm2=400) == "solar"


def test_hold_when_a_reading_is_missing():
    assert recommend_mode(4000, 1000, 0, wind_speed_kmh=None, shortwave_wm2=0) == "hold"


def test_hold_when_wind_already_covers_a_windy_hour():
    # Wind share 0.6, above the 0.45 cutoff, so there isn't an obvious wind increase.
    assert recommend_mode(4000, 2400, 0, wind_speed_kmh=35, shortwave_wm2=10) == "hold"
