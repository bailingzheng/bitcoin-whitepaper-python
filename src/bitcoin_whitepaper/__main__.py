"""Display the learning map or run an implemented section."""

import argparse


SECTIONS = (
    ("Introduction", "implemented: project foundation and learning map"),
    ("Transactions", "implemented: signed ownership transfers"),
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


def demonstrate_transactions() -> None:
    from .crypto import Wallet
    from .transactions import OwnershipAnchor, create_transfer, verify_chain

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    anchor = OwnershipAnchor("section-2-demo-coin", alice.public_key)
    first = create_transfer(anchor, bob.public_key, alice)
    second = create_transfer(first, carol.public_key, bob)

    print("Section 2: Transactions")
    print("Initial ownership is an external demo fixture, not validated issuance.")
    print(f"Anchor: {anchor.record_id}")
    print(f"Alice -> Bob: {first.record_id}")
    print(f"Bob -> Carol: {second.record_id}")
    print(f"Chain authorization verified: {verify_chain(anchor, (first, second))}")
    print("Signatures alone cannot prove that no competing spend exists.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "An educational Bitcoin whitepaper model, built one section at a time. "
            "The planned model uses custom serialization and is not a "
            "Bitcoin-compatible node. Run without arguments to see the section map."
        )
    )
    parser.add_argument(
        "--section", type=int, choices=(2,), help="run the Section 2 transaction demo"
    )
    arguments = parser.parse_args()
    if arguments.section == 2:
        demonstrate_transactions()
        return
    print("Bitcoin whitepaper in Python")
    print("Learn how signatures, shared history, and independent validation fit together.")
    print("Sections 1 and 2 provide the foundation and signed ownership transfers.")
    print()
    for number, (title, status) in enumerate(SECTIONS, start=1):
        print(f"{number:2}. {title} [{status}]")


if __name__ == "__main__":
    main()
