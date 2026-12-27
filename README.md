# SearchDuper
A simple meta-search that queries different search engines and collates unique results in a CSV file.
by Roberto Dillon (Adsumsoft)

## Install
SearchDuper needs Python 3.10 or later. From the project folder:

```
python -m pip install .
```

It also needs a key for [SerpApi](https://serpapi.com), the service that runs the searches. Its free
plan includes a monthly number of searches (see their [pricing](https://serpapi.com/pricing)).

1. Create an account and copy your key from <https://serpapi.com/manage-api-key>.
2. Save it in the `SERPAPI_KEY` environment variable.
   - On Windows, run this once and then open a new window:
     ```
     setx SERPAPI_KEY "your key"
     ```
   - On macOS and Linux, add this line to your shell profile, such as `~/.zshrc` or `~/.bashrc`:
     ```
     export SERPAPI_KEY="your key"
     ```

Treat the key like a password: don't share it or add it to the project files.

## Use
```
python -m searchduper -s "Your Search Query" -n 20
```

This asks Google and Bing for up to 20 results each, removes the duplicates and saves the rest to a
CSV file named after the search query and the current date and time.

| Option | Meaning |
|---|---|
| `-s`, `--search_query` | What to search for (required) |
| `-n`, `--num_results` | Maximum number of results per engine (default: 20) |
| `-e`, `--engines` | Engines to use, for example `-e google yahoo` (default: `google bing`) |
| `-o`, `--output` | CSV file to write, replacing it if it exists |
| `-h`, `--help` | Show the help |

**How many searches it uses:** every 10 results use one SerpApi search per engine. The default, 20
results from 2 engines, uses up to 4. Some pages hold fewer than 10 results, so you can get slightly
fewer than you asked for.

## Results
Each row has a rank, title, URL, snippet, the number of engines that found the link, and its position
in each of them. Links found by more engines come first, then those with a better average position.

Links count as duplicates when they differ only by `http`/`https`, `www.`, a trailing slash, an
`#anchor` or tracking parameters such as `utm_source`.

## Engines
| Engine | Notes |
|---|---|
| `google` | Default |
| `bing` | Default |
| `duckduckgo` | Mostly repeats Bing's results |
| `yahoo` | Mostly repeats Bing's results |
| `brave-api` | Brave's own index, with a separate key ([see below](#brave-search-api-optional)) |

### Brave Search API (optional)
`brave-api` uses Brave's official API instead of SerpApi. Get a key from the
[Brave Search API](https://brave.com/search/api/) site and save it in the `BRAVE_API_KEY` environment
variable. Brave charges for each request, and one request returns up to 20 results.

> **Check the terms first.** Brave's terms reportedly don't allow storing search results without a
> separate agreement, and saving results to a file is what SearchDuper does. Read the
> [current terms](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service)
> or ask Brave before using this option.

## Develop
```
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

The tests don't use the network or any keys.

## License
GPL-3.0, see [LICENSE](LICENSE).
