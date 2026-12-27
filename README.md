# SearchDuper
A simple meta-search that queries different search engines and collates unique results in a CSV file.
by Roberto Dillon (Adsumsoft)

## Install
SearchDuper needs Python 3.10 or later. From the project folder:

```
python -m pip install .
```

## Use
```
python -m searchduper -s "Your Search Query" -n 100
```

This asks each engine for up to 100 results, removes the duplicates and saves the rest to a CSV file
named after the search query and the current date and time.

| Option | Meaning |
|---|---|
| `-s`, `--search_query` | What to search for (required) |
| `-n`, `--num_results` | Maximum number of results per engine (default: 50) |
| `-e`, `--engines` | Engines to use, for example `-e mojeek duckduckgo` (default: all) |
| `-o`, `--output` | CSV file to write, replacing it if it exists |
| `-h`, `--help` | Show the help |

## Results
Each row has a rank, title, URL, snippet, the number of engines that found the link, and its position
in each of them. Links found by more engines come first, then those with a better average position.

Links count as duplicates when they differ only by `http`/`https`, `www.`, a trailing slash, an
`#anchor` or tracking parameters such as `utm_source`.

## Engines
| Engine | Where its results come from |
|---|---|
| `startpage` | Google |
| `duckduckgo` | Mostly Bing |
| `brave` | Its own index |
| `mojeek` | Its own index |

SearchDuper reads the engines' public web pages through the [ddgs](https://github.com/deedy5/ddgs)
library, so it needs no API keys. That also has limits:

- Engines can refuse automated searches, especially from cloud servers, VPNs or after many searches in
  a short time. SearchDuper tells you which engines returned nothing, and uses the others.
- Engines change their pages from time to time. If one stops working, try
  `python -m pip install --upgrade ddgs`.
- Automated searches may be against an engine's terms of use. Check them before relying on SearchDuper.

## Develop
```
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

The tests don't use the network.

## License
GPL-3.0, see [LICENSE](LICENSE).
