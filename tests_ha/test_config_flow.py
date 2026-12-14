"""Contract-Tests der Einrichtung und der Vertragspflege.

Vertrag: Die Integration wird einmalig ohne Einstellungen eingerichtet. „Vertrag hinzufügen“ fragt Stammdaten und den
ersten Preis ab. „Neu konfigurieren“ öffnet ein Menü zum Ändern der Stammdaten und zum Ergänzen und Entfernen von
Preisen, Gebühren, Abschlägen und Einmalbeträgen; gespeichert wird mit „Speichern und schließen“. Ein Eintrag mit
bereits vorhandenem Stichtag (bei Gebühren: gleiche Bezeichnung und Stichtag) wird nie überschrieben, sondern meldet
`duplicate_valid_from`.
"""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.energy_contracts.config_flow import entry_label

from .helpers import CONTRACT_DATA, METER, setup_entry, subentry

MASTER = {"name": "Haushaltsstrom", "energy_type": "electricity", "meter": METER, "supplier": "Stadtwerke",
          "billing_start": "2026-10-09", "billing_months": 12.0, "advances_per_period": 12.0, "advance_day": 1.0}
FIRST_PRICE = {"valid_from": "2026-10-09", "energy_price": 30.5, "energy_price_unit": "ct_per_kwh", "base_fee": 10.0,
               "base_fee_period": "month"}


async def test_setup_once_without_settings(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init("energy_contracts", context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Energieverträge"
    again = await hass.config_entries.flow.async_init("energy_contracts", context={"source": "user"})
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "already_configured"


async def test_add_contract_master_data_then_first_price(hass: HomeAssistant):
    entry = await setup_entry(hass, [])
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "contract"),
                                                             context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], MASTER)
    assert result["step_id"] == "first_price"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], FIRST_PRICE)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Haushaltsstrom"
    data = result["data"]
    assert data["billing_months"] == 12 and isinstance(data["billing_months"], int)
    assert data["prices"] == [FIRST_PRICE]
    assert data["fees"] == [] and data["advances"] == [] and data["one_offs"] == []
    assert data["meter_readings"] == []
    await hass.async_block_till_done()
    assert len(entry.subentries) == 1


async def start_reconfigure(hass: HomeAssistant, entry, subentry_id: str = "c1"):
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "contract"), context={"source": config_entries.SOURCE_RECONFIGURE,
                                               "subentry_id": subentry_id})
    assert result["type"] is FlowResultType.MENU
    return result


async def choose(hass: HomeAssistant, result, step: str):
    return await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": step})


async def submit(hass: HomeAssistant, result, data: dict):
    return await hass.config_entries.subentries.async_configure(result["flow_id"], data)


