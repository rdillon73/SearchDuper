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
| `-e`, `--engines` | Engines to use, for example `-e mojeek duckduckgo` (default: `startpage duckduckgo mojeek`) |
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
| `mojeek` | Its own index |
| `brave` | Its own index. Not a default: it currently hides its links from SearchDuper |
| `brave-api` | Brave's index, through its official paid API ([see below](#brave-search-api-optional)) |

Except for `brave-api`, SearchDuper reads the engines' public web pages through the
[ddgs](https://github.com/deedy5/ddgs) library, which needs no API keys. That also has limits:

- Engines often refuse automated searches, especially from cloud servers, VPNs or after many searches in
  a short time. SearchDuper tells you which engines returned nothing, and uses the others.
- Engines change their pages from time to time. If one stops working, try
  `python -m pip install --upgrade ddgs`.
- Automated searches may be against an engine's terms of use. Check them before relying on SearchDuper.

### Brave Search API (optional)
Brave's official API is an alternative to reading its web pages. It is only used when you ask for it.

> **Check the terms first.** Brave's terms reportedly don't allow storing search results without a
> separate agreement, and saving results to a file is what SearchDuper does. Read the
> [current terms](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service)
> or ask Brave before using this option.

1. Get a key from the [Brave Search API](https://brave.com/search/api/) site.
2. Put it in the `BRAVE_API_KEY` environment variable. For the current window only, in PowerShell:
   ```
   $env:BRAVE_API_KEY = "your key"
   ```
   or on macOS and Linux:
   ```
   export BRAVE_API_KEY="your key"
   ```
3. Name the engine, alone or with others:
   ```
   python -m searchduper -s "Your Search Query" -e brave-api mojeek duckduckgo
   ```

Brave charges for each request, and one request returns up to 20 results: `-n 50` takes about 3
requests. Brave stops at 10 requests, or 200 results, per search. Don't combine `brave-api` with
`brave`: both use the same index, so shared links would look more relevant than they are.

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
