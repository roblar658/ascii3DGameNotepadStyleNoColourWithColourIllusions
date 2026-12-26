# 3D Natt-ASCII: Bygård, 4 innbyggere, snakkebobler og auto-kamera

Et rent Python 3-prosjekt (kun standardbiblioteket + `tkinter`) i **mørk nattmodus** som kombinerer et høyoppløst, raytracet 3D-bykvartal i ren 7-bits ASCII med en spillbar figur, 4 vanlige folk som spaserer rundt, snakkebobler og automatisk kamerabytte når du går ut over skjermkanten.

Med mikroskopisk skriftstørrelse (`3 px` standard, justerbart ned til `2 px`) og ~75 000+ ASCII-tegn per bilde smelter enkelttegnene sammen til realistisk nattlys, stjernehimmel, opplyste leilighetsvinduer og varme gatelykter.

## Bilder

<img width="959" height="562" alt="image" src="https://github.com/user-attachments/assets/6f4e59a6-4aca-4d6c-910c-6fd66f23fd31" />
<img width="959" height="569" alt="image" src="https://github.com/user-attachments/assets/6f9e9c6c-f19d-4fc1-9f72-17e6250aa0d6" />
<img width="956" height="557" alt="image" src="https://github.com/user-attachments/assets/cabf805e-c186-4c7d-b5b3-05ba77828ad6" />
<img width="959" height="563" alt="image" src="https://github.com/user-attachments/assets/21ca435b-7bac-4bac-8de3-2b9b4b00fbc8" />
<img width="958" height="545" alt="image" src="https://github.com/user-attachments/assets/dfed87ee-1d53-4c89-b771-f1bbe4a0a86b" />


## Funksjoner

* **Kun mørk nattmodus:** Stjerneklar nattehimmel med månelys, 12 gatelykter rundt hele kvartalet, opplyste vinduer med gardiner/persienner, opplyst klokkegavl og varm belysning på fortau, brostein og figurer.
* **4 vanlige folk (`Ingrid`, `Ola`, `Maja`, `Henrik`):** Spaserer rundt hele bygården og langs hovedgaten. Når du nærmer deg dem, **stopper de opp og snur seg mot deg**.
* **Interaksjonsmelding og snakkebobler:** Når du står i nærheten av en person dukker meldingen `[E] Snakk med <Navn>` opp over hodet deres (og i statuslinjen). Trykk `E` (eller `Enter`) for å åpne en **snakkeboble** med en tilfeldig av **20 predefinerte norske setninger**.
* **Automatisk kamerabytte rundt hele kvartalet:** Når du går ut mot venstre eller høyre bildekant, bytter spillet automatisk til neste kameraområde (`Hovedgate (Sør)` ↔ `Vestgate (Vest)` ↔ `Bakgate (Nord)` ↔ `Østgate (Øst)`). De andre sonene forhåndsbakes i bakgrunnen og lagres i `.cache/` for øyeblikkelig bytte.
* **Hopping og 3D-plattformer:** Full 3D-fysikk med variabel hopphøyde (`Mellomrom`), coyote time, hoppbuffer, støvskyer og mulighet til å hoppe opp på parkbenker, trekasser, plantekasser, steinpiedestaler og porttrappen.

## Kjøring

Pakk ut zip-filen og kjør fra mappen `ascii_3d_world_night`:

```bash
python3 main.py
```

På Windows PowerShell:

```powershell
.\run.ps1
```

### Valgfrie kommandolinjeflagg

* Enda mindre skrift og høyere oppløsning:
  ```bash
  python3 main.py --font-size 2 --rows 210
  ```
* Deaktiver disk-cache eller multikjerne-baking ved behov:
  ```bash
  python3 main.py --no-cache --single-thread
  ```

## Kontroller

| Tast | Handling |
| :--- | :--- |
| `W` `A` `S` `D` eller piltaster | Beveg figuren i 3D (gå ut over kanten for automatisk kamerabytte) |
| `Mellomrom` (`Space`) | Hopp (hold inne for høyere hopp) |
| `Shift` | Løp / lengre hopp |
| `E` eller `Enter` | Snakk med nærmeste person (åpner snakkeboble med tilfeldig setning) |
| `+` / `-` / `0` | Juster mikroskopisk skriftstørrelse (`2 px` – `12 px`) |
| `R` | Tilbakestill figuren foran hovedporten |
| `Esc` | Avslutt |
