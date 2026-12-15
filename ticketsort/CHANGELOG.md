# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-15

### Added

- Movie commands: `movie add`, `movie list`, `movie remove`.
- Ticket commands: `ticket add`, `ticket import` (one code per line, text file), `ticket list`.
- `sort` command that groups tickets under the longest matching movie code and lists unmatched tickets under `UNSORTED`.
- Store file (JSON) with path chosen by `--data`, then `TICKETSORT_DATA`, then `ticketsort-data.json`. Writes are atomic.
- `ticketsort web` command: local web page on `127.0.0.1` (default port 8771, `--port`, `--no-browser`) with forms for movies, tickets and import, and a sorted view.
- Core API in `ticketsort.core` for the command line and the web page, with `TicketSortError` for user errors.
- `python -m ticketsort` entry point and the `ticketsort` command after `pip install -e .`.
- Standard library only, Python 3.10 or newer.
