from openpyxl import Workbook

from eirgrid.co2 import parse_annual_co2, parse_annual_fuel_mix


def _summary(path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Fuel Mix & CO2"
    sheet.append(["Calendar year figures"])
    sheet.append([None, "Ireland", None, None, None, "All Island"])
    sheet.append([None, 2024, None, 2025, None, 2024, None, 2025])
    sheet.append(["Fuel Type", "GWh", "%", "GWh", "%", "GWh", "%", "GWh", "%"])
    sheet.append(["Gas", 100, 0.50, 80, 0.40, 200, 0.45, 180, 0.42])
    sheet.append(["Coal", 0, 0, 0, 0, 10, 0.02, 0, 0])
    sheet.append([])
    sheet.append(["CO2 Intensity from Electricity Generation in Ireland (gCO2/kWh)"])
    sheet.append(["Year", 2024, 2025])
    sheet.append(["Intensity gCO2/kWh", 223.5, 197.2])
    book.save(path)


def test_annual_co2_and_fuel_mix(tmp_path):
    path = tmp_path / "summary.xlsx"
    _summary(path)

    co2 = parse_annual_co2(path).set_index("year")
    assert co2.loc[2024, "intensity_g_per_kwh"] == 223.5
    assert co2.loc[2025, "region"] == "Ireland"

    fuel = parse_annual_fuel_mix(path)
    gas = fuel[(fuel.region == "All Island") & (fuel.year == 2024) & (fuel.fuel == "Gas")].iloc[0]
    assert gas.share_of_demand == 0.45
    assert gas.gwh == 200
    coal = fuel[(fuel.region == "Ireland") & (fuel.year == 2025) & (fuel.fuel == "Coal")].iloc[0]
    assert coal.share_of_demand == 0
