# Sofa Control - panel dnia

Lokalny panel do pipeline'u `sofa`, wyłącznie na `http://127.0.0.1:8790/`. Uruchamia istniejące
skrypty i czyta artefakty oraz logi. Nie liczy niczego, co trafia na kupon.
Plan i decyzje: `docs/sofa/PLAN_SOFA_CONTROL_2026-12-07.md`.
Kod: `apps/sofa_control/`, z własnym `.venv` i testami.

## Uruchomienie

```bash
cd apps/sofa_control && uv sync          # raz
apps/sofa_control/bin/sofa-control       # panel na 127.0.0.1:8790
```

Na Macu, jeśli chcesz:

- `apps/sofa_control/bin/install-macos.sh` instaluje LaunchAgent `local.sofa-control` i
  `~/Applications/Sofa Control.app` (ikona w Docku otwiera panel). Instalacja jest tylko dla
  Twojego użytkownika, bez sudo.
- `--dry-run` pokazuje, co skrypt by zrobił, i niczego nie zmienia.
- `bin/uninstall-macos.sh` usuwa agenta i aplikację. Katalog `state/` zostaje.

## Fazy i przełącznik wykonania

Plik `apps/sofa_control/state/settings.json`, klucz `"execute_enabled": true|false`.
Domyślnie `false`.

| faza | co panel robi | `execute_enabled` |
|---|---|---|
| A. Podgląd | czyta artefakty, logi, `day_status`, `/health` mostka; dzień robi `/sofa-day` | `false` |
| B. Cień | "Cień: obserwuj dzień" zapisuje, co i kiedy panel by uruchomił, obok `/sofa-day` | `false` |
| C. Przejęcie | "Start dnia" wykonuje sofa-day krok po kroku | `true` |

Z wyłączonym przełącznikiem panel nie uruchamia niczego, co pisze: przebudowy, rozliczenia,
merge, agentów ani przebiegu dnia. Działają tylko akcje tylko-do-odczytu
(`day_status`, `audit_ledger`, `audit_clv`, katalog "CZYTA") i tryb cienia.

## Ekrany

- **Pulpit dnia** (`/day/<D>`):
  - mostek i pętle;
  - przebieg etapów i kupon;
  - **Start dnia**: plan teraz, oś czasu cienia, karty awarii z "Ponów krok" i
    "Poproś Claude'a o diagnozę";
  - **Rozmowy** (`/kupon`, `/sofa-analyze`);
  - akcje, weryfikacja, logi i `day_status`.
- **Przebudowa** (`/day/<D>/rebuild`): najpierw plan (`--dry-run`), potem "Wykonaj". Plan jest
  ważny przez 30 minut. Przebudowa idzie tylko przez `rebuild_day.py`.
- **Zadania** (`/jobs`): każdy job ma log na żywo, kod wyjścia i blokady. Przerwać można tylko
  odczyt albo agenta. Pętli ani Chrome panel nigdy nie zabija.
- **Katalog** (`/catalogue`): 117 skryptów. Z panelu uruchamiają się tylko te tylko-do-odczytu;
  pozostałe pokazują samą komendę.
- **Historia** (`/history`): ledger dzień po dniu. Każdy sport, nogi usunięte odczytem i grupy
  epok są pokazane osobno, bez sumowania. Zakres przelicza `audit_ledger.py`.

## Zasady, których panel pilnuje

- **Jeden pisarz.** Blokady obejmują dzień, mostek z bazą, joby ciężkie i ledger. Liczą się też
  procesy spoza panelu, np. `/sofa-day` w sesji Claude'a.
- **Przebudowa** idzie tylko przez `rebuild_day.py`, nigdy przez etapy ręcznie.
- **Agenci:**
  - weryfikator przez cienkiego dyspozytora (Opus → podagent `sofa-verifier`);
  - `/kupon` i `/sofa-analyze` jako sesje `claude -p`, odpowiedzi przez `--resume`;
  - nigdy `--bare`.
- **Panel niczego nie ustawia ani nie zmienia** w:
  - `SOFA_TARGET_RPS`, `SOFA_MAX_CONCURRENCY`, `MIN_INTERVAL_MS`, `SOFA_NOW`;
  - `.env`, `settings.local.json`.
- **Bez ceny buildera i bez stawek.**
