# Changelog

Alle nennenswerten Änderungen an dieser Integration. Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/).

## [0.1.0b4] – 2026-12-14

- Neuer Menüpunkt „Eintrag ändern“ in „Neu konfigurieren“: ein vorhandener Preis, eine Gebühr, ein Abschlag, ein
  Einmalbetrag oder ein Zählerstand wird mit den bisherigen Werten geöffnet und an derselben Stelle ersetzt, z. B. um
  den Abrechnungsweg einer Gebühr zu korrigieren. Ein Stichtag, den ein anderer Eintrag schon hat, wird abgelehnt
  (Issue #7).
- Die Auswahllisten von „Eintrag ändern“ und „Eintrag entfernen“ nennen bei Gebühren den Abrechnungsweg.

## [0.1.0b3] – 2026-12-13

- Wird der Prognose-Sensor nach einem Neuladen wieder verfügbar, rechnen Saldo und deckender Abschlag sofort neu statt
  erst beim nächsten stündlichen Lauf (Issue #5).

## [0.1.0b2] – 2026-12-13

- Wird ein Vertrag geändert, während die Integration nach dem Start noch eingerichtet wird, rechnet sie danach mit
  den neuen Vertragsdaten (bisher erst nach einem Neuladen, Issue #3).

## [0.1.0b1] – 2026-12-13

- Icon für Home Assistant (Vertragsblatt mit Blitz und Eurozeichen).

Erste Entwicklungsversion (Issue #1), nur Strom.

### Neu

- Verträge als Untereinträge: Stammdaten (Zähler, Abrechnungszeitraum, Abschläge) und erster Preis beim Anlegen; ein
  Menü zum Ändern der Stammdaten und zum Ergänzen und Entfernen von Preisen, Gebühren, Abschlägen und Einmalbeträgen
  mit Stichtag. Ein vorhandener Stichtag wird nie überschrieben.
- Sensoren je Vertrag: Arbeitspreis, feste Kosten, Abschlag, Kosten im Abrechnungszeitraum, gezahlte Abschläge,
  erwarteter Saldo und deckender Abschlag. Nicht berechenbare Werte sind „unbekannt“, das Attribut `missing` nennt den
  Grund.
- Kosten stundengenau aus der Langzeitstatistik des Zählers; Preiswechsel mitten im Zeitraum werden berücksichtigt.
- Erwarteter Restverbrauch aus einem optionalen Prognose-Sensor, sonst aus dem Vorjahr; keine lineare Hochrechnung.
- Gebühren mit Abrechnungsweg Lieferant, Separat oder Unbekannt. Unbekannte Gebühren zählen zu den Kosten, nicht zu
  Saldo und deckendem Abschlag; beide nennen den Betrag (`unassigned_fees_eur`) und den Code `fee_billing_unknown`.
- Der Sensor „Arbeitspreis“ ist die Schnittstelle für andere Integrationen (`energy_type`, `price_schedule`,
  `fixed_eur_year`).
- Zählerstände mit Datum: Beginnt die Statistik des Zählers nach dem Zeitraumbeginn, füllt ein Zählerstand genau am
  Zeitraumbeginn die Lücke (Attribute `gap_kwh`, `gap_split`); ein widersprüchlicher Stand meldet
  `meter_reading_inconsistent`.
- Der Prognose-Sensor darf in kWh, Wh oder MWh messen; andere Einheiten werden ignoriert und mit
  `forecast_unit_unsupported` gemeldet; ein eingetragener, aber nicht verfügbarer Prognose-Sensor mit
  `forecast_unavailable`.
