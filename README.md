# Energieverträge für Home Assistant

**Entwicklungsversion:** Diese Integration ist noch in Arbeit. Verhalten und Daten können sich ändern.

Die Integration hält die Daten der eigenen Energieverträge an einer Stelle: Preise mit Gültigkeit ab einem Stichtag,
feste Kosten, Abschläge und den Abrechnungszeitraum. Daraus berechnet sie, was der Verbrauch im laufenden
Abrechnungszeitraum bisher gekostet hat, wie viele Abschläge fällig waren, ob am Ende eine Nachzahlung oder ein
Guthaben zu erwarten ist und welcher Abschlag den Verbrauch decken würde. Andere Integrationen lesen die Preise über
Sensoren und müssen nicht wissen, woher sie stammen.

Keine Vertragsverwaltung: Kündigungsfristen, Erinnerungen, Dokumente und Anbietervergleiche gehören nicht dazu.

## Installation

1. HACS → Integrationen → Menü → Benutzerdefinierte Repositories → `https://github.com/NuckNuck/energy-contracts`,
   Kategorie Integration. Ab Home Assistant 2026.11 ersetzt der eingebaute Marketplace HACS; dort das Repository
   genauso als benutzerdefiniertes Repository (Typ Integration) hinzufügen.
2. „Energieverträge“ installieren und Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → „Energieverträge“.

Die Integration braucht den Recorder (Standard in Home Assistant) und für jeden Vertrag einen Zähler-Sensor in kWh mit
Langzeitstatistik, z. B. den Zähler des Hausanschlusses.

## Vertrag anlegen und pflegen

In der Integration „Vertrag hinzufügen“. Es folgen zwei Schritte: Stammdaten, dann der erste Preis. Alle Beträge sind
Bruttobeträge, so wie sie im Vertrag stehen. Einheit (ct/kWh oder €/kWh) und Zeitraum (pro Monat oder pro Jahr)
werden mitgewählt.

| Stammdatum | Bedeutung |
|---|---|
| Zähler | Sensor mit dem Zählerstand in kWh; aus seiner Stundenstatistik entstehen die Kosten |
| Beginn des Abrechnungszeitraums | Lieferbeginn oder Tag nach der letzten Abrechnung; folgende Zeiträume ergeben sich automatisch |
| Länge, Abschläge je Zeitraum, Fälligkeitstag | meist 12 Monate, 12 Abschläge (bei manchen Lieferanten 11), Tag 1 |
| Preisgarantie bis | nur als Hinweis |
| Prognose-Sensor | optional; Zustand = erwarteter Verbrauch von jetzt bis zum Zeitraumende, Einheit kWh, Wh oder MWh (andere Einheiten meldet `forecast_unit_unsupported`) |

Änderungen später: Untereintrag des Vertrags → „Neu konfigurieren“. Das Menü bietet Stammdaten ändern, Preis ab
Stichtag, Gebühr, Abschlag ab Stichtag, Einmalbetrag und Zählerstand hinzufügen sowie Eintrag ändern und Eintrag entfernen. Gespeichert wird
mit „Speichern und schließen“. Ein Eintrag gilt ab seinem Stichtag bis zum nächsten. Existiert der Stichtag schon (bei
Gebühren: mit gleicher Bezeichnung, bei Zählerständen: das Datum), meldet das Formular einen Fehler; nichts wird
überschrieben.

„Eintrag ändern“ öffnet den gewählten Eintrag mit seinen bisherigen Werten im Formular seiner Art und ersetzt ihn an
derselben Stelle, z. B. um den Abrechnungsweg einer Gebühr zu korrigieren. Ein geänderter Stichtag darf nicht auf den
Stichtag eines anderen Eintrags fallen. Die Auswahllisten von „Eintrag ändern“ und „Eintrag entfernen“ zeigen bei
Gebühren den Abrechnungsweg, z. B. „Gebühr Messstellenentgelt ab 2026-10-09: 50 €/Jahr, Abrechnung: unbekannt“.

### Zählerstand zu Beginn des Abrechnungszeitraums

