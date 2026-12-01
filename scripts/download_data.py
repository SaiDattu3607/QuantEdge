"""Download supported NSE daily bars into local CSV and Parquet storage."""

import argparse
import logging
from datetime import date

from quantedge.data.ingestion import DataDownloader
from quantedge.data.symbols import SUPPORTED_SYMBOLS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2015, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=list(SUPPORTED_SYMBOLS),
        help="Supported NSE tickers (default: all five configured symbols).",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    DataDownloader().download(args.symbols, args.start, args.end)


if __name__ == "__main__":
    main()
