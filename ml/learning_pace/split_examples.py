"""Create reproducible learner-disjoint dataset partitions."""

import argparse
import csv
import random
from collections import Counter
from pathlib import Path

SEED = 42


def assign_partitions(learner_ids):
    learners = sorted(set(learner_ids))
    random.Random(SEED).shuffle(learners)

    train_end = int(len(learners) * 0.70)
    validation_end = train_end + int(len(learners) * 0.15)

    return {
        learner: partition
        for partition, members in (
            ("train", learners[:train_end]),
            ("validation", learners[train_end:validation_end]),
            ("test", learners[validation_end:]),
        )
        for learner in members
    }


def split_examples(source, output):
    with source.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    assignments = assign_partitions(row["learner_id"] for row in rows)

    fields = [*rows[0], "partition"]
    statistics = Counter()
    label_counts = Counter()

    with output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()

        for row in rows:
            partition = assignments[row["learner_id"]]
            row["partition"] = partition
            writer.writerow(row)

            statistics[partition] += 1

            for horizon in (3, 5):
                label_counts[partition, horizon, row[f"label_{horizon}"]] += 1

    learner_counts = Counter(assignments.values())

    for partition in ("train", "validation", "test"):
        print(f"\n{partition.upper()}")
        print(f"Learners: {learner_counts[partition]}")
        print(f"Examples: {statistics[partition]}")

        for horizon in (3, 5):
            print(
                f"H={horizon}: "
                f"positive={label_counts[partition, horizon, '1']}, "
                f"negative={label_counts[partition, horizon, '0']}, "
                f"unknown={label_counts[partition, horizon, '']}"
            )

    print(f"\nOutput: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    split_examples(args.source, args.output)
