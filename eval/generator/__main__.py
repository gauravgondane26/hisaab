import argparse
from pathlib import Path

from eval.generator.dataset import generate_dataset
from eval.generator.render import LAYOUTS


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate labeled synthetic GST invoices.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--out", type=Path, default=Path("eval/datasets/synthetic-v1"))
    parser.add_argument(
        "--layouts", default=",".join(LAYOUTS), help="comma-separated, rotated per document"
    )
    args = parser.parse_args()
    generate_dataset(args.seed, args.count, args.out, tuple(args.layouts.split(",")))
    print(f"wrote {args.count} invoices to {args.out}")


if __name__ == "__main__":
    main()
