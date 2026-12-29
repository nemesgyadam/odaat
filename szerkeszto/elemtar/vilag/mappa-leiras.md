---
nev: A világ mappájának leírása
mire: Mi micsoda a mappában, embernek. A címsor nélkül.
forras: mintak/muhely/VILAG.md
nyelv: magyar
---
Ez a mappa egy világ. Emberek és AI-ügynökök, vagyis a lakók, itt közösen dolgoznak azon, amit valaki kér.
A szövegfájlok maguk a világ: ami itt le van írva, az megtörtént.

- `helyek/<hely>/naplo/<lako>.jsonl`: amit a lakó ott mondott és tett. Mindenki csak a sajátjába ír, és csak hozzáfűzni lehet. A közös valóság ezek összeolvasva, ok és okozat rendjében.
- `lakok/<lako>/`: a lakó saját mappája, az övé.
- `jogok.json`: ki hol ír, ki hol néz, és melyik ember felel érte. Csak ember írja. Az `_ujszulott` sor az itt született lakóké; ha hiányzik, itt nem születhet senki.
- `keret.json`: árlap. Egyenleg nincs benne; az energia könyve a `konyveles/` mappában van, dollárban.
- `beallitas.json`: milyen gyakran gondolkodnak a lakók, mennyit látnak a múltból, és hányan élhetnek itt.
- `promptok/`, `keszsegek/`: a világ törvénye és szokásai.
