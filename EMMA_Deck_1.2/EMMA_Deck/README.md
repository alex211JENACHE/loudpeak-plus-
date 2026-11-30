# EMMA Deck 1.3

Inlocuitor stabil pentru softul Loupedeck, pentru Loupedeck+ (Windows 10 / Linux Mint).

## Instalare (Windows)
1. Dezarhiveaza folderul unde vrei sa ramana (ex. Desktop).
2. Dublu click pe `INSTALEAZA_EMMA_Deck.bat` (o singura data). Pune iconita "EMMA Deck" pe Desktop.
3. Inchide programul Loupedeck oficial (tine aparatul ocupat).
4. In Lightroom Classic: File > Plug-in Extras > "EMMA Deck - porneste conexiunea" (la fiecare pornire a Lightroom).
5. Porneste de pe iconita "EMMA Deck". Se deschide fereastra cu poza aparatului.

## Folosire
- **Metoda rapida**: alegi ce vrei sa faca, apesi "Atribuie", apoi apesi/rotesti pe aparat.
- Click pe un control din poza: "Invata de pe aparat" + alegi actiunea.
- Butoane in plus: le adaugi cu nume si le tragi pe poza.
- Profiluri: salvezi/incarci seturi de atribuiri (sus-dreapta). Culoarea aplicatiei: cele 6 buline.
- Crop: buton cu "CROP: comuta" -> dialul roteste cropul, sagetile muta cadrul, "CROP ZOOM" strange cadrul.

## Nou in 1.3
- **Interfata noua**: bara de scene in stanga, aparatul la mijloc, valoarea miscarii apare peste control cand rotesti.
- **Scene**: salvezi un set de atribuiri (ex. Culling, Culoare, Portret). Scena activa se salveaza singura. Treci intre ele din lista sau cu un buton de pe aparat (actiunea „Scena: ...”). Pune butonul de schimbare in fiecare scena.
- **Retete**: un buton misca mai multe slidere deodata (ex. „Piele calda”), cu putere reglabila. Se creeaza din „Reteta noua”, apoi o alegi ca actiune pentru un buton.
- **Undo**: butonul „Undo ultima miscare” (si actiune pentru buton de pe aparat) anuleaza pe rand ultimele miscari de slidere si retete. La capetele intervalului poate ramane o mica diferenta.
- Nu exista inca: schimbarea automata a scenei dupa modulul Lightroom si citirea valorii reale din Lightroom (pluginul trimite doar comenzi).

Profilul se salveaza in %APPDATA%\EMMADeck\profile.json.

## Linux
`./install.sh` apoi `./porneste.sh` (netestat pe Linux Mint).
