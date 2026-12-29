# wikadata

Open vocabulary and sentences for the languages of the Philippines, in one consistent format, with the source and license on every record.

It combines [ABVD](https://abvd.eva.mpg.de/austronesian/), [Wiktionary](https://en.wiktionary.org/) (through [Kaikki](https://kaikki.org/)) and [Tatoeba](https://tatoeba.org/), using [Glottolog](https://glottolog.org/) for the list of languages. The full design is in [docs/spec.md](docs/spec.md).

## Coverage

<!-- coverage:start -->

| Source | Kind | Languages | Records |
| --- | --- | ---: | ---: |
| abvd | words | 107 | 31,947 |
| kaikki | words | 136 | 89,570 |
| tatoeba | sentences | 13 | 92,465 |

141 of 172 languages have words. Most have few:

| Words | Languages |
| --- | ---: |
| 1,000+ | 12 |
| 200-999 | 76 |
| 50-199 | 29 |
| 1-49 | 24 |
| none | 31 |

Languages with sentences:

| Language | Sentences | With English translation |
| --- | ---: | ---: |
| Tagalog (`tgl`) | 79,766 | 38,322 |
| Chavacano (`cbk`) | 4,181 | 3,982 |
| Iloko (`ilo`) | 2,474 | 2,095 |
| Waray (Philippines) (`war`) | 2,392 | 1,631 |
| Cebuano (`ceb`) | 1,902 | 792 |
| Pampanga (`pam`) | 1,482 | 1,466 |
| Baybayanon (`bvy`) | 98 | 64 |
| Pangasinan (`pag`) | 62 | 56 |
| Hiligaynon (`hil`) | 44 | 22 |
| Aklanon (`akl`) | 28 | 25 |
| Coastal-Naga Bikol (`bcl`) | 15 | 14 |
| Cuyonon (`cyo`) | 11 | 11 |
| Lapuyan Subanun (`laa`) | 10 | 10 |

No data yet (31): Isarog Agta (`agk`), Mt. Iriga Agta (`agz`), Mt. Iraya Agta (`atl`), Ata (`atm`), Pudtol Atta (`atp`), Bataan Ayta (`ayt`), Faire Atta (`azt`), Banao Itneg (`bjx`), Eastern Tawbuid (`bnj`), Kinabalian (`cbw`), Davawenyo (`daw`), Dicamay Agta (`duy`), Filipino (`fil`), Maeng Itneg (`itt`), Moyadan Itneg (`ity`), I-Wak (`iwk`), Mabaka Valley Kalinga (`kkg`), Kagan Kalagan (`kll`), Madukayang Kalinga (`kmd`), Kasiguranin (`ksn`), Katabaga (`ktq`), Malaweg (`mala1534`), Rajah Kabunsuwan Manobo (`mqk`), Obo Manobo (`obo`), Paranan (`prf`), Eastern Subanen (`sfe`), Kolibugan Subanon (`skn`), Sulod (`srg`), Taut Batu (`taut1234`), Masadiit Itneg (`tis`), Adasen (`tiu`).

`fil`: No data expected: Wiktionary and Tatoeba put Filipino under Tagalog (tgl).

<!-- coverage:end -->

`coverage.csv` in each release has the counts for every language.

## Data

Records are JSON Lines, one file per language, named by ISO 639-3 code (or Glottocode if there is none).

`words/tgl.jsonl`:

```json
{
  "id": "abvd:1467-1_hand-1",
  "lang": "tgl",
  "source": "abvd",
  "source_lang": "1467",
  "source_url": "https://abvd.eva.mpg.de/austronesian/language.php?id=1467",
  "license": "CC-BY-4.0",
  "word": "kamay",
  "senses": [
    {
      "gloss": "hand"
    }
  ]
}
```

`sentences/ilo.jsonl`:

```json
{
  "id": "tatoeba:10463291",
  "lang": "ilo",
  "source": "tatoeba",
  "source_lang": "ilo",
  "source_url": "https://tatoeba.org/en/sentences/show/10463291",
  "license": "LicenseRef-CC-BY-2.0-FR",
  "author": "jyarold",
  "text": "Nakatugaw nga agmaymaysa ni Tom didiay sofa.",
  "translations": [
    {
      "lang": "eng",
      "text": "Tom is sitting on the sofa by himself.",
      "author": "CK",
      "source_id": "8392263"
    }
  ]
}
```

Things to know:

- Records are not merged across sources, so a word can appear more than once.
- ABVD forms mix practical spelling and phonetic notation (`limə`, `táʔu`). Don't treat them as standard spellings.
- Senses with `form_of` only point to another word, such as inflections. Filter them out if you want full definitions.
- `pos` is a [Universal POS tag](https://universaldependencies.org/u/pos/), left out when none fits. That includes conjunctions, because Wiktionary doesn't say which of the two kinds they are. `pos_raw` always has Wiktionary's own label.
- Ids starting with `kaikki:` are content hashes, so they change when an entry is edited.
- All fields are described in the [spec](docs/spec.md#output).

## Build

Needs [uv](https://docs.astral.sh/uv/) and about 4 GB of free disk space. The first build downloads a 2.9 GB dump; later ones reuse `.cache/`.

```sh
uv run wikadata build     # dataset in dist/
uv run wikadata release   # the same, plus release archives in release/
```

| Command                       | Does                                                         |
| ----------------------------- | ------------------------------------------------------------ |
| `wikadata build --refresh`    | Downloads the sources again                                  |
| `wikadata build --source S`   | Builds one source, in `dist-partial/`                        |
| `wikadata build --lang L`     | Builds one language, in `dist-partial/`                      |
| `wikadata coverage`           | Updates `dist/coverage.csv` and the coverage section above   |
| `wikadata registry`           | Regenerates `data/languages.csv` after editing `exclude.csv` |

### Rebuild a release

Kaikki and Tatoeba replace their files, so each release includes the filtered inputs it used. At the release's tag, extract both `wikadata-inputs-*.tar.gz` archives into `.cache/` and run the build. The output is byte-identical.

### Develop

```sh
uv run pytest
uv run ruff check && uv run ruff format --check
uv run mypy
```

To add a source, write a module with the interface in [`sources/base.py`](src/wikadata/sources/base.py) and list it in [`sources/__init__.py`](src/wikadata/sources/__init__.py).

## License

Code is [MIT](LICENSE). The data keeps its sources' licenses, so there is no single license for the whole dataset:

| Source             | License                                                                                              |
| ------------------ | ---------------------------------------------------------------------------------------------------- |
| Glottolog, ABVD    | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)                                            |
| Tatoeba            | [CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/)                                      |
| Wiktionary, Kaikki | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) (share-alike, in a separate archive) |

If you share the data, keep the `ATTRIBUTION.md` that comes with it.