Beginnt Home Assistant den Zähler erst nach dem Beginn des Abrechnungszeitraums aufzuzeichnen, fehlt der Verbrauch davor
und die Kosten sind „unbekannt“ (`statistics_start_after_period_start`). Abhilfe: im Menü „Zählerstand hinzufügen“ den
Zählerstand in kWh vom **Beginn des Abrechnungszeitraums** eintragen, wie er auf der letzten Rechnung, der
Vertragsbestätigung oder einer Ablesung steht. Es zählt nur ein Stand genau an diesem Tag (00:00 Uhr); ein früherer Stand
enthielte Verbrauch vor dem Zeitraum. Die Integration rechnet den Verbrauch der Lücke aus dem Zählerstand zu Beginn der
ersten Statistikstunde minus dem eingetragenen Stand. Gilt in der Lücke ein Preis, kostet er kWh × Preis; wechselt der
Preis in der Lücke, wird der Verbrauch gleichmäßig auf die Zeit der Lücke verteilt, ohne jahreszeitliche Gewichtung
(wie § 12 Abs. 2 StromGVV). Der Zähler-Sensor muss dasselbe Zählwerk zeigen wie die Rechnung. Ist der berechnete
Verbrauch negativ, meldet der Sensor `meter_reading_inconsistent`. Die Attribute `gap_kwh` und `gap_split`
(`single_price` oder `time_proportional`) am Sensor „Kosten im Abrechnungszeitraum“ zeigen die Lücke.

Gebühren (z. B. Messstellenentgelt) haben einen Abrechnungsweg:

- **Lieferant:** steht auf der Rechnung des Lieferanten und zählt zu Saldo und Abschlag.
- **Separat:** eigene Rechnung, z. B. vom Messstellenbetreiber; zählt zu den Kosten, nicht zum Saldo.
- **Unbekannt (nicht im Saldo):** noch nicht geklärt; zählt zu den Kosten, nicht zu Saldo und deckendem Abschlag.
  Beide Sensoren nennen den ausgelassenen Betrag (`unassigned_fees_eur`) und den Code `fee_billing_unknown`.

Ein negativer Betrag ist eine Gutschrift (z. B. die pauschale Netzentgelt-Reduzierung nach § 14a EnWG Modul 1); ein
Betrag 0 beendet die Gebühr. Einmalbeträge wie ein Bonus sind negativ.

## Sensoren

Je Vertrag ein Gerät mit diesen Sensoren. Aktualisierung stündlich und bei jeder Änderung des Vertrags.

| Sensor | Zustand | Wichtige Attribute |
|---|---|---|
| Arbeitspreis | aktueller Preis in €/kWh | `energy_type`, `price_schedule`, `fixed_eur_year`, `next_price`, `next_valid_from`, `price_guarantee_until` |
| Feste Kosten | Grundpreis plus Gebühren in €/Jahr | `by_supplier_eur_year`, `separate_eur_year`, `unknown_eur_year`, `fees` |
| Abschlag | aktueller Abschlag in € | `advance_schedule`, `next_advance`, `next_valid_from`, `advances_per_period`, `billing_start`, `billing_end`, `due_dates` |
| Kosten im Abrechnungszeitraum | Kosten bisher in € | `energy_eur`, `fixed_eur`, `one_offs_eur`, `separate_eur`, `unknown_eur`, `consumed_kwh`, `gap_kwh`, `gap_split` |
| Gezahlte Abschläge | fällige Abschläge bis heute in € | `count` |
| Erwarteter Saldo | Prognose am Zeitraumende in €; positiv = Nachzahlung, negativ = Guthaben | `basis`, `expected_cost_eur`, `advances_total_eur`, `remaining_kwh`, `unassigned_fees_eur` |
| Deckender Abschlag | Abschlag, der den Verbrauch deckt, in € (nur Hinweis, ändert nichts) | `period_kwh`, `basis`, `unassigned_fees_eur` |

Ist ein Wert nicht berechenbar, ist der Zustand „unbekannt“ und das Attribut `missing` nennt die Gründe:
`no_current_price`, `no_advance`, `no_statistics`, `statistics_start_after_period_start`, `no_price`,
`no_forecast_basis`, `billing_start_in_future`, `meter_reading_inconsistent`. Der Code
`forecast_unit_unsupported` (Prognose-Sensor mit fremder oder fehlender Einheit, wird ignoriert) und der Code
`forecast_unavailable` (Prognose-Sensor eingetragen, aber ohne brauchbaren Zustand) stehen bei Saldo und deckendem
Abschlag; gerechnet wird dann mit dem Vorjahr, wenn es vorliegt. Der Code `fee_billing_unknown` ist eine Warnung: Der Wert ist
berechnet, enthält aber Gebühren unbekannten Abrechnungswegs nicht.

