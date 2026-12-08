from eirgrid.columns import clean_name, keep_column


def test_clean_name_matches_the_workbook_headers():
    assert clean_name("AI Wind Generation") == "ai_wind_generation"
    assert clean_name("Moyle I/C") == "moyle_i_c"
    assert clean_name("Inter-Jurisdictional Flow") == "inter_jurisdictional_flow"
    assert clean_name("GMT Offset") == "gmt_offset"


def test_penetration_columns_are_not_kept():
    assert keep_column("ai_wind_generation")
    assert keep_column("greenlink_i_c")
    assert not keep_column("ni_wind_penetration")
    assert not keep_column("ie_wind_availability")
