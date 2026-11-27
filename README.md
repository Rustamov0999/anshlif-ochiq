# Anshlif — rudali shliflar tahlili (Windows dasturi)

Olympus BX51 qaytgan yorug'likdagi snimkalari bo'yicha: rudali donalarni topish va sanash, minerallarni aniqlash
(23 ta: pirit, xalkopirit, bornit, kovellin, xalkozin, digenit, molibdenit, sfalerit, galenit, magnetit, gematit,
getit, temir gidrooksidlari, kuprit, arsenopirit, enargit, fahlorudalar, tug'ma oltin, tug'ma mis, markazit,
pirrotin, ilmenit, rutil), o'lchamlar (mkm, Feret), assotsiatsiyalar va Word hisobot.

## Yuklab olish
**Releases** bo'limidan **Anshlif-Setup.exe** ni yuklab oling va o'rnating (administrator huquqi kerak emas).
O'rnatmasdan ishlatish: **Anshlif-papka.zip** → papkaga chiqarib, `Anshlif.exe`.

Talab: Windows 10/11, 64-bit, Microsoft Edge (Windows'da bor). Internet kerak emas.

## Nima bor
- **O'z bazasi** (SQLite, `%APPDATA%\Anshlif\anshlif.db`): namunalar, donalarga qo'yilgan metkalar (etalonlar),
  minerallar kutubxonasi. Har kuni zaxira nusxa (`backups\`, oxirgi 14 kun). Buzilgan fayl avtomatik tiklanadi.
- **O'z kutubxonasi**: 23 ta mineral — rang belgilari (xalkopiritga nisbatan), zichlik, formula, tavsif.
  Manbalar: mutaxassis belgilagan BX51 donalari; UPM Specular Reflectance DB (Madrid politexnika universiteti,
  450–650 nm spektrlar) — BX51 kamerasi modeli orqali; Criddle & Stanley QDF; Craig & Vaughan.
  Dasturning o'zida tahrirlanadi; o'zgartirilgan yozuvlar yangilanishda saqlanib qoladi.
- **Hisob yadrosi** (Python · numpy · OpenCV · scikit-image) alohida jarayonda ishlaydi: oyna qotmaydi.
  Jarayon qotib qolsa yoki qulasa, avtomatik qayta ishga tushadi, interfeys esa brauzerdagi zaxira yadroga o'tadi.
- TIFF (16 bit ham), JPG, PNG, BMP; yashil chizg'ich bo'yicha avtomatik masshtab.

## Tuzilishi
| Fayl | Vazifasi |
|---|---|
| `anshlif/app.py` | ishga tushirish, Edge oynasi (ilova rejimi), bitta nusxa, oyna yopilganda chiqish, o'z-o'zini tekshirish |
| `anshlif/server.py` | 127.0.0.1 dagi server (maxfiy token): sahifa, baza, hisob, saqlash |
| `anshlif/engine.py` | donalarni ajratish va o'lchash (interfeysdagi `countCore` bilan bir xil natija, ~3× tez) |
| `anshlif/jobs.py` | alohida jarayon, vaqt chegarasi, qayta ishga tushirish |
| `anshlif/db.py` | SQLite baza, kutubxona, zaxira nusxalar |
| `anshlif/library.py` | minerallar kutubxonasi (boshlang'ich qiymatlar) |
| `web/index.html` | interfeys (minerallarni aniqlash, kataklazlangan donalarni birlashtirish, hisobot) |
| `web/shim.js` | interfeys ↔ dastur aloqasi, kutubxona bo'limi |

`main` ga har push'da GitHub Actions: testlar → `Anshlif.exe` → yig'ilgan dasturni ishga tushirib tekshirish (yadro, baza,
Edge oynasi, sahifa) → o'rnatuvchi → o'rnatilgan dasturni tekshirish → Releases.

Testlar: `python -m pytest tests` (shu jumladan aniqlik testi: 6 ta haqiqiy BX51 snimkasi, mutaxassis belgilagan 13 ta dona).

## Yaratuvchi
Yaratuvchi: **Rustamov_Oybek** (Claude (Anthropic) yordamida).

© 2026 Rustamov_Oybek
