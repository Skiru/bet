# Pre-rejestracja: bez capa pasma ceny w piłce (zapisana 2026-12-07, przed danymi testu)

Źródło tropu: `POMIAR_OFFSET_GAP_K_2026-12-07.md`, sekcja „Trop: cap pasma ceny
w piłce i tenisie”. Ten plik ustala test, zanim pojawi się choćby jeden dzień
danych testowych. Nic nie jest włączone. Dni, na których trop zauważono
(do 12-06), nie wchodzą do oceny.

## Hipoteza

W piłce cap pasma ceny (`line_evidence.band_cell`, `PRICE_BANDS`) obniża
pewność nóg, które realizują się na poziomie swojej pewności bez capa.
Zdjęcie capa tylko w piłce (wariant **VF**) prognozuje wynik lepiej niż stan
zainstalowany (**V0**). Koszykówka, siatkówka, CS2, hokej i tenis zostają przy
capie. Tenis nie jest testowany: na T2 był słabszy.

## Dane

- Dokładnie wiersze porannego `fit_line_evidence` (ten sam skład co w
  `measure_offset_gap_k.py`). Uczenie: linie przed 2026-12-08. **Test: linie
  rozliczone z dni 2026-12-08 .. 2026-12-28** (21 dni). Okna ani progów nie
  zmienia się po obejrzeniu danych.
- Pomiar wolno uruchomić najwcześniej rano 2026-12-29, po rozliczeniu 12-28.
  Krótszego okna nie ma. Gdy w teście jest mniej niż 3 000 drukowalnych linii
  piłki w V0, wynik to NOT_MEASURABLE (bez przedłużania w locie).
- K offsetu = 800, czyli stan zainstalowany od 12-08. V0 i VF różnią się
  wyłącznie capem w piłce.
- Bootstrap po meczach, 2 000 powtórzeń, seed 11.

## Próg przyjęcia (PASSED VF vs V0), tylko piłka

1. Δ log loss (VF − V0) na wszystkich liniach piłki z krzywą: 95% CI w całości < 0.
2. Δ log loss na liniach z krzywą ≥ 0,70: punkt ≤ 0.
3. Nogi WCHODZĄCE (drukowalne w VF, a nie w V0; symulacja druku jak w
   `measure_offset_gap_k.printable`): realised − pewność ≥ −1 pp (punkt), a
   dolna granica CI ≥ −3 pp.
4. Żadna rodzina piłki z n ≥ 2 000 linii nie ma Δ log loss z CI w całości > 0.

Wszystkie cztery → PASSED, a włączenie wymaga zgody operatora
(przełącznik w `bet.sofa.epochs` od następnego dnia 00:00Z). Inaczej NOT_PASSED.
ROI i podatek nie są kryterium. Brakujące elementy symulacji druku (marża
drabinki 15%, bramki kształtu, wiek próby, świeżość ceny, odczyty) raport
nazywa, tak jak w pomiarze 12-07.
