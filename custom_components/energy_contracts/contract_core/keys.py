"""Schlüssel und Wertebereiche der Vertragsdaten (Daten eines Untereintrags)."""

CONF_NAME = "name"
CONF_ENERGY_TYPE = "energy_type"
CONF_METER = "meter"
CONF_SUPPLIER = "supplier"
CONF_BILLING_START = "billing_start"
CONF_BILLING_MONTHS = "billing_months"
CONF_ADVANCES_PER_PERIOD = "advances_per_period"
CONF_ADVANCE_DAY = "advance_day"
CONF_PRICE_GUARANTEE_UNTIL = "price_guarantee_until"
CONF_FORECAST_SENSOR = "forecast_sensor"

# Listen mit Stichtag
CONF_PRICES = "prices"
CONF_FEES = "fees"
CONF_ADVANCES = "advances"
CONF_ONE_OFFS = "one_offs"
CONF_METER_READINGS = "meter_readings"
CONF_VALUE = "value"

CONF_VALID_FROM = "valid_from"
CONF_DATE = "date"
CONF_LABEL = "label"
CONF_AMOUNT = "amount"
CONF_PERIOD = "period"
CONF_BILLED_BY = "billed_by"
CONF_ENERGY_PRICE = "energy_price"
CONF_ENERGY_PRICE_UNIT = "energy_price_unit"
CONF_BASE_FEE = "base_fee"
CONF_BASE_FEE_PERIOD = "base_fee_period"

ENERGY_ELECTRICITY = "electricity"
ENERGY_NATURAL_GAS = "natural_gas"
ENERGY_HEATING_OIL = "heating_oil"
ENERGY_WOOD_PELLETS = "wood_pellets"
ENERGY_TYPES = (ENERGY_ELECTRICITY, ENERGY_NATURAL_GAS, ENERGY_HEATING_OIL, ENERGY_WOOD_PELLETS)

UNIT_CT_PER_KWH = "ct_per_kwh"
UNIT_EUR_PER_KWH = "eur_per_kwh"
PRICE_UNIT_FACTORS = {UNIT_CT_PER_KWH: 0.01, UNIT_EUR_PER_KWH: 1.0}

PERIOD_MONTH = "month"
PERIOD_YEAR = "year"
PERIOD_FACTORS = {PERIOD_MONTH: 12, PERIOD_YEAR: 1}

BILLED_BY_SUPPLIER = "supplier"
BILLED_BY_SEPARATE = "separate"
BILLED_BY_UNKNOWN = "unknown"
BILLED_BY = (BILLED_BY_SUPPLIER, BILLED_BY_SEPARATE, BILLED_BY_UNKNOWN)

BASIS_FORECAST_SENSOR = "forecast_sensor"
BASIS_PREVIOUS_YEAR = "previous_year"
BASIS_PREVIOUS_PERIOD = "previous_period"

# Ein Jahr hat für die tagesanteilige Umrechnung fester Beträge 365 Tage.
GAP_SINGLE_PRICE = "single_price"
GAP_TIME_PROPORTIONAL = "time_proportional"

DAYS_PER_YEAR = 365
