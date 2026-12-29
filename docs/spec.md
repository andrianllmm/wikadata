# wikadata spec

## Goal

One open, consistently formatted and clearly licensed dataset for all Philippine languages, built from bulk sources with one command.

### Success criteria for v1

- Every language matching the [registry rule](#language-registry) is listed (172 in Glottolog v5.4, 170 with ISO 639-3 codes).
- At least 135 languages have vocabulary (expected: about 143).
- Every record has a source, a license and the attribution its license requires.
- Rebuilding from the same inputs gives byte-identical output.
- A generated report shows what each language has and lacks.

### Not in v1

- **[Austronesian Comparative Dictionary](https://github.com/lexibank/acd)**: first candidate for v2. CC BY 4.0, about 36,000 forms in 93 registry languages. It adds only two new languages (Malaweg, Taut Batu), but much more vocabulary than basic wordlists. Many forms are split into morphemes (`a-laat`), so they need their own handling.
- **Pinoy Dictionary**: reuse terms unclear. Cost: Hiligaynon has about 25,000 entries there and about 1,900 in Wiktionary.
- **Webonary**: rights are set per dictionary, so each one needs checking or permission.
- **Word frequencies**: need Wikipedia text with bot-written articles filtered out (mostly Cebuano and Waray).
- Audio, an API, a web UI.
- Merging entries for the same word across sources. Records stay separate.

## Sources

| Source                                                        | Provides                                   | License               | Version                         |
| ------------------------------------------------------------- | ------------------------------------------ | --------------------- | ------------------------------- |
| [Glottolog CLDF](https://github.com/glottolog/glottolog-cldf) | Language registry                          | CC BY 4.0             | Tag `v5.4`                      |
| [ABVD CLDF](https://github.com/lexibank/abvd)                 | Basic vocabulary, 210-concept list         | CC BY 4.0             | Tag `v1.0`                      |
| [Kaikki](https://kaikki.org/dictionary/rawdata.html)          | Dictionary entries from English Wiktionary | CC BY-SA 4.0 and GFDL | Wiktionary dump date + checksum |
| [Tatoeba](https://tatoeba.org/en/downloads)                   | Sentences and English translations         | CC BY 2.0 FR          | Export date + checksum          |

Counts below were measured on 2026-12-30.

### ABVD

- 145 wordlists covering 107 registry languages, about 31,950 forms.
- A language can have several wordlists. Keep them all and record which one each form came from.
- Use `Form` as the word. It is the cleaned version of `Value`, which can contain notes and optional parts (`túbu[na]`).
- Forms mix practical spelling and phonetic notation (`limə`, `táʔu`), so they are not reliable as standard spellings.
- Reconstructed languages (such as Proto-Philippine) drop out because they don't map to a registry language.

### Kaikki

- Wiktionary has entries for about 139 registry languages, but most are small. Only 16 have their own Kaikki page.
- Use only the raw dump (`raw-wiktextract-data.jsonl.gz`: 2.9 GB compressed, 24.8 GB uncompressed). Kaikki marks the per-language files as deprecated and due for removal, and they miss most of these languages.
- Stream the dump without unpacking it to disk, and cache the Philippine subset so later builds skip this step. Filtering ran at about 110 MB/s on a sample, or roughly 4 minutes for the whole dump, plus the download.
- Match on the entry's own top-level `lang_code`. Translations inside English entries also contain language codes.
- Skip examples of type `quotation`: they can be copyrighted third-party text.

### Tatoeba

- 13 registry languages, about 92,500 sentences, of which about 48,500 have an English translation. Tagalog is 86% of the sentences; Aklanon, Bikol, Cuyonon, Hiligaynon, Pangasinan, Baybayanon and Southern Subanen have under 100 each.
- Use the `_sentences_detailed` files for both sides: the license requires naming the author, and the plain files leave authors out. The English one is 35 MB.
- Exports are replaced every Saturday.

Kaikki and Tatoeba replace their files over time, so old versions can't be downloaded again. Releases record checksums and archive the filtered inputs, so a release can be rebuilt later.

## Language registry

`data/languages.csv`, generated from Glottolog and committed.

| Column                  | Notes                                          |
| ----------------------- | ---------------------------------------------- |
| `id`                    | ISO 639-3 code, or Glottocode if there is none |
| `iso639_3`              | May be empty                                   |
| `glottocode`            |                                                |
| `name`                  | Glottolog name                                 |
| `latitude`, `longitude` | May be empty                                   |

### Which languages are included

A Glottolog entry at level `language` is included if it, or any of its dialects, lists `PH` as a country. Checking dialects matters: Iranun is listed only under Malaysia, but its Philippine dialect is under `PH`.

Excluded:

- Entries in Glottolog's `Bookkeeping` and `Unattested` groups (six: `kgh`, `mst`, `myt`, `ays`, `ayy`, `dyg`).
- Languages in the hand-edited `data/exclude.csv` (`id`, `reason`): Indonesian (`ind`) and American Sign Language (`ase`).

Languages shared with Malaysia or Indonesia, such as Tausug and Sangir, stay in. So do Chavacano, Eskayan and Philippine Sign Language.

### Matching source codes

Tried in order:

1. Glottocode or ISO code of a registry language.
2. Glottocode or ISO code of a dialect, mapped to its parent. This covers Wiktionary's separate codes for Bikol (`ubl`, `lbl`, `rbl`, `fbl` to `bhk`) and Bontok (`ebk`, `obk` to `bkb`).
3. `data/aliases.csv` (`source`, `source_code`, `id`), edited by hand, for example Wiktionary's `tl` to `tgl`.

If a source gives both a Glottocode and an ISO code, the Glottocode goes through all steps first, as it is more precise. ABVD's Babuyan wordlist has the Glottocode of an Ibatan dialect but the ISO code of Ivatan.

The source's original code is kept in `source_lang`, so mapping to a parent loses nothing.

Filipino (`fil`) and Tagalog (`tgl`) are separate in Glottolog and stay separate here. Wiktionary and Tatoeba put this material under Tagalog, so `fil` is expected to have no data. The coverage report should say why.

## Output

UTF-8 JSONL, one record per line, sorted by `id`, with a fixed key order and empty fields left out.

```
dist/
  words/<language>.jsonl
  sentences/<language>.jsonl
  coverage.csv
  manifest.json
  ATTRIBUTION.md
```

### Fields on every record

| Field         | Notes                                              |
| ------------- | -------------------------------------------------- |
| `id`          | `<source>:<source record id>`; see below           |
| `lang`        | Registry `id`                                      |
| `source`      | `abvd`, `kaikki` or `tatoeba`                      |
| `source_lang` | Language code or wordlist id used by the source    |
| `source_url`  | Most specific page available                       |
| `license`     | SPDX identifier, or `LicenseRef-` if SPDX has none |

How ids are formed:

| Source  | Id                                                                     | Stable across versions? |
| ------- | ---------------------------------------------------------------------- | ----------------------- |
| ABVD    | Form `ID`. Not `Local_ID`, which repeats when one entry was split      | Not guaranteed          |
| Tatoeba | Sentence id                                                            | Yes                     |
| Kaikki  | Hash of the output record without its `id`, as the raw dump has no ids | No: changes when edited |

Kaikki can have several entries with the same word, part of speech and etymology number, so those fields are not a usable key. Exact duplicate records are dropped and counted.

### Word

```json
{
  "id": "abvd:<form id>",
  "lang": "tgl",
  "source": "abvd",
  "source_lang": "<wordlist id>",
  "source_url": "https://abvd.eva.mpg.de/austronesian/language.php?id=<wordlist id>",
  "license": "CC-BY-4.0",
  "word": "kamay",
  "senses": [{ "gloss": "hand" }]
}
```

| Optional field | Notes                                                                   |
| -------------- | ----------------------------------------------------------------------- |
| `pos`          | Universal POS tag. Left out when none fits (affixes, phrases, proverbs) |
| `pos_raw`      | The source's own label                                                  |
| `ipa`          | List                                                                    |
| `forms`        | List of `{ "form", "tags" }`                                            |
| `etymology`    | Text                                                                    |
| `loan`         | `true` if ABVD marks the form as a loanword                             |
| `note`         | ABVD comment                                                            |
| `citation`     | ABVD bibliography key. About 20% of forms have none                     |

A sense can also have `tags`, `form_of`, `examples`, `synonyms` and `antonyms`. `form_of` marks senses that only point to another word, such as inflections and alternative spellings, so users can filter them out.

`word` keeps the source's spelling and diacritics, normalized to Unicode NFC.

### Sentence

```json
{
  "id": "tatoeba:<sentence id>",
  "lang": "ilo",
  "source": "tatoeba",
  "source_lang": "ilo",
  "source_url": "https://tatoeba.org/en/sentences/show/<sentence id>",
  "license": "LicenseRef-CC-BY-2.0-FR",
  "author": "<username>",
  "text": "<sentence>",
  "translations": [
    {
      "lang": "eng",
      "text": "<translation>",
      "author": "<username>",
      "source_id": "<sentence id>"
    }
  ]
}
```

- `translations` is left out when there is no English link. The sentence is still kept.
- `author` is left out for the few sentences that have none (about 20).
- SPDX has no identifier for the French version of CC BY 2.0, hence `LicenseRef-`.

### Manifest

Schema version, and each input's URL, version, checksum, license and record count. It also counts dropped duplicates, skipped records and unmatched languages. There is no build date, so identical inputs give identical files; the GitHub release carries the date.

### Coverage

One row per registry language, including those with no data: word and sentence counts per source. A summary goes in the README.

## Pipeline

```
fetch -> parse -> validate -> write -> report
```

| Command                                  | Does                             |
| ---------------------------------------- | -------------------------------- |
| `wikadata registry`                      | Regenerates `data/languages.csv` |
| `wikadata build [--source S] [--lang L]` | Runs the pipeline                |
| `wikadata coverage`                      | Regenerates the report           |
| `wikadata release`                       | Builds, then packages archives   |

- Each source is one module with `fetch()` and `parse()`. Adding a source doesn't change the rest of the pipeline.
- Downloads go to `.cache/` and are reused unless `--refresh` is given. Interrupted downloads resume.
- Output is written to a temporary directory and swapped in on success, so reruns never duplicate data and failures never leave partial output.
- `--source` and `--lang` builds go to `dist-partial/`, so they can't be mistaken for a full build.

What happens to problem records:

| Case                                             | Result                          |
| ------------------------------------------------ | ------------------------------- |
| Language outside the registry                    | Skipped and counted by language |
| No word, or no gloss (for example, redirects)    | Skipped and counted by reason   |
| Output record doesn't match the schema           | Build fails                     |
| A source gives no records, or its columns change | Build fails                     |

## Licensing

- Code: MIT.
- Data: keeps its source's license, recorded on each record. There is no single license for the whole dataset.
- Wiktionary offers its text under both CC BY-SA 4.0 and the GFDL. This project uses it under CC BY-SA 4.0.
- Wiktionary data is share-alike, so it ships as a separate archive from the CC BY data.
- Each archive includes an attribution file with:
  - links to every license, and a note that the data was reformatted
  - ABVD: the Greenhill, Blust & Gray (2008) citation, the CLDF release, and the wordlist sources
  - Wiktionary: credit to its contributors through each entry's `source_url`, plus the Wiktextract paper (Ylonen 2022)
  - Tatoeba: credit to the authors named on each record

## Tooling

- Python 3.11+, `uv`, standard library where practical.
- `pytest` with small committed samples of each source; tests need no network. One test builds the samples twice and compares the bytes.
- `ruff` and `mypy`.
- GitHub Actions: lint and test on push; build and release by manual trigger.
- Git: code, registry, exclusions, aliases and samples only. `dist/`, `dist-partial/` and `.cache/` are ignored; data ships through GitHub Releases.

## Milestones

Each one is done when its check passes.

1. **Registry, exclusions and aliases**: 172 languages, with Iranun in and `ind` and `ase` out.
2. **ABVD, with schema, validation, manifest and coverage**: 107 languages; two builds match byte for byte.
3. **Kaikki**: at least 135 languages have words, including Pangasinan and Yakan.
4. **Tatoeba**: 13 languages; every translation names its author where Tatoeba has one.
5. **README, CI and first release**: a clean checkout builds the release with one command.

## Risks

- **Kaikki may be stale or change format.** Its page promises weekly updates, but the current file is from a 2026-10-01 Wiktionary dump. Pin by checksum and fail on format changes.
- **Coverage is wide but thin.** Many languages will have only a 210-concept wordlist or a handful of Wiktionary entries. The report should show counts, not just whether data exists.
- **About 29 languages will have no data in v1**, mostly small Agta, Ayta, Itneg and Kalinga varieties. They stay in the registry so the gap is visible.
