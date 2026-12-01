# Customer Complaint RAG

A projekt célja egy olyan RAG-alkalmazás létrehozása volt, amely a [fogyasztovedelem.hu fogyasztóvédelmi panaszlevelei](https://fogyasztovedelem.hu/Varia_x/levelek.htm) és az ezekhez kapcsolódó válaszok alapján képes hasonló fogyasztóvédelmi kérdések megválaszolására. A témaválasztást a munkám során fejlesztett, mesterséges intelligenciára épülő ügyintéző szolgáltatás is motiválta: a két fejlesztés tapasztalatai és ötletei kölcsönösen hasznosíthatóak.

A prototípus három chunkolási konfiguráció összehasonlítását, szemantikus keresést, magyar válaszgenerálást és a válaszok utólagos ellenőrzését támogatja. A beadandó dokumentumállománya **410 kiválasztott dokumentumból** áll. Egy dokumentum egy ügyet jelent: panaszt, az elérhető kapcsolódó válaszokat és a hozzájuk tartozó metaadatokat.

Ez az útmutató az átadott alkalmazás indítását, kipróbálását és a kísérletek megismétlését mutatja be. A futtatáshoz a kiválasztott dokumentumállományt használó, elkülönített Docker-környezet tartozik.

## Architektúra és mappaszerkezet

```text
Böngésző -> Angular kliens -> FastAPI API
                              ├─ előfeldolgozás -> dokumentumok (JSONL)
                              ├─ chunkolás -> chunkok (JSONL)
                              ├─ Ollama / bge-m3 -> embeddingek -> ChromaDB
                              ├─ keresés -> kontextus -> Ollama / qwen3:4b -> válasz
                              └─ beszélgetések és auditadatok -> SQLite
```

A backend Python/FastAPI-alapú, a kliens Angular-alkalmazás. Az Ollama helyben futtatja az embedding- és nyelvi modelleket. A ChromaDB a vektorokat, szövegeket és keresési metaadatokat tárolja. A böngésző `/api` kéréseit Dockerben az nginx, helyi kliensfejlesztéskor az Angular proxy továbbítja a backendnek.

```text
CustomerComplaintRAG/
├─ app/                         Python backend
│  ├─ main.py                   FastAPI belépési pont
│  ├─ api/                      HTTP-réteg és függőségek
│  │  └─ routers/               Chat, keresés, előfeldolgozás, statisztika, tesztkészlet
│  ├─ core/                     Környezeti és chunkolási konfiguráció
│  ├─ clients/                  A forrásoldalak letöltése
│  ├─ models/                   Belső dokumentum-, üzenet- és chunkmodellek
│  ├─ schemas/                  API- és JSONL-adatsémák, validáció
│  ├─ services/                 Feldolgozás, anonimizálás, embedding, retrieval, RAG
│  └─ repositories/             JSONL-, ChromaDB- és SQLite-adatelérés
├─ client/                      Angular kliens és saját Dockerfile
│  └─ src/app/
│     ├─ chat/                  Beszélgetések és válaszrészletek
│     ├─ search-tests/          Keresési konfigurációk összehasonlítása
│     ├─ statistics/            Állomány-, feldolgozási és chunkstatisztikák
│     └─ api-console/           API-műveletek kipróbálása
├─ config/chunking/             A három verziózott chunkolási YAML
├─ docker/                      ChromaDB- és ChromaDB UI-konfiguráció
├─ scripts/                     Beadási segédletek
├─ submission/output/           A beadott JSONL-dokumentumok és manifest helye
├─ output/                      A normál környezet feldolgozott állománya
├─ testset/                     30 teszteset, referenciaforrások és válaszelvárások
├─ Dockerfile                   Backend image, Python-függőségek és tokenizálók
├─ compose.yaml                 Normál, CPU-val is használható környezet
├─ compose.override.yaml        Opcionális NVIDIA GPU-beállítás
├─ .env.example                 Környezeti mintabeállítások
├─ requirements.txt             Python-függőségek és rendszerelőfeltételek
└─ requirements-dev.txt         Kiegészítő Python tesztfüggőségek
```

Az `output/` a normál feldolgozási környezet munkakönyvtára. A beadandó futtatásához használt Docker-konfiguráció kizárólag a `submission/output/` alatt átadott, kiválasztott dokumentumállományt csatolja; a teljes eredeti korpuszra nincs szüksége.

## Telepítési előfeltételek

### Dockeres futtatás

Windows alatt **Docker Desktop** szükséges, **WSL 2** háttérrendszerrel és Linux-konténerek használatával. Linux alatt **Docker Engine** és **Docker Compose v2 vagy újabb** szükséges.

A konténerek tartalmazzák a Python- és Node.js-környezetet, az alkalmazás függőségeit, valamint az Ollama és a ChromaDB szolgáltatásokat.

Az alapkonfiguráció CPU-val futtatható. Az opcionális GPU-konfigurációhoz NVIDIA GPU, megfelelő NVIDIA-illesztőprogram és Docker GPU-támogatás szükséges.

### Helyi fejlesztés

A backendhez **Python 3.12** és pip szükséges; a Dockerfile is ezt a Python-verziót használja. A klienshez a lockfájlban szereplő Angular-eszközök által támogatott **Node.js 22.22.3 vagy újabb 22.x**, valamint a projektben jelölt **npm 11.17.0** használható. Az Angular 22, TypeScript 6 és RxJS 7 függőségeit az `npm ci` telepíti a `client/package-lock.json` alapján; globális Angular CLI nem szükséges.

A Python-csomagok a `requirements.txt` fájlban szerepelnek: FastAPI, Uvicorn, Pydantic, BeautifulSoup, PyYAML, Hugging Face Tokenizers, Ollama kliens és ChromaDB kliens. A nem Python-alapú eszközök előfeltételeit ugyanebben a fájlban megjegyzések sorolják fel; ezeket a pip nem telepíti. A frontend függőséglistája a `client/package.json`, rögzített feloldása a `client/package-lock.json`.

## A beadandó indítása és a tudásbázis létrehozása

A következő PowerShell-parancsok a kicsomagolt projekt gyökérkönyvtárából futtathatók. A futtatáshoz a **`scripts/compose.submission.yaml` önálló konfiguráció** használható. Ez saját projektnevet, portokat, Ollama- és ChromaDB-volume-okat használ, ezért a normál `compose.yaml` fájllal nem vonható össze.

### 1. Dokumentumállomány és környezeti fájl

A csomagban a `submission/output/levelekN/documents.jsonl` fájlok tartalmazzák az előfeldolgozott dokumentumokat. A `submission/output/dataset_manifest.json` az állomány jegyzéke; a `document_count` mezőben ellenőrizhető a **410** dokumentum. Az indításhoz nincs szükség újabb dokumentumkiválasztásra, exportálásra vagy a forrásoldalak letöltésére.

```powershell
# Első indítás előtt a mintabeállítások másolása .env néven
# Meglévő .env esetén ez a lépés kihagyható.
Copy-Item .env.example .env

# A mellékelt export dokumentumszámának ellenőrzése:
(Get-Content submission/output/dataset_manifest.json -Raw | ConvertFrom-Json).document_count
```

A `--env-file .env` biztosítja, hogy a projekt gyökerében lévő beállításokat használja a Compose.

### 2. Konténerek indítása

CPU-s indítás:

```powershell
docker compose --env-file .env -f scripts/compose.submission.yaml up --build -d
docker compose --env-file .env -f scripts/compose.submission.yaml ps -a
docker compose --env-file .env -f scripts/compose.submission.yaml logs -f ollama-model-pull api
```

NVIDIA GPU-val az indítóparancs:

```powershell
docker compose --env-file .env -f scripts/compose.submission.yaml -f compose.override.yaml up --build -d
```

GPU-s használat esetén a későbbi Compose-műveletekhez is mindkét `-f` argumentum szükséges.

Az első build letölti a tokenizálókat. Az `ollama-model-pull` egyszeri szolgáltatás letölti a `bge-m3` embeddingmodellt és a `qwen3:4b` nyelvi modellt. A backend ezek sikeres letöltése után indul, a kliens az API healthcheckjére vár. Az `ollama-model-pull` sikeres befejezésekor az `Exited (0)` állapot rendben van. A naplókövetésből a `Ctrl+C` lép ki, a konténerek tovább futnak.

### 3. A három index felépítése

A konténerek elindítása még nem készíti el az embeddingeket. Az alábbi indexelő kizárólag a csatolt, kiválasztott dokumentumokat dolgozza fel, mindhárom chunkolási konfigurációval:

```powershell
# Előzetes ellenőrzés: oldalak és tervezett kérések száma, embedding nélkül
docker compose --env-file .env -f scripts/compose.submission.yaml exec -T api python -m scripts.index_dataset --api-url http://127.0.0.1:8000 --dry-run

# Chunkolás, embeddingek és ChromaDB-kollekciók létrehozása
docker compose --env-file .env -f scripts/compose.submission.yaml exec -T api python -m scripts.index_dataset --api-url http://127.0.0.1:8000
```

Az indexelő sorban halad az oldalakon és konfigurációkon, kiírja az előrehaladást, és a csatolt kimeneti mappában `index_progress.jsonl` naplót készít. A konténerből a belső API-port **8000**, a gazdagépről a beadandó API-portja **8002**. A chat az indexelés sikeres befejezése után használható.

Megszakított indexelés folytatása azonos embeddingmodell mellett:

```powershell
docker compose --env-file .env -f scripts/compose.submission.yaml exec -T api python -m scripts.index_dataset --api-url http://127.0.0.1:8000 --reuse-existing
```

A `--reuse-existing` a változatlan chunkok embeddingjeit újrahasználja. Modellváltáskor teljes újraindexelés szükséges, e kapcsoló nélkül. Az indexelő a hibás kérések után folytatja a munkát; a végén összesít, és hiba esetén nem nulla kilépési kódot ad.

### 4. URL-ek és portok

Az alábbi címek a beadandó Docker-konfigurációjának alapértékei:

| Szolgáltatás | Gazdagépről elérhető cím | Konténerport / szerep |
| --- | --- | --- |
| Angular kliens / chat | http://localhost:4201 | `client:80`, nginx |
| API | http://localhost:8002 | `api:8000` |
| Swagger | http://localhost:8002/docs | Interaktív API-leírás |
| OpenAPI séma | http://localhost:8002/openapi.json | Az API sémája |
| API-státusz | http://localhost:8002/api/v1/status | `{"status":"running"}` |
| Ollama API | http://localhost:11435 | `ollama:11434`, modellfuttatás |
| ChromaDB API | http://localhost:8003 | `chromadb:8000`, vektoradatbázis |

Az Ollama és a ChromaDB itt API-szolgáltatás, nem külön webes kezelőfelület. A beadandó nem indít ChromaDB UI-t. A portok csak a helyi gép `127.0.0.1` interfészére vannak publikálva. A konténerek egymást a belső szolgáltatásneveken és portokon érik el; ezek a külső portok módosításával nem változnak.

### 5. Rövid futtatási példa

A http://localhost:4201 címen új beszélgetés indítható. A `fixed_500_100_v1` konfiguráció kiválasztása után például a következő kérdéssel próbálható ki a rendszer: "A webáruház nem küldte el a megrendelt terméket. Mit érdemes most tennem?" A válasz melletti részleteknél megtekinthetők a keresési találatok és letölthető az audit JSON.

Ugyanez az API-n keresztül, indexelés után:

```powershell
$api = "http://localhost:8002/api/v1"
Invoke-RestMethod "$api/status"

# Önálló szemantikus keresés, legfeljebb öt találattal
$search = @{ query = "hibás mosógép garanciális javítása"; chunk_config_id = "fixed_500_100_v1"; top_k = 5 } | ConvertTo-Json
Invoke-RestMethod "$api/search" -Method Post -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($search))

# Beszélgetés és első RAG-válasz
$conversation = Invoke-RestMethod "$api/chat/conversations" -Method Post
$turn = @{ question = "A webáruház nem küldte el a megrendelt terméket. Mit tegyek?"; after = 0; chunk_config_id = "fixed_500_100_v1" } | ConvertTo-Json
Invoke-RestMethod "$api/chat/conversations/$($conversation.id)/turns" -Method Post -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($turn))

# Az első válasz teljes auditjának mentése
Invoke-WebRequest "$api/chat/conversations/$($conversation.id)/turns/1/audit" -OutFile rag-audit.json
```

Az `after` a már meglévő kérdés-válasz fordulók száma; a következő kérdésnél az aktuális értéket kell megadni. A válasz a korpusztól és a modell futásától függ; a példa nem rögzít elvárt válaszszöveget.

### Üzemeltetési parancsok

Az alábbi parancsok a CPU-s beadandó környezethez tartoznak:

```powershell
# Állapot és naplók
docker compose --env-file .env -f scripts/compose.submission.yaml ps -a
docker compose --env-file .env -f scripts/compose.submission.yaml logs -f api

# Leállítás a konténerek megtartásával, majd ismételt indítás
docker compose --env-file .env -f scripts/compose.submission.yaml stop
docker compose --env-file .env -f scripts/compose.submission.yaml start

# Újraindítás
docker compose --env-file .env -f scripts/compose.submission.yaml restart api client

# Forráskód vagy Dockerfile módosítása után új build és indítás
docker compose --env-file .env -f scripts/compose.submission.yaml up --build -d

# .env / Compose-beállítás módosítása után újralétrehozás
docker compose --env-file .env -f scripts/compose.submission.yaml up -d --force-recreate

# Modellbeállítás módosítása után letöltés és az API frissítése
docker compose --env-file .env -f scripts/compose.submission.yaml run --rm ollama-model-pull
docker compose --env-file .env -f scripts/compose.submission.yaml up -d --force-recreate api

# Leállítás és a konténerek eltávolítása, a volume-ok megőrzésével
docker compose --env-file .env -f scripts/compose.submission.yaml down
```

A `restart` önmagában nem érvényesíti a megváltozott környezeti értékeket. A `down` után az `up -d` újraindítja a környezetet a megőrzött adatokkal. A `down -v` **törli a beadandó ChromaDB- és Ollama-volume-jait**, így az indexeket és a modelleket is. A bind mountként csatolt `submission/output/` dokumentumait, chunkfájljait és `chat.sqlite3` beszélgetés-adatbázisát ez nem törli. ChromaDB-törlés után az indexelést ismét el kell végezni.

## Környezeti konfiguráció: `.env.example`

A mintafájl alapján létrehozott `.env` a Compose helyettesítési értékeit adja. Az API a Compose `environment` bejegyzésein át kapja a beállításokat. Helyben, közvetlenül indított Python-folyamat nem olvassa be automatikusan a `.env` fájlt.

### Portok és adatkönyvtár

| Bejegyzés | Mintaérték | Jelentés |
| --- | --- | --- |
| `APP_PORT` | `8000` | A normál környezet API-portja. |
| `CLIENT_PORT` | `4200` | A normál környezet kliensportja. |
| `OLLAMA_PORT` | `11434` | A normál környezet Ollama-portja. |
| `CHROMA_EXPOSED_PORT` | `8001` | A normál környezet ChromaDB-portja. |
| `SUBMISSION_API_PORT` | `8002` | A beadandó API-portja. |
| `SUBMISSION_CLIENT_PORT` | `4201` | A beadandó kliensportja. |
| `SUBMISSION_OLLAMA_PORT` | `11435` | A beadandó Ollama-portja. |
| `SUBMISSION_CHROMA_PORT` | `8003` | A beadandó ChromaDB-portja. |
| `SUBMISSION_OUTPUT_DIR` | `../submission/output` | A beadandó csatolt korpusza; a relatív útvonal a `scripts/` mappához viszonyított. |

### Feldolgozási és modellbeállítások

| Bejegyzés | Mintaérték | Jelentés |
| --- | --- | --- |
| `SOURCE_INSECURE` | `false` | A forrásoldal HTTPS-tanúsítványának ellenőrzése aktív. `true` kikapcsolja; a normál webes feldolgozásra vonatkozik. |
| `DEV_MODE` | `false` | A külön `/download` és `/process` hibakeresési végpontok engedélyezése. A beadandóban fixen `false`. |
| `OLLAMA_EMBEDDING_MODEL` | `bge-m3` | A dokumentumchunkok és kérdések közös embeddingmodellje; a modellletöltő is ezt használja. |
| `RAG_GENERATION_MODEL` | `qwen3:4b` | A keresőkérdés átírásához és a válaszgeneráláshoz használt Ollama-modell. |
| `EMBEDDING_BATCH_SIZE` | `32` | Egy embeddingkérésben feldolgozott chunkok száma. Memóriahiánynál csökkenthető. |
| `DEFAULT_CHUNK_CONFIG_ID` | `structural_hr_v1` | A normál keresési és embedding API alapértelmezett konfigurációja. A chat saját alapértéke `fixed_500_100_v1`; a felületen választható. A beadandó Compose ezt a változót nem továbbítja, ott a backend alapértéke érvényes. |

A beadandóban rögzített további beállítások: `OUTPUT_DIR=/workspace/output`, `CHAT_DB_PATH=/workspace/output/chat.sqlite3`, `READ_ONLY_CORPUS=true`, `DEV_MODE=false`, `OLLAMA_BASE_URL=http://ollama:11434`, `OLLAMA_EMBEDDING_CONTEXT_TOKENS=8192`, `CHROMA_HOST=chromadb`, `CHROMA_PORT=8000`. Az embedding tokenkerete a `num_ctx` opciót állítja; a túl hosszú szöveget a rendszer nem csonkolja automatikusan. A `READ_ONLY_CORPUS` a webes újrafeldolgozást tiltja; az embedding, chunkfájlok és chatadatok írása továbbra is lehetséges.

A generálás további alapértékei az `app/core/config.py` fájlban találhatók: `RAG_CONTEXT_TOKENS=8192`, `RAG_ANSWER_TOKENS=512`, `RAG_REWRITE_TOKENS=128`, `RAG_CONTEXT_SAFETY_TOKENS=256`, `RAG_OLLAMA_TIMEOUT_SECONDS=360`, `RAG_MAX_DISTANCE=0.50`. Konténeres felülírásukhoz a megfelelő Compose `api.environment` bejegyzést is hozzá kell adni; pusztán a `.env` bővítése nem továbbítja őket.

## Előfeldolgozás és metaadatok

A normál feldolgozás letölti a HTML-oldalakat, kezeli a karakterkódolást és HTML-elemeket, normalizálja a szöveget, majd elkülöníti az ügyeket és üzeneteiket. Megpróbálja feloldani a kapcsolódó válaszoldalak linkjeit, és szabályalapú anonimizálást alkalmaz. Az 50 karakternél rövidebb, normalizált panasz- és válaszüzeneteket kiszűri. A PDF-válaszlinkek feloldása nem támogatott.

A feldolgozott adatok oldalanként `levelekN/documents.jsonl` fájlokba kerülnek. A fő mezők:

| Szint | Metaadatok |
| --- | --- |
| Dokumentum | `schema_version`, `document_id`, `source_page`, `source_page_id`, `document_index`, `source_url`, `messages`, `text`, `answer_status` |
| Üzenet | Típus (`complaint`, `answer`, `answer_reference`), szöveg, URL, válasz eredete és hivatkozásfeloldási adatok |
| Chunk | `chunk_id`, `document_id`, `chunk_config_id`, `strategy`, `chunk_index`, `token_start`, `token_end`, `token_count`, forrásoldal, forrás-URL, szöveg |

Példa dokumentumazonosítóra: `complaint:levelek34:0004`. Az `answer_status` értéke `answered`, ha tényleges válaszszöveg található; `unanswered`, ha válaszlink sincs; `unresolved_reference`, ha csak feloldatlan válaszlink maradt. A forrásoldal metaadatait a `source.json` őrzi. A chunkok a `levelekN/chunks/` mappába kerülnek, konfigurációnként külön JSONL-be.

### A kiválasztott dokumentumállomány eredete és ellenőrzése

A 410 dokumentum kiválasztását a `scripts/selection.json` azonosítói rögzítik. A `scripts/export_dataset.py` ezek alapján másolja át a teljes ügyeket a feldolgozott állományból, korábbi chunkok és beszélgetések nélkül. Ez a csomag előkészítéséhez használt segédlet; az átadott alkalmazás futtatásához nem szükséges elindítani.

A `submission/output/dataset_manifest.json` a dokumentumazonosítókat, a dokumentumok és oldalak számát, a válaszállapotok összesítését és a dokumentumfájlok exportáláskori SHA-256 hash-eit tartalmazza. A jegyzék alapján ellenőrizhető a tudásbázis alapjául szolgáló állomány összetétele. A tudásbázis ebből az átadott JSONL-állományból építhető újra a fent bemutatott indexelővel.

## Chunkolás, embedding és RAG

### A három összehasonlított konfiguráció

| Azonosító | Módszer | ChromaDB-kollekció |
| --- | --- | --- |
| `structural_hr_v1` | Egy chunk a forrás HTML `<hr>` határai alapján elkülönített teljes dokumentumból; nincs átfedés. | `complaints_structural_hr_v1` |
| `fixed_500_100_v1` | Legfeljebb 500 token, 100 token átfedéssel. | `complaints_fixed_500_100_v1` |
| `fixed_1000_200_v1` | Legfeljebb 1000 token, 200 token átfedéssel. | `complaints_fixed_1000_200_v1` |

A `config/chunking/*.yaml` fájlok rögzítik a stratégiát, a tokenméretet, az átfedést, a kollekciónevet és a tokenizálót. A chunkolás tokenizálója `BAAI/bge-m3`, revision: `c400e3d69da76ed1965ea6ed67c83af69c3ff3a4`. A stabil chunkazonosítók révén az ismételt feltöltés nem duplikálja ugyanazokat a rekordokat. Módosított módszer összehasonlításához külön konfigurációazonosító és kollekció használata célszerű.

Az embeddingmodell `bge-m3`, a generáló modell `qwen3:4b`, mindkettőt az Ollama tölti le. A generálási tokenkeretet a `Qwen/Qwen3-4B` tokenizer méri, revision: `1cfa9a7208912126459214e8b04321603b3df60c`. A modellnevek Ollama-tagek; a telepített modellek azonosítói a következő paranccsal ellenőrizhetők, és a megismételt mérés eredményei mellé menthetők:

```powershell
docker compose --env-file .env -f scripts/compose.submission.yaml exec -T ollama ollama list
```

### A válasz létrejötte

1. A felhasználó kérdést küld és chunkolási konfigurációt választ.
2. Többfordulós beszélgetésnél a modell az előzményekből önálló keresőkérdést készít.
3. Az alkalmazás a kérdés embeddingjével a választott kollekcióban keres. A chat legfeljebb **3 chunkot** kér le, céges választ tartalmazó ügyekből, és alapértelmezetten `0.50` távolságig fogad el találatot.
4. A kiválasztott részletekből a tokenkeretbe illeszkedő kontextust állít össze, majd a nyelvi modellel magyar választ generál. Használható forrás hiányában ezt jelző választ ad.
5. Elmenti a kérdést, választ és a futás részleteit; a kliens megjeleníti a forrást és az auditáláshoz szükséges adatokat.

A külön `/search` API alapértéke **5 találat**, a `top_k` 1 és 20 között állítható. Ez eltér a chat rögzített háromtalálatos visszakeresésétől.

### Auditnapló

A beszélgetések és a fordulók részletei a `chat.sqlite3` adatbázisba kerülnek. A fordulónként letölthető audit JSON tartalmazza a futásazonosítót, kezdési és befejezési időt, a beszélgetést és fordulót, az eredeti kérdést és választ, az előzményeket és a `details` részleteket.

A részletek közt megtalálható a konfiguráció és kollekció, az embeddingmodell, a keresőkérdés, a visszakeresett chunkok szövege, azonosítója és távolsága, a kiválasztás vagy kizárás eredménye, a promptba került források és a modellhívások. A modellhívások a tényleges promptüzeneteket, modellnevet, opciókat, válaszokat és token/idő metrikákat is megőrzik. Ha egy lépésre nem volt szükség, annak adatai hiányozhatnak vagy `null` értékűek lehetnek.

## A kliens felépítése és funkciói

A `client/src/app/app.routes.ts` útvonalanként, késleltetetten tölti be az önálló Angular-komponenseket. Az oldalakat közös alkalmazáskeret és navigáció fogja össze. A statisztikai modul külön API-szolgáltatást, állapotkezelést és megosztott diagram-/táblázat-komponenseket használ.

| Felület | Beadandó URL | Fő funkciók |
| --- | --- | --- |
| Chat | http://localhost:4201/ | Mentett beszélgetések, létrehozás, átnevezés, törlés, konfigurációválasztás, kérdések és válaszok, válaszrészletek, források és auditexport. |
| Keresési tesztek | http://localhost:4201/search-tests | Tesztek mindhárom konfigurációval, állítható top k, találatok összehasonlítása, Hit@k/MRR@k, teljes JSON-export. |
| Statisztika | http://localhost:4201/statistics | Áttekintés, feldolgozási állapot, oldalankénti adatok, chunkok, hossz- és tokeneloszlások, lefedettségi eltérések. |
| API-konzol | http://localhost:4201/api-console | Státusz-, statisztikai, előfeldolgozási, embedding- és keresési kérések. A beadandóban a webes feldolgozást a backend tiltja. |

## Tesztek és kísérletek reprodukálása

A `testset/cases.json` 30 tesztesetet tartalmaz kérdéssel, témával, referencia-dokumentumazonosítókkal, elvárt válaszelemekkel és referencia-válasszal. A `testset/questions.txt` az ember által olvasható kérdésanyag.

1. A fent bemutatott indexelővel ugyanabból a 410 dokumentumból felépíthető mindhárom index, változatlan embeddingmodellel.
2. A **Keresési tesztek** felületen beállítható az összehasonlításhoz használt top k érték, például `5`.
3. A **Tesztek indítása** gombbal a felület ugyanazokat a kérdéseket küldi a három konfiguráció keresési végpontjára.
4. A teljes eredmény JSON-ban letölthető. A futás körülményeit a manifest, a YAML-konfigurációk, a környezeti értékek és a modellazonosítók rögzítik.
5. A generált válaszok külön a chatfelületen hasonlíthatók össze: minden konfigurációhoz új beszélgetésben, azonos kérdésekkel, előzményekkel, modell- és promptbeállításokkal. A letölthető fordulóauditok és a tesztkészlet referencia-válaszelemei támogatják a forráshűség és teljesség vizsgálatát.

A jelenlegi tesztfelület **Hit@k** és **MRR@k** értéket számol a megadott kiinduló dokumentumok megtalálására, a sikeres kérésekből; a hibákat külön jelzi. A Hit@k azt méri, szerepel-e kiinduló forrás az első k chunk között, az MRR@k az első ilyen találat reciprok rangjának átlaga. Más dokumentum is lehet releváns.

A feladatleírás szerinti Recall@k és Precision@k számításához teljesebb relevanciajelölés, különösen releváns chunkok megadása szükséges. A forráshűség és válasz-teljesség tartalmi ellenőrzést igényel. A keresési tesztoldal ezeket nem számolja automatikusan, és önmagában nem futtat válaszgenerálást. Az itt ismertetett lépések a mérések megismétlését és ellenőrzését szolgálják.

## Normál környezet és helyi fejlesztés

Az alábbiak a feldolgozási folyamat és a forráskód részletesebb vizsgálatához használható kiegészítő lehetőségek. Az átadott 410 dokumentumos alkalmazás kipróbálásához elegendő a fent ismertetett elkülönített Docker-környezet.

### Teljes korpusz feldolgozása a normál Docker-környezetben

CPU-val:

```powershell
docker compose --env-file .env -f compose.yaml up --build -d
```

GPU-val a `docker compose --env-file .env up --build -d` használható: az automatikusan betöltött `compose.override.yaml` NVIDIA GPU-t kér. A normál környezet címei: kliens `http://localhost:4200`, API/Swagger `http://localhost:8000/docs`, Ollama `http://localhost:11434`, ChromaDB `http://localhost:8001`, ChromaDB UI `http://localhost:8090`.

A ChromaDB UI-ban a Chroma URL `http://localhost:8001`, tenant `default_tenant`, database `default_database`, Ollama URL `http://localhost:11434`, embeddingmodell `bge-m3`.

Példa HTTP-kérések a Swaggerből vagy API-kliensből, a **normál** környezetben:

```http
POST /api/v1/preprocessing/run
Content-Type: application/json

{"start_page": 34, "end_page": 36}
```

```http
POST /api/v1/preprocessing/embeddings
Content-Type: application/json

{"start_page": 34, "end_page": 36, "chunk_config_ids": ["structural_hr_v1", "fixed_500_100_v1", "fixed_1000_200_v1"]}
```

A `/run` a sima `output/` mappába ír; `timestamp: true` esetén külön `output_<timestamp>/` archívumot készít. Az embedding mindig az aktív `OUTPUT_DIR` állományából dolgozik, nem a külön időbélyeges archívumból. A `/preprocessing/answers` a már mentett dokumentumok függő válaszlinkjeit próbálja feloldani. A külön `/download` és `/process` végpont csak `DEV_MODE=true` esetén regisztrálódik. A beadandóban a webes feldolgozó műveletek tiltottak.

### Backend indítása konténeren kívül

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Külső szolgáltatások a normál környezet portjain
docker compose --env-file .env -f compose.yaml up -d ollama ollama-model-pull chromadb

# Az Ollama-modellletöltés befejezése után
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Az API ekkor a http://127.0.0.1:8000 címen érhető el. Az alapértelmezett helyi Ollama-cím `http://127.0.0.1:11434`, a ChromaDB-cím `127.0.0.1:8001`. A helyi backend a gyökér `output/` mappáját használja. Egyedi beállítások a folyamat indítása előtt PowerShell-környezeti változóként adhatók meg, például `$env:EMBEDDING_BATCH_SIZE = "16"`.

### Kliens indítása konténeren kívül

Külön terminálban:

```powershell
cd client
npm ci
npm start
```

A kliens a http://localhost:4200 címen indul. A `client/proxy.conf.json` az API-kéréseket a `http://127.0.0.1:8000` címre továbbítja; beadandó API használatához ezt `http://127.0.0.1:8002` címre kell módosítani. Fordítás: `npm run build`.

Backend tesztek futtatása a projekt gyökeréből:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

