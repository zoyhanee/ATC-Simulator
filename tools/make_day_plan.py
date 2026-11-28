"""
Generate a day flight plan of all fighter wings and save it as JSON
(edit it in the console's flight-plan editor or by hand).

    python -m tools.make_day_plan --difficulty NORMAL --seed 3 --out plans/normal_seed3.json
"""

from __future__ import annotations

import argparse

from scenario.sortie_generator import generate_day_plan
from scenario.sortie_plan import DIFFICULTIES


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--difficulty", default="NORMAL", choices=list(DIFFICULTIES))
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    plan = generate_day_plan(args.difficulty, args.seed)
    plan.save(args.out)
    issues = plan.validate()
    print(f"{args.out}: {len(plan.entries)} formations / {plan.aircraft_count()} sorties, "
          f"{sum(i.level == 'ERROR' for i in issues)} errors, {sum(i.level == 'WARN' for i in issues)} warnings")


if __name__ == "__main__":
    main()
