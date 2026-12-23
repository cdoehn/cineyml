# CineYML in SpecRoad

Das [SpecRoad-Projekt](specroad.json) ist die allein maßgebliche Spezifikation für CineYML. Änderungen an Anforderungen, Beispielen, Prüffällen und der Umsetzungsreihenfolge werden in SpecRoad gepflegt. Der Dokumentstatus in SpecRoad zeigt, ob die Fassung bereits freigegeben ist.

Die beiden Lesefassungen lassen sich offline öffnen. Ihre Verweise funktionieren, wenn beide Dateien im selben Ordner liegen.

- [Produktspezifikation](generated/CineYML.html) mit den Regeln, Beispielen und Prüffällen
- [Implementierungsplan](generated/CineYML-Implementierungsplan.html) mit Zwischenständen, Voraussetzungen und Abnahmekriterien

Beide Dateien sind Momentaufnahmen. Beim nächsten Export werden direkte Änderungen überschrieben.

Der geprüfte Werkzeugstand ist **SpecRoad 1.2.0**. Das Projekt verwendet Schema `0.3.0`. Die Produktversionen 1.0 bis 2.3 beschreiben den Funktionsumfang von CineYML. Die Projektformatkennung `cineyml_version: "1.1"` ist davon unabhängig.

## Nach Produktversion lesen

Die Lesefassung öffnet sich mit dem gesamten Entwurf. Unter „Umfang bis einschließlich“ lässt sich eine Produktversion auswählen. Navigation, Suche, Anforderungen, verknüpfte Prüffälle und Druckansicht berücksichtigen diese Auswahl. Der Stand 1.0 umfasst bereits den Animatic aus lokal bereitgestellten Bildern.

Die Übersicht „Produktversionen“ im ersten Kapitel liefert die Texte der Auswahl. Jede Anforderung und jeder Prüffall trägt in SpecRoad neben dem Tabellentag genau eine Versionsangabe, etwa `v1.0`. Die Tabellen lesen diese Angabe aus `/tags/1`. Die Versionsangabe an den Textblöcken steuert, ab wann die Lesefassung sie zeigt. Bestehende externe Prüfkennungen bleiben unverändert.

## Mit dem Implementierungsplan arbeiten

Der [native SpecRoad-Plan](spec/implementation-plans/SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH.md) führt die acht Versionen von 1.0 bis 2.3. Er ist die einzige editierbare Planquelle. Die HTML-Suche findet Einträge nach Thema, Schritt, Anforderungs- oder Prüfkennung.

Der Einstieg ist [1.0-01](generated/CineYML-Implementierungsplan.html#p-1-0-01). Die ersten Filmziele sind [die lokale MP4](generated/CineYML-Implementierungsplan.html#p-1-0-12), [der Animatic am Bahnhof](generated/CineYML-Implementierungsplan.html#p-1-0-15) und [die Abnahme von 1.0](generated/CineYML-Implementierungsplan.html#p-1-0-17). Jeder Versionsabschluss umfasst die früheren Abnahmen. Die mit KANN verbundenen Schritte sind optional. Für SOLL gilt die Begründungspflicht der Spezifikation.

Die Einträge binden die jeweiligen Anforderungen mit Revision und Kontext. Wenn mehrere Schritte zusammen eine Anforderung erfüllen, führt der Plan die Beiträge zusammen. Bei einer geänderten Anforderung die Bindung inhaltlich prüfen. Die Prüffallkennungen stehen in den Notizen der Schritte. Der Erledigungsstand kommt aus den Kontrollkästchen im Plan. Eine vollständige Zuordnung belegt die Planung. Für die Produktabnahme braucht es die beschriebenen Ergebnisse.

Mit SpecRoad lassen sich die Planabdeckung und der Fortschritt getrennt abfragen.

```sh
plan=SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH
specroad plan coverage "$plan" --project spec
specroad plan progress "$plan" --project spec --summary
```

## Beide Lesefassungen aktualisieren

Die folgenden Befehle mit installiertem SpecRoad und Python 3 im Stammverzeichnis des CineYML-Repositorys nacheinander ausführen.

```sh
specroad version
specroad project inspect --project spec
specroad validate --project spec --code-root . --strict
python3 spec/lesefassung/erzeugen.py
```

Der Export liest den Plan mit `specroad render --plan` und das primäre Dokument mit `specroad render`. Er übernimmt die Gliederung und verlinkt Schritte, Anforderungen und Prüffälle. Der Abschnitt „Dokumentstand“ enthält die verwendete SpecRoad-Version, den fachlichen Stand, die Dokumentkennung, die Revision und die Prüfsumme des Modells.

Mit `specroad project inspect --project spec --code-root . --format json | python3 tools/check_docs.py` prüfst du den Modellstand beider Lesefassungen, ihre internen Links und die Befehlsreferenz in der README.
