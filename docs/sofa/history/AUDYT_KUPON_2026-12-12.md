# Audyt /kupon 2026-12-12

Powód: wieczór 11.12 (okno 20-23) - 4 kupony czatowe, 1 wszedł, 8/12 nóg (oczekiwane ~9). Operator:
audyt i eksperymenty, miara = trafność kuponu poza próbą, wdrożenie tylko przy przedziale bez zera.

Podział: uczenie < 11-15, test >= 11-15, bootstrap blokami dni; grupy epok zsumowane (to test
zależności i doboru, nie wynik księgi). Skrypty i dane: scratch sesji (nie w repo).

## Wyniki
1. **Korelacja nóg** (265 tys. nóg): rho reszt +0,001 (ten sam dzień), +0,003 (ta sama liga i
   rodzina). Kupony losowane jak /kupon trafiają tyle, ile iloczyn pewności (2 nogi +0,8 pp
   [-0,2; +1,7], 3 nogi +0,6 pp [-0,7; +1,6]). Dywersyfikacja rodzin / lig / kierunków - brak zysku.
2. **Szansa nogi:** obecne min(pewność, 1/kurs) wygrywa lub remisuje z przesunięciem ku cenie
   (literatura: "optimizer's curse") - zostaje.
3. **Liczba nóg do ~2** (2/3/4): bez stałego porządku - szum.
4. **Kurs urósł > 2% przed startem:** trafność 0,733 przy pewności 0,782 (uczenie), 0,742 przy
   0,769 (test) - potwierdza istniejącą regułę /kupon (świeży kurs, wzrost > 2% -> noga wypada).
5. **Pewność w zakresie /kupon:** piłka skalibrowana (0,777 -> 0,782); w paśmie kursu pewność
   prawie nie odróżnia nóg (AUC 0,51-0,52) - to sufit doboru. Koszykówka przecenia rynki stron
   o 7,6 pp [-13,6; -3,1] (n 438); poprawka poza próbą -0,017 log loss [-0,039; +0,004] - nie
   przeszła, pomiar ponownie przy n >= 300 nóg testowych.
6. **Przegrane 11.12** (rożne Bolton/Viseu, BTTS 1. poł. Udinese, Tenerife) - komórki skalibrowane
   lub w szumie.

## Decyzja
Nic nie wdrożone: żaden wariant nie przeszedł progu. Wpis w model-state.md (d).