async def test_reconfigure_menu_options(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await start_reconfigure(hass, entry)
    assert result["menu_options"] == ["master", "add_price", "add_fee", "add_advance", "add_one_off",
                                      "add_meter_reading", "edit", "remove", "done"]


async def test_add_price_with_new_date_and_save(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await start_reconfigure(hass, entry)
    result = await choose(hass, result, "add_price")
    result = await submit(hass, result, {"valid_from": "2027-01-01", "energy_price": 0.35,
                                         "energy_price_unit": "eur_per_kwh", "base_fee": 120.0,
                                         "base_fee_period": "year"})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "done")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    prices = entry.subentries["c1"].data["prices"]
    assert [p["valid_from"] for p in prices] == ["2026-10-09", "2027-01-01"]
    assert prices[1]["energy_price"] == 0.35


async def test_changes_are_not_saved_without_done(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await start_reconfigure(hass, entry)
    result = await choose(hass, result, "add_advance")
    await submit(hass, result, {"valid_from": "2027-03-01", "amount": 200.0})
    assert len(entry.subentries["c1"].data["advances"]) == 1


async def test_duplicate_price_date_is_rejected_not_overwritten(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await start_reconfigure(hass, entry)
    result = await choose(hass, result, "add_price")
    result = await submit(hass, result, FIRST_PRICE | {"energy_price": 99.0})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"valid_from": "duplicate_valid_from"}
    result = await submit(hass, result, FIRST_PRICE | {"valid_from": "2027-01-01", "energy_price": 99.0})
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    prices = entry.subentries["c1"].data["prices"]
    assert [p["energy_price"] for p in prices] == [30.0, 99.0]


async def test_duplicate_advance_date_is_rejected(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await choose(hass, await start_reconfigure(hass, entry), "add_advance")
    result = await submit(hass, result, {"valid_from": "2026-11-01", "amount": 5.0})
    assert result["errors"] == {"valid_from": "duplicate_valid_from"}


async def test_fee_duplicate_means_same_label_and_date(hass: HomeAssistant):
    entry = await setup_entry(hass)
    fee = {"valid_from": "2026-10-09", "label": "meter", "amount": 10.0, "period": "month", "billed_by": "separate"}
    result = await choose(hass, await start_reconfigure(hass, entry), "add_fee")
    result = await submit(hass, result, fee)
    assert result["errors"] == {"valid_from": "duplicate_valid_from"}
    result = await submit(hass, result, fee | {"label": "14a", "amount": -10.0, "billed_by": "unknown"})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "add_fee")
    result = await submit(hass, result, fee | {"valid_from": "2027-01-01", "amount": 0})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    fees = entry.subentries["c1"].data["fees"]
    assert [(f["label"], f["valid_from"], f["amount"]) for f in fees] == [
        ("meter", "2026-10-09", 36.5), ("14a", "2026-10-09", -10.0), ("meter", "2027-01-01", 0.0)]


async def test_one_offs_may_share_a_date(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await choose(hass, await start_reconfigure(hass, entry), "add_one_off")
    result = await submit(hass, result, {"date": "2027-10-09", "label": "bonus", "amount": -50.0})
    result = await choose(hass, result, "add_one_off")
    result = await submit(hass, result, {"date": "2027-10-09", "label": "refund", "amount": -5.0})
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    assert [o["label"] for o in entry.subentries["c1"].data["one_offs"]] == ["bonus", "refund"]


async def test_remove_entry(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await choose(hass, await start_reconfigure(hass, entry), "remove")
    options = result["data_schema"].schema["entry"].config["options"]
    assert [o["value"] for o in options] == ["prices:0", "fees:0", "advances:0"]
    assert options[0]["label"] == "Price from 2026-10-09: 30 ct/kWh, 10 €/month"
    result = await submit(hass, result, {"entry": "advances:0"})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    assert entry.subentries["c1"].data["advances"] == []
    assert len(entry.subentries["c1"].data["prices"]) == 1


async def test_remove_without_entries_returns_to_menu(hass: HomeAssistant):
    empty = CONTRACT_DATA | {"prices": [], "fees": [], "advances": [], "one_offs": []}
    entry = await setup_entry(hass, [subentry(empty)])
    result = await choose(hass, await start_reconfigure(hass, entry), "remove")
    assert result["type"] is FlowResultType.MENU


async def test_change_master_data_keeps_lists_and_energy_type(hass: HomeAssistant):
    entry = await setup_entry(hass, [subentry(CONTRACT_DATA | {"supplier": "Alt", "forecast_sensor": "sensor.f"})])
    result = await choose(hass, await start_reconfigure(hass, entry), "master")
    assert result["step_id"] == "master"
    assert "energy_type" not in {str(k) for k in result["data_schema"].schema}
    new = {"name": "Neuer Name", "meter": METER, "billing_start": "2027-01-01", "billing_months": 6.0,
           "advances_per_period": 6.0, "advance_day": 15.0}
    result = await submit(hass, result, new)
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    sub = entry.subentries["c1"]
    assert sub.title == "Neuer Name"
    assert sub.data["billing_months"] == 6
    assert sub.data["energy_type"] == "electricity"
    assert "supplier" not in sub.data and "forecast_sensor" not in sub.data
    assert sub.data["prices"] == CONTRACT_DATA["prices"]


async def test_meter_reading_added_removed_and_duplicate_rejected(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await choose(hass, await start_reconfigure(hass, entry), "add_meter_reading")
    result = await submit(hass, result, {"date": "2026-10-09", "value": 12345.6})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "add_meter_reading")
    result = await submit(hass, result, {"date": "2026-10-09", "value": 1.0})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"date": "duplicate_valid_from"}
    result = await submit(hass, result, {"date": "2027-10-09", "value": 20000.0})
    result = await choose(hass, result, "remove")
    options = result["data_schema"].schema["entry"].config["options"]
    assert [o["value"] for o in options][-2:] == ["meter_readings:0", "meter_readings:1"]
    assert options[-2]["label"] == "Meter reading 2026-10-09: 12345.6 kWh"
    result = await submit(hass, result, {"entry": "meter_readings:1"})
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    assert entry.subentries["c1"].data["meter_readings"] == [{"date": "2026-10-09", "value": 12345.6}]


def test_entry_labels_in_both_languages():
    price = CONTRACT_DATA["prices"][0]
    assert entry_label("prices", price, "de") == "Preis ab 2026-10-09: 30 ct/kWh, 10 €/Monat"
    assert entry_label("prices", price | {"energy_price_unit": "eur_per_kwh", "base_fee_period": "year"}, "en") == \
        "Price from 2026-10-09: 30 €/kWh, 10 €/year"
    assert entry_label("fees", CONTRACT_DATA["fees"][0], "de") == \
        "Gebühr meter ab 2026-10-09: 36.5 €/Jahr, Abrechnung: separat"
    fee = CONTRACT_DATA["fees"][0]
    assert entry_label("fees", fee | {"billed_by": "unknown"}, "de").endswith("Abrechnung: unbekannt")
    assert entry_label("fees", fee | {"billed_by": "supplier"}, "de").endswith("Abrechnung: Lieferant")
    assert entry_label("fees", fee, "en") == "Fee meter from 2026-10-09: 36.5 €/year, Billing: separate"
    assert entry_label("advances", CONTRACT_DATA["advances"][0], "en") == "Advance from 2026-11-01: 180 €"
    assert entry_label("meter_readings", {"date": "2026-10-09", "value": 12345.6}, "de") == \
        "Zählerstand 2026-10-09: 12345.6 kWh"
    assert entry_label("one_offs", {"date": "2027-10-09", "label": "Bonus", "amount": -50.0}, "de") == \
        "Einmalbetrag Bonus 2027-10-09: -50 €"


async def open_edit(hass: HomeAssistant, entry, value: str):
    result = await choose(hass, await start_reconfigure(hass, entry), "edit")
    assert result["step_id"] == "edit"
    return await submit(hass, result, {"entry": value})


def suggested(result) -> dict:
    return {str(k): k.description["suggested_value"] for k in result["data_schema"].schema
            if k.description and "suggested_value" in k.description}


async def test_edit_menu_lists_entries_with_billing_route(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await choose(hass, await start_reconfigure(hass, entry), "edit")
    options = result["data_schema"].schema["entry"].config["options"]
    assert [o["value"] for o in options] == ["prices:0", "fees:0", "advances:0"]
    assert options[1]["label"] == "Fee meter from 2026-10-09: 36.5 €/year, Billing: separate"


async def test_edit_fee_billed_by_and_save(hass: HomeAssistant):
    fee = {"valid_from": "2026-10-09", "label": "meter", "amount": 36.5, "period": "year", "billed_by": "unknown"}
    entry = await setup_entry(hass, [subentry(CONTRACT_DATA | {"fees": [
        fee, {**fee, "label": "other", "billed_by": "separate"}]})])
    result = await open_edit(hass, entry, "fees:0")
    assert result["step_id"] == "edit_entry"
    assert suggested(result) == fee
    result = await submit(hass, result, fee | {"billed_by": "supplier"})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    fees = entry.subentries["c1"].data["fees"]
    assert [(f["label"], f["billed_by"]) for f in fees] == [("meter", "supplier"), ("other", "separate")]


async def test_edit_advance_prefilled_and_replaced_in_place(hass: HomeAssistant):
    advances = [{"valid_from": "2026-11-01", "amount": 180.0}, {"valid_from": "2027-03-01", "amount": 200.0}]
    entry = await setup_entry(hass, [subentry(CONTRACT_DATA | {"advances": advances})])
    result = await open_edit(hass, entry, "advances:0")
    assert suggested(result) == advances[0]
    result = await submit(hass, result, {"valid_from": "2026-11-01", "amount": 190.0})
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    assert entry.subentries["c1"].data["advances"] == [{"valid_from": "2026-11-01", "amount": 190.0}, advances[1]]


async def test_edit_price_and_meter_reading_and_one_off(hass: HomeAssistant):
    data = CONTRACT_DATA | {"meter_readings": [{"date": "2026-10-09", "value": 100.0}],
                            "one_offs": [{"date": "2027-01-01", "label": "Bonus", "amount": -50.0}]}
    entry = await setup_entry(hass, [subentry(data)])
    result = await open_edit(hass, entry, "prices:0")
    assert suggested(result)["energy_price"] == 30.0
    result = await submit(hass, result, FIRST_PRICE | {"energy_price": 31.0})
    result = await choose(hass, result, "edit")
    result = await submit(hass, result, {"entry": "meter_readings:0"})
    assert suggested(result) == {"date": "2026-10-09", "value": 100.0}
    result = await submit(hass, result, {"date": "2026-10-09", "value": 120.0})
    result = await choose(hass, result, "edit")
    result = await submit(hass, result, {"entry": "one_offs:0"})
    result = await submit(hass, result, {"date": "2027-01-01", "label": "Bonus", "amount": -60.0})
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    sub = entry.subentries["c1"].data
    assert sub["prices"][0]["energy_price"] == 31.0
    assert sub["meter_readings"] == [{"date": "2026-10-09", "value": 120.0}]
    assert sub["one_offs"] == [{"date": "2027-01-01", "label": "Bonus", "amount": -60.0}]


async def test_edit_conflict_with_other_entry_is_rejected(hass: HomeAssistant):
    advances = [{"valid_from": "2026-11-01", "amount": 180.0}, {"valid_from": "2027-03-01", "amount": 200.0}]
    entry = await setup_entry(hass, [subentry(CONTRACT_DATA | {"advances": advances})])
    result = await open_edit(hass, entry, "advances:1")
    result = await submit(hass, result, {"valid_from": "2026-11-01", "amount": 5.0})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"valid_from": "duplicate_valid_from"}
    result = await submit(hass, result, {"valid_from": "2027-04-01", "amount": 5.0})
    assert result["type"] is FlowResultType.MENU
    result = await choose(hass, result, "done")
    await hass.async_block_till_done()
    assert entry.subentries["c1"].data["advances"][0] == advances[0]
    assert entry.subentries["c1"].data["advances"][1] == {"valid_from": "2027-04-01", "amount": 5.0}


async def test_edit_fee_conflict_needs_same_label_and_date(hass: HomeAssistant):
    fee = {"valid_from": "2026-10-09", "label": "meter", "amount": 1.0, "period": "year", "billed_by": "separate"}
    entry = await setup_entry(hass, [subentry(CONTRACT_DATA | {"fees": [fee, {**fee, "label": "other"}]})])
    result = await open_edit(hass, entry, "fees:1")
    result = await submit(hass, result, fee)
    assert result["errors"] == {"valid_from": "duplicate_valid_from"}
    result = await submit(hass, result, {**fee, "label": "third"})
    assert result["type"] is FlowResultType.MENU


async def test_edit_meter_reading_conflict_reports_on_date(hass: HomeAssistant):
    readings = [{"date": "2026-10-09", "value": 1.0}, {"date": "2027-10-09", "value": 2.0}]
    entry = await setup_entry(hass, [subentry(CONTRACT_DATA | {"meter_readings": readings})])
    result = await open_edit(hass, entry, "meter_readings:1")
    result = await submit(hass, result, {"date": "2026-10-09", "value": 2.0})
    assert result["errors"] == {"date": "duplicate_valid_from"}


async def test_edit_without_date_change_is_no_conflict(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await open_edit(hass, entry, "prices:0")
    result = await submit(hass, result, FIRST_PRICE)
    assert result["type"] is FlowResultType.MENU


async def test_edit_not_saved_without_done(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await open_edit(hass, entry, "advances:0")
    await submit(hass, result, {"valid_from": "2026-11-01", "amount": 999.0})
    assert entry.subentries["c1"].data["advances"] == [{"valid_from": "2026-11-01", "amount": 180.0}]


async def test_edit_without_entries_returns_to_menu(hass: HomeAssistant):
    empty = CONTRACT_DATA | {"prices": [], "fees": [], "advances": [], "one_offs": []}
    entry = await setup_entry(hass, [subentry(empty)])
    result = await choose(hass, await start_reconfigure(hass, entry), "edit")
    assert result["type"] is FlowResultType.MENU
