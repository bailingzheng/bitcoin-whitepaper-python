"""Display the learning map for the section-by-section implementation."""

import argparse


SECTIONS = (
    ("Introduction", "implemented: project foundation and learning map"),
    ("Transactions", "planned"),
    ("Timestamp Server", "planned"),
    ("Proof-of-Work", "planned"),
    ("Network", "planned"),
    ("Incentive", "planned"),
    ("Reclaiming Disk Space", "planned: compact proofs only; no full-node pruning"),
    ("Simplified Payment Verification", "planned"),
    ("Combining and Splitting Value", "planned"),
    ("Privacy", "planned"),
    ("Calculations", "excluded: attack-success calculations and hardness analysis"),
    ("Conclusion", "planned"),
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "An educational Bitcoin whitepaper model, built one section at a time. "
            "The planned model uses custom serialization and is not a "
            "Bitcoin-compatible node. Run without arguments to see the section map."
        )
    )
    parser.parse_args()
    print("Bitcoin whitepaper in Python")
    print("Learn how signatures, shared history, and independent validation fit together.")
    print("Section 1 provides the foundation; protocol behavior comes in later sections.")
    print()
    for number, (title, status) in enumerate(SECTIONS, start=1):
        print(f"{number:2}. {title} [{status}]")


if __name__ == "__main__":
    main()