## Rechenweg

- **Preis zu einem Zeitpunkt:** Eintrag mit dem letzten Stichtag bis dahin. Vor dem ersten Eintrag ist der Preis
  unbekannt; es gibt keinen Ersatzwert.
- **Abrechnungszeitraum:** rollt automatisch weiter (Beginn + k × Länge).
- **Kosten bisher:** Stundenwerte des Zählers aus der Langzeitstatistik × Preis der jeweiligen Stunde, dazu feste
  Kosten tagesanteilig (Betrag pro Jahr ÷ 365) und Einmalbeträge bis heute. Ein Preiswechsel mitten im Zeitraum wird
  stundengenau berücksichtigt. Beginnt die Statistik nach dem Zeitraumbeginn, ist der Wert unbekannt.
- **Abschläge:** Termin i liegt im Monat des Zeitraumbeginns plus i Monate am Fälligkeitstag; liegt Termin 0 vor
  dem Zeitraumbeginn, rücken alle um einen Monat. Termine ab dem Zeitraumende entfallen. Der Betrag je Termin ist der
  Abschlag mit dem letzten Stichtag bis zum Termin.
- **Erwarteter Saldo:** Kosten bisher + erwartete Restkosten + künftige Einmalbeträge − alle Abschläge des
  Zeitraums, nur Posten über den Lieferanten. Restverbrauch: erst der Prognose-Sensor (gleichmäßig auf die Resttage
  verteilt, je Tag mit dem dann gültigen Preis), sonst der Verbrauch des gleichen Zeitraums im Vorjahr (nur bei
  vollständiger Statistik, je Stunde mit dem Preis der künftigen Stunde), sonst unbekannt. Es gibt keine lineare
  Hochrechnung, die bei einer Wärmepumpe im Winter grob falsch wäre.
- **Deckender Abschlag:** (Verbrauch des Zeitraums × aktueller Arbeitspreis + feste Kosten über den Lieferanten) ÷
  Abschläge je Zeitraum. Verbrauch: letzter vollständiger Abrechnungszeitraum aus der Statistik, sonst bisheriger plus
  erwarteter Restverbrauch.

## Vertrag für andere Integrationen

Der Sensor „Arbeitspreis“ ist die Schnittstelle. Jede andere Quelle mit denselben Angaben erfüllt sie genauso:

- Zustand: Arbeitspreis brutto, Einheit `€/kWh`.
- `energy_type`: Energieart (`electricity`).
- `price_schedule`: Liste `{valid_from, energy_price_eur_kwh, fixed_eur_year}` über alle Stichtage von Preisen und
  Gebühren. Damit lässt sich auch ohne Recorder-Verlauf der Preis eines vergangenen Tages bestimmen.
- `fixed_eur_year`: aktuelle feste Kosten (Grundpreis plus alle Gebühren) in € pro Jahr.

Im Energie-Dashboard lässt sich der Arbeitspreis als „Entität mit aktuellem Preis“ wählen; der Stichtag gilt dort
dann auch.

## Grenzen

- Stufe 1 kennt nur Strom. Gas, Heizöl und Pellets folgen.
- Der Grundpreis erscheint nicht im Energie-Dashboard (Grenze des Home-Assistant-Kerns).
- Der Saldo kann von der Rechnung des Lieferanten abweichen, wenn der Lieferant den Verbrauch schätzt statt abzulesen
  oder Preisänderungen nach Erfahrungswerten verteilt (§ 12 Abs. 2 StromGVV). Die Integration rechnet je Stunde mit
  dem gültigen Preis.
- Nicht enthalten: Zeitfenster-Preise (§ 14a Modul 3), dynamische Börsentarife, Einspeisevergütung.

## Quellen

- § 40b EnWG (Abrechnungszeitraum): https://www.gesetze-im-internet.de/enwg_2005/__40b.html
- § 12 StromGVV (Preisänderung im Abrechnungszeitraum): https://www.gesetze-im-internet.de/stromgvv/__12.html
- § 13 StromGVV (Abschläge): https://www.gesetze-im-internet.de/stromgvv/__13.html
